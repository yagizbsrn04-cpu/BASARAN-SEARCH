"""Queries against the search index.

Ordering is first-stage relevance only: BM25 with field weights and a bonus for phrases. Phase 4
adds the second stage with PageRank, quality and freshness.
"""

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from opensearchpy import AsyncOpenSearch, NotFoundError, OpenSearchException

from novasearch.indexing.language import ANALYZERS

IMAGES_PER_PAGE = 3  # one gallery must not fill the results
MAX_RESULTS = 1_000  # deeper pages are costly, and nobody reads them
# Private-use characters mark matches. The API returns segments, so no HTML ever leaves the server.
_START, _END = "\ue000", "\ue001"
_MARKED = re.compile(f"{_START}(.*?){_END}", re.DOTALL)
_TITLE_SUFFIX = re.compile(r"\s+[|—–·-]\s+[^|—–·]*$")  # noqa: RUF001  # "Page - Site name"
SECTION_GROUPS = {
    "finance": ["finance", "stocks", "crypto"],
    "markets": ["stocks", "crypto"],
}
_WEIGHTS = {"title": 4, "description": 1.5, "content": 1}


class SearchUnavailableError(Exception):
    """OpenSearch does not answer, or there is no index yet."""


class Period(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    YEAR = "year"


class Sort(StrEnum):
    RELEVANCE = "relevance"
    NEWEST = "newest"


_SINCE = {
    Period.DAY: "now-1d",
    Period.WEEK: "now-7d",
    Period.MONTH: "now-1M",
    Period.YEAR: "now-1y",
}


@dataclass(frozen=True, slots=True)
class Query:
    text: str | None  # None lists everything, which makes sense for news
    host: str | None = None
    language: str | None = None
    period: Period | None = None
    sort: Sort = Sort.RELEVANCE
    offset: int = 0
    size: int = 10
    news_only: bool = False
    section: str | None = None
    country: str | None = None
    sport: str | None = None
    transfer: bool = False


@dataclass(frozen=True, slots=True)
class Segment:
    text: str
    match: bool


@dataclass(frozen=True, slots=True)
class Result:
    title: list[Segment]
    snippet: list[Segment]
    url: str
    host: str
    language: str | None
    published_at: str | None
    country: str | None


@dataclass(frozen=True, slots=True)
class Bucket:
    value: str
    count: int


@dataclass(frozen=True, slots=True)
class Results:
    total: int
    total_is_exact: bool
    took_ms: int
    results: list[Result]
    hosts: list[Bucket]
    languages: list[Bucket]
    countries: list[Bucket]
    sports: list[Bucket]
    correction: str | None


@dataclass(frozen=True, slots=True)
class Image:
    url: str
    title: str
    page_url: str
    host: str
    width: int | None = None
    height: int | None = None
    credit: str | None = None  # author and license, where the source names them


@dataclass(frozen=True, slots=True)
class Overview:
    documents: int
    hosts: list[Bucket]


class SearchEngine:
    def __init__(self, client: AsyncOpenSearch, index: str) -> None:
        self._client = client
        self._index = index

    async def search(self, query: Query) -> Results:
        response = await self._send(_search_body(query))
        hits = response["hits"]
        aggregations = response["aggregations"]
        return Results(
            total=hits["total"]["value"],
            total_is_exact=hits["total"]["relation"] == "eq",
            took_ms=response["took"],
            results=[_result(hit) for hit in hits["hits"]],
            hosts=_buckets(aggregations["hosts"]["values"]),
            languages=_buckets(aggregations["languages"]["values"]),
            countries=_buckets(aggregations["countries"]["values"]),
            sports=_buckets(aggregations["sports"]["values"]),
            correction=_correction(query.text, response["suggest"]["words"])
            if query.text
            else None,
        )

    async def images(self, text: str, offset: int, size: int) -> list[Image]:
        """Images whose description contains the words. ``size`` counts pages with images."""
        response = await self._send(
            {
                "from": offset,
                "size": size,
                "_source": ["title", "url", "host"],
                "query": {
                    "nested": {
                        "path": "images",
                        "ignore_unmapped": True,  # an index from before images existed
                        "score_mode": "max",
                        "query": {
                            "match": {
                                "images.text": {"query": text, "minimum_should_match": "2<75%"}
                            }
                        },
                        "inner_hits": {"size": IMAGES_PER_PAGE},
                    }
                },
            }
        )
        found = []
        for hit in response["hits"]["hits"]:
            page = hit["_source"]
            for inner in hit["inner_hits"]["images"]["hits"]["hits"]:
                image = inner["_source"]
                found.append(
                    Image(
                        url=image["url"],
                        title=image["text"],
                        page_url=page["url"],
                        host=page["host"],
                        width=image.get("width"),
                        height=image.get("height"),
                    )
                )
        return found

    async def suggest(self, prefix: str, size: int = 6) -> list[str]:
        """Titles of indexed pages that contain the typed words. The last word may be incomplete."""
        response = await self._send(
            {
                "size": size * 3,
                "_source": ["title"],
                "query": {"match_bool_prefix": {"title": {"query": prefix, "operator": "and"}}},
            }
        )
        titles: dict[str, str] = {}
        for hit in response["hits"]["hits"]:
            title = _TITLE_SUFFIX.sub("", hit["_source"]["title"])[:100]
            titles.setdefault(title.casefold(), title)
        return list(titles.values())[:size]

    async def overview(self) -> Overview:
        response = await self._send(
            {
                "size": 0,
                "track_total_hits": True,
                "aggs": {"hosts": {"terms": {"field": "host", "size": 12}}},
            }
        )
        return Overview(
            response["hits"]["total"]["value"], _buckets(response["aggregations"]["hosts"])
        )

    async def ping(self) -> None:
        if not await self._client.indices.exists_alias(name=self._index):
            raise SearchUnavailableError("no index")

    async def _send(self, body: dict[str, Any]) -> dict[str, Any]:
        try:
            response: dict[str, Any] = await self._client.search(index=self._index, body=body)
        except NotFoundError as error:
            raise SearchUnavailableError("no index") from error
        except OpenSearchException as error:
            raise SearchUnavailableError(type(error).__name__) from error
        return response


def _search_body(query: Query) -> dict[str, Any]:
    fields = ["url_words^2"]
    for name, weight in _WEIGHTS.items():
        fields.append(f"{name}^{weight}")
        fields += [f"stemmed.{code}.{name}^{weight}" for code in ANALYZERS]

    filters: dict[str, dict[str, Any]] = {}
    if query.host:
        filters["hosts"] = {"term": {"host": query.host}}
    if query.language:
        filters["languages"] = {"term": {"language": query.language}}
    if query.country:
        filters["countries"] = {"term": {"country": query.country}}
    if query.sport:
        filters["sports"] = {"term": {"sport": query.sport}}
    if query.period:
        filters["period"] = {"range": {"published_at": {"gte": _SINCE[query.period]}}}

    def facet(name: str, field: str, size: int = 10) -> dict[str, Any]:
        # A facet ignores its own filter, so that the other choices stay visible.
        others = [condition for key, condition in filters.items() if key != name]
        return {
            "filter": {"bool": {"filter": others}},
            "aggs": {"values": {"terms": {"field": field, "size": size}}},
        }

    marks = {"pre_tags": [_START], "post_tags": [_END]}
    snippet = {"fragment_size": 160, "number_of_fragments": 2, "order": "score"}
    body: dict[str, Any] = {
        "from": query.offset,
        "size": query.size,
        "track_total_hits": 10_000,
        "_source": ["title", "url", "host", "description", "language", "published_at", "country"],
        "query": _news_query(query, fields)
        if query.news_only
        else _text_query(query.text or "", fields),
        # Applied after the facets are counted.
        "post_filter": {"bool": {"filter": list(filters.values())}},
        "aggs": {
            "hosts": facet("hosts", "host"),
            "languages": facet("languages", "language"),
            "countries": facet("countries", "country", 100),
            "sports": facet("sports", "sport", 30),
        },
        "highlight": {
            **marks,
            "fields": {
                "title": {"number_of_fragments": 0},
                "stemmed.*.title": {"number_of_fragments": 0},
                "content": {**snippet, "no_match_size": 200},
                "stemmed.*.content": snippet,
            },
        },
    }
    if query.text:
        body["suggest"] = {
            "words": {
                "text": query.text,
                "term": {"field": "content", "suggest_mode": "missing", "min_word_length": 4},
            }
        }
    if query.sort is Sort.NEWEST or not query.text:
        body["sort"] = [{"published_at": {"order": "desc", "missing": "_last"}}, "_score"]
    return body


def _text_query(text: str, fields: list[str]) -> dict[str, Any]:
    return {
        "bool": {
            "must": {
                "multi_match": {
                    "query": text,
                    "fields": fields,
                    "type": "best_fields",
                    "tie_breaker": 0.3,
                    # Short queries need every word, longer ones three quarters of them.
                    "minimum_should_match": "3<75%",
                }
            },
            "should": [
                {"match_phrase": {"title": {"query": text, "slop": 1, "boost": 4}}},
                {"match_phrase": {"content": {"query": text, "slop": 2, "boost": 2}}},
            ],
        }
    }


def _news_query(query: Query, fields: list[str]) -> dict[str, Any]:
    """Articles only. Relevance halves within about three days, because news gets old."""
    conditions: list[dict[str, Any]] = [{"exists": {"field": "section"}}]
    if query.section:
        conditions.append(
            {"terms": {"section": SECTION_GROUPS.get(query.section, [query.section])}}
        )
    if query.transfer:
        conditions.append({"term": {"transfer": True}})
    matching = _text_query(query.text, fields) if query.text else {"match_all": {}}
    return {
        "function_score": {
            "query": {"bool": {"must": matching, "filter": conditions}},
            "gauss": {"published_at": {"origin": "now", "offset": "6h", "scale": "3d"}},
        }
    }


def _result(hit: dict[str, Any]) -> Result:
    source, highlights = hit["_source"], hit.get("highlight", {})
    title = _best(highlights, "title") or source["title"] or source["url"]
    snippet = _best(highlights, "content") or source["description"]
    return Result(
        title=segments(title),
        snippet=segments(" ".join(snippet.split())),
        url=source["url"],
        host=source["host"],
        language=source["language"],
        published_at=source["published_at"],
        country=source.get("country"),
    )


def _best(highlights: dict[str, list[str]], field: str) -> str:
    """The version with the most matches, from the exact and the stemmed form of a field."""
    versions = [
        " … ".join(fragments)
        for name, fragments in highlights.items()
        if name.rpartition(".")[2] == field
    ]
    return max(versions, key=lambda text: text.count(_START), default="")


def segments(marked: str) -> list[Segment]:
    result = []
    for number, part in enumerate(_MARKED.split(marked)):
        if clean := part.replace(_START, "").replace(_END, ""):
            result.append(Segment(clean, match=number % 2 == 1))
    return result


def _buckets(aggregation: dict[str, Any]) -> list[Bucket]:
    return [Bucket(bucket["key"], bucket["doc_count"]) for bucket in aggregation["buckets"]]


def _correction(text: str, words: list[dict[str, Any]]) -> str | None:
    """The query with words that the index does not know replaced by close ones that it does."""
    corrected = text
    for word in reversed(words):  # from the end, so that earlier positions stay valid
        if word["options"]:
            start, end = word["offset"], word["offset"] + word["length"]
            corrected = corrected[:start] + word["options"][0]["text"] + corrected[end:]
    return corrected if corrected != text else None
