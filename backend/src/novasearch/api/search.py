"""Public search endpoints."""

import asyncio
from itertools import chain, zip_longest
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict

from novasearch.api.rate_limit import enforce_rate_limit
from novasearch.search import engine
from novasearch.search.engine import MAX_RESULTS, Period, SearchEngine, Sort
from novasearch.search.wikimedia import Wikimedia, file_name

PAGE_SIZE = 10
NEWS_PAGE_SIZE = 20
IMAGE_PAGE_SIZE = 20  # pages with images
MAX_IMAGE_PAGES = 20

type Section = Literal["news", "sport", "finance", "markets", "stocks", "crypto"]

router = APIRouter(prefix="/api/v1", tags=["search"], dependencies=[Depends(enforce_rate_limit)])


def _not_blank(text: str) -> str:
    text = " ".join(text.replace("\0", " ").split())
    if not text:
        raise ValueError("must not be blank")
    return text


SearchText = Annotated[str, Query(max_length=200), AfterValidator(_not_blank)]


class _Model(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Segment(_Model):
    """A piece of text. ``match`` is true where it matches the query."""

    text: str
    match: bool


class Result(_Model):
    title: list[Segment]
    snippet: list[Segment]
    url: str
    host: str
    language: str | None
    published_at: str | None
    country: str | None


class Bucket(_Model):
    value: str
    count: int


class SearchResponse(_Model):
    query: str | None
    page: int
    pages: int
    total: int
    total_is_exact: bool
    took_ms: int
    results: list[Result]
    hosts: list[Bucket]
    languages: list[Bucket]
    countries: list[Bucket]
    sports: list[Bucket]
    correction: str | None


class Image(_Model):
    """``credit`` names author and license where the source gives them. Check before reuse."""

    url: str
    title: str
    page_url: str
    host: str
    width: int | None
    height: int | None
    credit: str | None


class ImageResponse(_Model):
    query: str
    page: int
    more: bool
    images: list[Image]


class Suggestions(_Model):
    suggestions: list[str]


class Overview(_Model):
    documents: int
    hosts: list[Bucket]


def _engine(request: Request) -> SearchEngine:
    found: SearchEngine = request.app.state.search
    return found


Engine = Annotated[SearchEngine, Depends(_engine)]


@router.get("/search")
async def search(
    search_engine: Engine,
    q: SearchText,
    page: Annotated[int, Query(ge=1, le=MAX_RESULTS // PAGE_SIZE)] = 1,
    host: Annotated[str | None, Query(max_length=253)] = None,
    language: Annotated[str | None, Query(pattern="^[a-z]{2,3}$")] = None,
    period: Period | None = None,
    sort: Sort = Sort.RELEVANCE,
) -> SearchResponse:
    """Search the index. Matching words are marked as segments, not as HTML."""
    return await _answer(
        search_engine,
        page,
        engine.Query(q, host, language, period, sort, (page - 1) * PAGE_SIZE, PAGE_SIZE),
    )


@router.get("/news")
async def news(
    search_engine: Engine,
    q: Annotated[
        str | None, Query(max_length=200), BeforeValidator(lambda text: text or None)
    ] = None,
    section: Section | None = None,
    country: Annotated[str | None, Query(pattern="^[a-z]{2}$")] = None,
    sport: Annotated[str | None, Query(pattern="^[a-z-]{2,20}$")] = None,
    transfer: bool = False,
    page: Annotated[int, Query(ge=1, le=MAX_RESULTS // NEWS_PAGE_SIZE)] = 1,
    host: Annotated[str | None, Query(max_length=253)] = None,
    language: Annotated[str | None, Query(pattern="^[a-z]{2,3}$")] = None,
    period: Period | None = None,
    sort: Sort = Sort.RELEVANCE,
) -> SearchResponse:
    """Articles from news feeds. Without ``q`` the newest come first.

    ``markets`` means stocks and crypto. ``finance`` contains both as well.
    """
    query = engine.Query(
        _not_blank(q) if q and q.strip("\0 ") else None,
        host,
        language,
        period,
        sort,
        (page - 1) * NEWS_PAGE_SIZE,
        NEWS_PAGE_SIZE,
        news_only=True,
        section=section,
        country=country,
        sport=sport,
        transfer=transfer,
    )
    return await _answer(search_engine, page, query)


async def _answer(search_engine: SearchEngine, page: int, query: engine.Query) -> SearchResponse:
    found = await search_engine.search(query)
    reachable = min(found.total, MAX_RESULTS)
    return SearchResponse(
        query=query.text,
        page=page,
        pages=-(-reachable // query.size),
        total=found.total,
        total_is_exact=found.total_is_exact,
        took_ms=found.took_ms,
        results=[Result.model_validate(result) for result in found.results],
        hosts=_models(found.hosts),
        languages=_models(found.languages),
        countries=_models(found.countries),
        sports=_models(found.sports),
        correction=found.correction,
    )


def _models(buckets: list[engine.Bucket]) -> list[Bucket]:
    return [Bucket.model_validate(bucket) for bucket in buckets]


@router.get("/images")
async def images(
    request: Request,
    search_engine: Engine,
    q: SearchText,
    page: Annotated[int, Query(ge=1, le=MAX_IMAGE_PAGES)] = 1,
    language: Annotated[str, Query(pattern="^(en|tr)$")] = "en",
) -> ImageResponse:
    """Images from crawled pages, mixed with free images from Wikipedia and Wikimedia Commons.

    ``language`` chooses the Wikipedia that is asked.
    """
    wikimedia: Wikimedia | None = request.app.state.wikimedia

    async def nothing() -> tuple[list[engine.Image], list[engine.Image]]:
        return [], []

    own, (articles, files) = await asyncio.gather(
        search_engine.images(q, (page - 1) * IMAGE_PAGE_SIZE, IMAGE_PAGE_SIZE),
        wikimedia.search(q, language, page) if wikimedia else nothing(),
    )
    found: dict[str, engine.Image] = {}
    for image in chain.from_iterable(zip_longest(articles, own, files)):
        if image:
            wiki = image.host.endswith((".wikipedia.org", ".wikimedia.org"))
            found.setdefault(file_name(image.url) if wiki else image.url, image)
    return ImageResponse(
        query=q,
        page=page,
        more=page < MAX_IMAGE_PAGES and (bool(files) or len(own) >= IMAGE_PAGE_SIZE),
        images=[Image.model_validate(image) for image in found.values()],
    )


@router.get("/suggest")
async def suggest(search_engine: Engine, q: SearchText, response: Response) -> Suggestions:
    """Complete a query while it is being typed, from the titles of indexed pages."""
    response.headers["Cache-Control"] = "public, max-age=60"
    return Suggestions(suggestions=await search_engine.suggest(q))


@router.get("/overview")
async def overview(search_engine: Engine) -> Overview:
    """What the index contains: the number of pages and the largest sites."""
    return Overview.model_validate(await search_engine.overview())
