"""Answers of Wikimedia, and what happens without them."""

from collections.abc import AsyncIterator
from typing import Any

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from redis.asyncio import Redis

from novasearch.search import wikimedia
from novasearch.search.wikimedia import Wikimedia, file_name, parse_articles, parse_files

UPLOAD = "https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab"


def file(index: int, title: str, **changes: Any) -> dict[str, Any]:
    details = {
        "Artist": {"value": '<a href="//x">Ann &amp; Bo</a>'},
        "LicenseShortName": {"value": "CC BY 4.0"},
        "Categories": {"value": changes.pop("categories", "Cats|Animals")},
    }
    info = {
        "thumburl": f"{UPLOAD}/{title}.jpg/500px-{title}.jpg",
        "thumbwidth": 500,
        "thumbheight": 333,
        "url": "https://upload.wikimedia.org/full.jpg",
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{title}.jpg",
        "extmetadata": details,
    }
    return {"index": index, "title": f"File:{title}.jpg", "imageinfo": [info | changes]}


def answer(*pages: Any) -> dict[str, Any]:
    return {"query": {"pages": list(pages)}}


def test_files_come_in_order_with_their_credit() -> None:
    first, second = parse_files(answer(file(2, "Dog"), file(1, "Cat")))
    assert (first.title, second.title) == ("Cat", "Dog")
    assert (first.width, first.height) == (500, 333)
    assert first.credit == "Ann & Bo, CC BY 4.0"
    assert first.page_url == "https://commons.wikimedia.org/wiki/File:Cat.jpg"


def test_unsuitable_files_are_left_out() -> None:
    assert not parse_files(answer(file(1, "Statue", categories="Nude women|Statues")))
    assert not parse_files(answer(file(1, "Naked_person")))
    assert parse_files(answer(file(1, "Essex", categories="Sussex|Sex differences in birds")))
    assert not parse_files(answer(file(1, "Cat", thumburl="https://evil.test/a.jpg")))
    assert not parse_files(answer(file(1, "Cat", descriptionurl="javascript:alert(1)")))


def test_articles() -> None:
    page = {
        "index": 1,
        "title": "Kedi",
        "fullurl": "https://tr.wikipedia.org/wiki/Kedi",
        "thumbnail": {"source": f"{UPLOAD}/Cat.jpg/500px-Cat.jpg", "width": 500, "height": 333},
    }
    [image] = parse_articles(answer(page, {"index": 2, "title": "No image"}), "tr.wikipedia.org")
    assert (image.title, image.host, image.credit) == ("Kedi", "tr.wikipedia.org", None)


@pytest.mark.parametrize(
    "broken", [None, [], {}, {"query": []}, answer(None, {}, {"imageinfo": [1]}), {"query": {}}]
)
def test_broken_answers(broken: Any) -> None:
    assert parse_files(broken) == []
    assert parse_articles(broken, "x") == []


def test_one_file_has_one_name() -> None:
    assert file_name(f"{UPLOAD}/Cat.jpg/500px-Cat.jpg") == file_name(f"{UPLOAD}/Cat.jpg")


@pytest.fixture
async def source(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[tuple[Wikimedia, list[Any]]]:
    """Redis does not answer here, which must not matter. ``replies`` holds what the site says."""
    replies: list[Any] = []

    async def reply(_request: web.Request) -> web.StreamResponse:
        response = replies[0]
        return (
            web.Response(status=response)
            if isinstance(response, int)
            else web.json_response(response)
        )

    application = web.Application()
    application.router.add_get("/w/api.php", reply)
    async with TestServer(application) as server, aiohttp.ClientSession() as session:
        original = session.get

        def get(url: str, **options: Any) -> Any:
            return original(server.make_url("/w/api.php"), **options)

        monkeypatch.setattr(session, "get", get)
        redis = Redis(host="127.0.0.1", port=1, socket_connect_timeout=0.1)
        yield Wikimedia(session, redis), replies
        await redis.aclose()


async def test_search(source: tuple[Wikimedia, list[Any]]) -> None:
    engine, replies = source
    replies.append(answer(file(1, "Cat")))
    articles, files = await engine.search("cat", "en", 1)
    assert (articles, [image.title for image in files]) == ([], ["Cat"])


@pytest.mark.parametrize("problem", [500, 302, 429, {"error": {"code": "x"}}, [1], "text"])
async def test_problems_mean_no_images(source: tuple[Wikimedia, list[Any]], problem: Any) -> None:
    engine, replies = source
    replies.append(problem)
    assert await engine.search("cat", "en", 1) == ([], [])


async def test_a_large_answer_is_refused(
    source: tuple[Wikimedia, list[Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(wikimedia, "MAX_BYTES", 100)
    engine, replies = source
    replies.append(answer(file(1, "Cat")))
    assert await engine.search("cat", "en", 1) == ([], [])
