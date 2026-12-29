import asyncio
import os
import time
from collections.abc import AsyncIterator

import pytest

from novasearch.crawler.extract import parse_page
from novasearch.crawler.sandbox import ParseAbortedError, Sandbox
from novasearch.crawler.sitemaps import SitemapError, parse_sitemap

URL = "https://example.com/"


@pytest.fixture
async def sandbox() -> AsyncIterator[Sandbox]:
    async with Sandbox(1, time_limit_seconds=2) as running:
        yield running


async def test_hostile_page_is_killed_and_the_next_one_works(sandbox: Sandbox) -> None:
    await sandbox.run(parse_page, b"warm up", None, URL, "")
    start = time.monotonic()
    ticks = 0

    async def tick() -> None:
        nonlocal ticks
        while True:
            await asyncio.sleep(0.05)
            ticks += 1

    ticking = asyncio.create_task(tick())
    with pytest.raises(ParseAbortedError):
        await sandbox.run(parse_page, b"<div>" * 1_000_000, None, URL, "")
    ticking.cancel()
    assert time.monotonic() - start < 5
    assert ticks > 10, "the event loop was blocked"

    page = await sandbox.run(parse_page, b"<title>Fine</title>", None, URL, "")
    assert page.document is not None
    assert page.document.title == "Fine"


async def test_memory_limit(sandbox: Sandbox) -> None:
    with pytest.raises(ParseAbortedError):
        await sandbox.run(bytearray, 2 * 1024**3)


async def test_crash_is_contained(sandbox: Sandbox) -> None:
    with pytest.raises(ParseAbortedError):
        await sandbox.run(os.abort)
    assert await sandbox.run(len, "still works") == 11


async def test_ordinary_errors_pass_through(sandbox: Sandbox) -> None:
    with pytest.raises(SitemapError):
        await sandbox.run(parse_sitemap, b"not xml", URL)
