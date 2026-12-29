"""The public search API, from stored pages to JSON."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from opensearchpy import AsyncOpenSearch

from conftest import serve
from novasearch.api.app import create_app
from novasearch.config import Settings
from novasearch.indexing.index import SearchIndex, open_client
from novasearch.indexing.schema import FINGERPRINT, MAPPINGS, SETTINGS, IndexedPage, to_document
from novasearch.resources import Resources

pytestmark = pytest.mark.integration

INDEX = f"novasearch-test-{FINGERPRINT}-1"
FILLER = "The text is for a test and it is as long as it has to be with the words in it. " * 3
DOLGU = "Bu bir deneme ve çok kısa değil, daha uzun bir metin için gibi olan her şey var. " * 3
NOW = datetime.now(UTC)
PAGES = [
    (
        "docs.test",
        "/files",
        "Reading and writing files | Docs",
        f"Read a file. {FILLER}",
    ),
    ("docs.test", "/python", "Python tutorial | Docs", f"Learn Python step by step. {FILLER}"),
    ("blog.test", "/a", "My holiday", f"I took a book about python snakes. {FILLER}"),
    ("blog.test", "/b", "Kitap önerileri", f"En sevdiğim kitapları yazdım. {DOLGU}"),
    ("blog.test", "/x", "<script>alert(1)</script>", f"Dangerous <b>markup</b> here. {FILLER}"),
]
NEWS = [
    ("tr", "news", "/haber/spor/1", "Galatasaray transferi duyurdu", timedelta(hours=1)),
    ("tr", "news", "/haber/dunya/2", "Zirvede python tartışması", timedelta(hours=2)),
    ("us", "sport", "/3", "Swimming record falls", timedelta(days=9)),
    ("us", "finance", "/4", "Python maker stock rises", timedelta(days=20)),
    ("us", "finance", "/5", "Central bank holds rates", timedelta(days=21)),
    ("tr", "crypto", "/6", "Token satışı", timedelta(days=22)),
]
PUBLISHED = {"/a": NOW - timedelta(days=2), "/python": NOW - timedelta(days=400)}


@pytest.fixture
async def opensearch(settings: Settings) -> AsyncIterator[AsyncOpenSearch]:
    client = open_client(settings)
    await client.indices.delete(index="novasearch-test*", ignore_unavailable=True)
    yield client
    await client.indices.delete(index="novasearch-test*", ignore_unavailable=True)
    await client.close()


@pytest.fixture
async def api(client: httpx.AsyncClient, opensearch: AsyncOpenSearch) -> httpx.AsyncClient:
    await opensearch.indices.create(
        index=INDEX,
        body={"settings": SETTINGS, "mappings": MAPPINGS, "aliases": {"novasearch-test": {}}},
    )
    lines: list[Any] = []
    for number, (host, path, title, content) in enumerate(PAGES):
        page = IndexedPage(
            number, 1, f"https://{host}{path}", host, title, "", content, None,
            PUBLISHED.get(path), None,
        )  # fmt: skip
        lines += [{"index": {"_id": number}}, to_document(page)]
    for number, (country, section, path, title, ago) in enumerate(NEWS, len(PAGES)):
        page = IndexedPage(
            number, 1, f"https://news.test{path}", "news.test", title, "", title, None, None, None,
            NOW - ago, country, section,
        )  # fmt: skip
        lines += [{"index": {"_id": number}}, to_document(page)]
    result = await opensearch.bulk(body=lines, index=INDEX, params={"refresh": "true"})
    assert not result["errors"]
    return client


async def paths(api: httpx.AsyncClient, to: str = "search", **params: Any) -> list[str]:
    response = await api.get(f"/api/v1/{to}", params=params)
    assert response.status_code == 200, response.text
    return [httpx.URL(result["url"]).path for result in response.json()["results"]]


async def test_finds_and_orders_by_relevance(api: httpx.AsyncClient) -> None:
    assert await paths(api, q="python", language="en") == ["/python", "/a"]
    assert await paths(api, q="read files") == ["/files"]
    assert await paths(api, q="kitap") == ["/b"]
    assert await paths(api, q="nonexistentword") == []


async def test_news_lists_the_newest_first(api: httpx.AsyncClient) -> None:
    assert await paths(api, "news") == [
        "/haber/spor/1",
        "/haber/dunya/2",
        "/3",
        "/4",
        "/5",
        "/6",
    ]
    assert await paths(api, "news", section="news") == ["/haber/dunya/2"]
    assert await paths(api, "news", section="sport") == ["/haber/spor/1", "/3"]
    assert await paths(api, "news", section="sport", sport="swimming") == ["/3"]
    assert await paths(api, "news", section="sport", transfer="true") == ["/haber/spor/1"]
    assert await paths(api, "news", country="us") == ["/3", "/4", "/5"]
    assert await paths(api, "news", section="finance") == ["/4", "/5", "/6"]
    assert await paths(api, "news", section="markets") == ["/4", "/6"]
    assert await paths(api, "news", section="crypto") == ["/6"]


async def test_news_search_prefers_recent_articles(api: httpx.AsyncClient) -> None:
    assert await paths(api, "news", q="python") == ["/haber/dunya/2", "/4"]
    body = (await api.get("/api/v1/news", params={"q": " "})).json()
    assert (body["query"], body["total"]) == (None, 6)
    assert body["countries"] == [{"value": "tr", "count": 3}, {"value": "us", "count": 3}]
    assert body["sports"][0]["count"] == 1
    assert body["results"][0]["country"] == "tr"


@pytest.mark.parametrize("params", [{"section": "x"}, {"country": "TUR"}, {"sport": "../"}])
async def test_news_rejects_bad_filters(api: httpx.AsyncClient, params: dict[str, Any]) -> None:
    assert (await api.get("/api/v1/news", params=params)).status_code == 422


async def test_marks_matches_as_data_not_html(api: httpx.AsyncClient) -> None:
    body = (await api.get("/api/v1/search", params={"q": "kitap"})).json()
    [result] = body["results"]
    assert {"text": "kitapları", "match": True} in result["snippet"]
    body = (await api.get("/api/v1/search", params={"q": "dangerous markup"})).json()
    title = "".join(segment["text"] for segment in body["results"][0]["title"])
    assert title == "<script>alert(1)</script>"


async def test_filters_and_facets(api: httpx.AsyncClient) -> None:
    body = (await api.get("/api/v1/search", params={"q": "python", "host": "docs.test"})).json()
    assert [result["host"] for result in body["results"]] == ["docs.test"]
    assert body["total"] == 1
    assert {"docs.test", "blog.test"} <= {bucket["value"] for bucket in body["hosts"]}
    assert await paths(api, q="python", period="week", host="blog.test") == ["/a"]
    assert await paths(api, q="python", language="tr") == []


async def test_newest_first(api: httpx.AsyncClient) -> None:
    assert (await paths(api, q="python", sort="newest"))[0] == "/haber/dunya/2"


async def test_corrects_typing_errors(api: httpx.AsyncClient) -> None:
    body = (await api.get("/api/v1/search", params={"q": "pyhton tutorial"})).json()
    assert body["correction"] == "python tutorial"
    assert (await api.get("/api/v1/search", params={"q": "python"})).json()["correction"] is None


async def test_pages(api: httpx.AsyncClient) -> None:
    body = (await api.get("/api/v1/search", params={"q": "text", "page": 2})).json()
    assert (body["total"], body["pages"], body["results"]) == (4, 1, [])


@pytest.mark.parametrize(
    "params",
    [
        {}, {"q": ""}, {"q": " \0 "}, {"q": "x" * 201}, {"q": "a", "page": 0},
        {"q": "a", "page": 101}, {"q": "a", "sort": "x"}, {"q": "a", "language": "../"},
    ],
)  # fmt: skip
async def test_rejects_bad_input(api: httpx.AsyncClient, params: dict[str, Any]) -> None:
    assert (await api.get("/api/v1/search", params=params)).status_code == 422


@pytest.mark.parametrize("q", ['"', "a AND (", "*:*", "title:x", "\\", "{}", "ş" * 200, "🙂"])
async def test_odd_queries_are_plain_text(api: httpx.AsyncClient, q: str) -> None:
    for path in ("search", "suggest"):
        assert (await api.get(f"/api/v1/{path}", params={"q": q})).status_code == 200


async def test_suggestions(api: httpx.AsyncClient) -> None:
    async def suggest(q: str) -> list[str]:
        response = await api.get("/api/v1/suggest", params={"q": q})
        return list(response.json()["suggestions"])

    assert await suggest("python tut") == ["Python tutorial"]
    assert await suggest("writing fi") == ["Reading and writing files"]
    assert await suggest("onerileri") == ["Kitap önerileri"]
    assert await suggest("zzz") == []


async def test_overview(api: httpx.AsyncClient) -> None:
    assert (await api.get("/api/v1/overview")).json() == {
        "documents": 11,
        "hosts": [
            {"value": "news.test", "count": 6},
            {"value": "blog.test", "count": 3},
            {"value": "docs.test", "count": 2},
        ],
    }


async def test_ready_with_an_index(api: httpx.AsyncClient) -> None:
    assert (await api.get("/health/ready")).json()["status"] == "ready"


async def test_missing_index_and_missing_server(
    client: httpx.AsyncClient, settings: Settings, opensearch: AsyncOpenSearch
) -> None:
    missing = await client.get("/api/v1/search", params={"q": "a"})
    assert missing.status_code == 503
    assert missing.headers["content-type"] == "application/problem+json"
    down = Settings(**{**settings.model_dump(), "opensearch_url": "http://127.0.0.1:1"})
    async with serve(create_app(down)) as other:
        assert (await other.get("/api/v1/search", params={"q": "a"})).status_code == 503
        assert (await other.get("/health/ready")).json()["status"] == "degraded"


async def test_empty_index(
    client: httpx.AsyncClient, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    index = SearchIndex(opensearch, resources.engine, resources.sessions, "novasearch-test")
    async with asyncio.timeout(30):
        await index.ensure()
    assert (await client.get("/api/v1/overview")).json() == {"documents": 0, "hosts": []}
    assert (await client.get("/api/v1/search", params={"q": "a"})).json()["total"] == 0


async def test_images(api: httpx.AsyncClient, opensearch: AsyncOpenSearch) -> None:
    def image(name: str, text: str) -> dict[str, Any]:
        return {"url": f"https://cdn.test/{name}.jpg", "text": text}

    galleries = [
        [image(f"g{number}", f"Atatürk portrait {number}") for number in range(5)],
        [image("horse", "A horse"), image("ata", "Atatürk ve Latife"), image("g0", "Atatürk")],
    ]
    lines: list[Any] = []
    for number, gallery in enumerate(galleries, 100):
        page = IndexedPage(
            number, 1, f"https://p.test/{number}", "p.test", "Page", "", FILLER, None, None, None,
            images=gallery,
        )  # fmt: skip
        lines += [{"index": {"_id": number}}, to_document(page)]
    result = await opensearch.bulk(body=lines, index=INDEX, params={"refresh": "true"})
    assert not result["errors"]

    async def names(**params: Any) -> list[str]:
        response = await api.get("/api/v1/images", params=params)
        assert response.status_code == 200, response.text
        return [item["url"][17:-4] for item in response.json()["images"]]

    found = await names(q="ataturk")
    assert "ata" in found
    assert "horse" not in found
    assert len(found) == len(set(found))
    assert sum(name[0] == "g" for name in found) <= 3
    assert await names(q="horse") == ["horse"]
    assert await names(q="Page") == []
    assert await names(q="ataturk", page=2) == []
    assert (await api.get("/api/v1/images", params={"q": " "})).status_code == 422
