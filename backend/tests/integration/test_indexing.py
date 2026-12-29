"""Indexing with a real PostgreSQL and a real OpenSearch."""

import asyncio
import random
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import pytest
from opensearchpy import AsyncOpenSearch, OpenSearchException
from sqlalchemy import text

from novasearch.config import Settings
from novasearch.crawler.fingerprint import content_hash, minhash_bands
from novasearch.indexing import duplicates, schema
from novasearch.indexing.index import IndexUnavailableError, SearchIndex, open_client
from novasearch.indexing.worker import Indexer
from novasearch.resources import Resources
from novasearch.search.baseline import bm25

pytestmark = pytest.mark.integration

ALIAS = "novasearch-test"


def prose(seed: int, words: int = 300) -> str:
    """Repeatable text that shares nothing with the text of another seed."""
    rng = random.Random(seed)  # noqa: S311  # test data
    return " ".join(f"w{seed}x{rng.randrange(5000)}" for _ in range(words))


def edited(content: str, position: int = 150) -> str:
    words = content.split()
    return " ".join([*words[:position], "edited", *words[position + 1 :]])


class Pages:
    """Writes documents the way the crawler does."""

    def __init__(self, resources: Resources) -> None:
        self._sessions = resources.sessions

    async def query(self, sql: str, **values: Any) -> list[Any]:
        async with self._sessions.begin() as session:
            result = await session.execute(text(sql), values)
            return [tuple(row) for row in result] if result.returns_rows else []

    async def url(self, path: str) -> int:
        await self.query("""INSERT INTO hosts (scheme, hostname, port)
                            VALUES ('https', 'site.test', 443) ON CONFLICT DO NOTHING""")
        [(url_id,)] = await self.query(
            """INSERT INTO urls (host_id, url) SELECT id, :url FROM hosts
               ON CONFLICT (url) DO UPDATE SET url = excluded.url RETURNING id""",
            url=f"https://site.test/{path}",
        )
        return int(url_id)

    async def put(
        self, path: str, content: str, title: str = "", canonical: str | None = None
    ) -> int:
        url_id = await self.url(path)
        await self.query(
            """INSERT INTO documents AS d (url_id, title, content, content_hash, minhash,
                                           canonical_url_id)
               VALUES (:id, :title, :content, :hash, :minhash, :canonical)
               ON CONFLICT (url_id) DO UPDATE SET title = excluded.title, removed_at = NULL,
                   content = excluded.content, content_hash = excluded.content_hash,
                   minhash = excluded.minhash, canonical_url_id = excluded.canonical_url_id,
                   version = d.version + 1, updated_at = now()""",
            id=url_id,
            title=title or path,
            content=content,
            hash=content_hash(content),
            minhash=minhash_bands(content),
            canonical=await self.url(canonical) if canonical else None,
        )
        return url_id

    async def remove(self, path: str) -> None:
        await self.query(
            """UPDATE documents SET removed_at = now(), version = version + 1, updated_at = now()
               WHERE url_id = :id""",
            id=await self.url(path),
        )


@pytest.fixture
def pages(resources: Resources) -> Pages:
    return Pages(resources)


@pytest.fixture
async def opensearch(settings: Settings) -> AsyncIterator[AsyncOpenSearch]:
    client = open_client(settings)
    await client.indices.delete(index=f"{ALIAS}*", ignore_unavailable=True)
    yield client
    await client.indices.delete(index=f"{ALIAS}*", ignore_unavailable=True)
    await client.close()


@pytest.fixture
def index(opensearch: AsyncOpenSearch, resources: Resources) -> SearchIndex:
    return SearchIndex(opensearch, resources.engine, resources.sessions, ALIAS)


@pytest.fixture
def run(index: SearchIndex, resources: Resources) -> Callable[[], Awaitable[None]]:
    async def until_idle() -> None:
        async with asyncio.timeout(60):
            await Indexer(index, resources.sessions).run(until_idle=True)

    return until_idle


type Run = Callable[[], Awaitable[None]]


async def contents(client: AsyncOpenSearch) -> dict[str, dict[str, Any]]:
    """Everything in the index: id to version and source."""
    await client.indices.refresh(index=ALIAS)
    found = await client.search(
        index=ALIAS, body={"size": 1000, "version": True, "query": {"match_all": {}}}
    )
    return {
        hit["_id"]: {"version": hit["_version"], **hit["_source"]} for hit in found["hits"]["hits"]
    }


async def titles(client: AsyncOpenSearch) -> list[str]:
    return sorted(document["title"] for document in (await contents(client)).values())


async def test_new_changed_and_removed_pages_reach_the_index(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch
) -> None:
    await pages.put("a", prose(1), "First")
    await pages.put("b", prose(2), "Second")
    await run()
    assert await titles(opensearch) == ["First", "Second"]

    await pages.put("a", prose(3), "Changed")
    await pages.remove("b")
    await run()
    assert await titles(opensearch) == ["Changed"]

    await pages.put("b", prose(2), "Back")
    await run()
    assert await titles(opensearch) == ["Back", "Changed"]
    assert await pages.query("SELECT count(*) FROM documents WHERE indexed_version < version") == [
        (0,)
    ]


async def test_analyzers_match_word_forms(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch
) -> None:
    turkish = "Bu bir deneme ve çok kısa değil, daha uzun bir metin için gibi olan her şey var. "
    english = "The text is for a test and it is as long as it has to be with the words in it. "
    await pages.put("tr", turkish * 2 + "Eski kitapları okudum. IŞIK açık.", "Türkçe sayfa")
    await pages.put("en", english * 2 + "Crawlers were indexing pages.", "English page")
    await run()
    await opensearch.indices.refresh(index=ALIAS)

    async def found(query: str) -> set[str]:
        return {hit.title for hit in await bm25(opensearch, ALIAS, query)}

    for query in ("kitap", "KİTAPLAR", "ışık", "isik", "turkce"):
        assert await found(query) == {"Türkçe sayfa"}, query
    for query in ("crawler", "indexed", "page"):
        assert await found(query) == {"English page"}, query
    assert await found("site test") == {"Türkçe sayfa", "English page"}, "words of the URL"
    assert await found("nothing-like-this") == set()


async def test_only_one_of_several_copies_is_indexed(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch
) -> None:
    original = prose(1)
    await pages.put("original", original)
    await pages.put("exact", original)
    await pages.put("near", edited(original))
    await pages.put("other", prose(2))
    await run()
    assert await titles(opensearch) == ["original", "other"]


async def test_similar_but_different_pages_are_kept(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch
) -> None:
    await pages.put("loading-1", "Loading")
    await pages.put("loading-2", "Loading")
    await pages.put("empty-1", "")
    await pages.put("empty-2", "")
    # Equal fingerprint, different text: the texts themselves must decide.
    await pages.put("one", prose(1))
    await pages.put("two", prose(2))
    await pages.query("UPDATE documents SET minhash = '{7}' WHERE title IN ('one', 'two')")
    await run()
    assert len(await titles(opensearch)) == 6


async def test_a_copy_takes_over_when_the_original_goes(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch
) -> None:
    for name in ("a", "b", "c"):
        await pages.put(name, prose(1))
    await run()
    assert await titles(opensearch) == ["a"]
    await pages.remove("a")
    await run()
    assert await titles(opensearch) == ["b"]
    await pages.put("b", prose(9))
    await run()
    assert await titles(opensearch) == ["b", "c"]


@pytest.mark.parametrize("canonical_first", [True, False])
async def test_canonical_page_is_preferred(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch, canonical_first: bool
) -> None:
    content = prose(1)
    if canonical_first:
        await pages.put("main", content)
        await run()
    await pages.put("main?ref=x", edited(content), canonical="main")
    await run()
    if not canonical_first:
        assert await titles(opensearch) == ["main?ref=x"], "the canonical page is unknown so far"
        await pages.put("main", content)
        await run()
    assert await titles(opensearch) == ["main"]


async def test_wrong_and_circular_canonicals_do_no_harm(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch
) -> None:
    await pages.put("home", prose(1))
    await pages.put("article", prose(2), canonical="home")
    await pages.put("x", prose(3), canonical="y")
    await pages.put("y", prose(3), canonical="x")
    await run()
    found = await titles(opensearch)
    assert "article" in found
    assert len({"x", "y"} & set(found)) >= 1


async def test_random_changes_leave_index_and_rebuild_equal(
    pages: Pages, run: Run, index: SearchIndex, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    """The exit criterion of Phase 3, with several indexers and changes while they run."""
    rng = random.Random(42)  # noqa: S311
    texts = [prose(n) for n in range(6)]
    texts += [edited(content) for content in texts]
    await index.ensure()

    async def change(worker: int) -> None:
        for _ in range(60):
            name = f"p{worker}-{rng.randrange(8)}"
            if rng.random() < 0.2:
                await pages.remove(name)
            else:
                canonical = f"p{worker}-{rng.randrange(8)}" if rng.random() < 0.3 else None
                await pages.put(
                    name, rng.choice(texts), canonical=None if canonical == name else canonical
                )
            await asyncio.sleep(0.01)

    indexers = [Indexer(index, resources.sessions) for _ in range(3)]
    running = [asyncio.create_task(indexer.run()) for indexer in indexers]
    changes = [asyncio.create_task(change(worker)) for worker in range(3)]
    await asyncio.sleep(0.2)
    await index.rebuild()  # in the middle of everything
    await asyncio.gather(*changes)
    for indexer in indexers:
        indexer.stop()
    await asyncio.gather(*running)
    await run()

    incremental = await contents(opensearch)
    expected = await pages.query(
        "SELECT url_id FROM documents WHERE removed_at IS NULL AND duplicate_of IS NULL"
    )
    assert set(incremental) == {str(url_id) for (url_id,) in expected}
    before = await index.current()
    await index.rebuild()
    assert await index.current() != before
    assert await contents(opensearch) == incremental

    chains = """SELECT count(*) FROM documents copy JOIN documents original
                ON original.url_id = copy.duplicate_of
                WHERE copy.removed_at IS NULL AND (original.duplicate_of IS NOT NULL
                                                   OR original.removed_at IS NOT NULL)"""
    assert await pages.query(chains) == [(0,)]
    same = """SELECT count(*) - count(DISTINCT content_hash) FROM documents
              WHERE removed_at IS NULL AND duplicate_of IS NULL AND canonical_url_id IS NULL"""
    assert await pages.query(same) == [(0,)]


async def test_change_that_only_reached_the_old_index_is_repeated(
    pages: Pages, run: Run, index: SearchIndex, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    """A page changes, and is indexed, after the rebuild copied it and before the switch."""
    await pages.put("a", prose(1), "Old")
    await run()
    original = index._switch

    async def late_change(name: str) -> None:
        await pages.put("a", prose(2), "New")
        await duplicates.examine(resources.sessions, 10)
        assert await index.write_changes() == 1
        await original(name)

    index._switch = late_change  # type: ignore[method-assign]
    await index.rebuild()
    assert await titles(opensearch) == ["Old"]
    await run()
    assert await titles(opensearch) == ["New"]


async def test_decision_during_a_rebuild_is_repeated(
    pages: Pages, run: Run, index: SearchIndex, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    """The rebuild copies a page that is examined only later, and turns out to be a copy."""
    await pages.put("original", prose(1))
    await run()
    await pages.put("copy", prose(1))
    await pages.query("UPDATE documents SET updated_at = now() - interval '1 day'")
    original = index._switch

    async def late_decision(name: str) -> None:
        await duplicates.examine(resources.sessions, 10)
        await index.write_changes()
        await original(name)

    index._switch = late_decision  # type: ignore[method-assign]
    await index.rebuild()
    await run()
    assert await titles(opensearch) == ["original"]


async def test_only_one_transaction_examines_at_a_time(pages: Pages, resources: Resources) -> None:
    await pages.put("a", prose(1))
    async with resources.sessions.begin() as session:
        await duplicates.lock(session)
        waiting = asyncio.create_task(duplicates.examine(resources.sessions, 10))
        await asyncio.sleep(0.3)
        assert not waiting.done()
    assert await waiting == 1


async def test_write_without_an_index_creates_none(
    pages: Pages, index: SearchIndex, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    await pages.put("a", prose(1))
    await duplicates.examine(resources.sessions, 10)
    with pytest.raises((IndexUnavailableError, OpenSearchException)):
        await index.write_changes()
    assert not await opensearch.indices.exists(index=ALIAS)


async def test_late_write_cannot_replace_newer_content(
    pages: Pages, run: Run, index: SearchIndex, opensearch: AsyncOpenSearch
) -> None:
    url_id = await pages.put("a", prose(1), "Old")
    await pages.put("a", prose(2), "New")
    await run()
    stale = {
        "url_id": url_id, "version": 1, "wanted": True, "url": "https://site.test/a",
        "hostname": "site.test", "title": "Old", "description": "", "content": "old",
        "language": None, "published_at": None, "last_crawled_at": None,
        "news_at": None, "country": None, "section": None, "sport": None, "images": [],
    }  # fmt: skip
    await index._bulk(ALIAS, [stale])
    assert await titles(opensearch) == ["New"]


async def test_killed_indexer_loses_nothing(
    pages: Pages, run: Run, index: SearchIndex, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    for number in range(30):
        await pages.put(f"p{number}", prose(number))
    await index.ensure()
    await duplicates.examine(resources.sessions, 100)

    # Die after OpenSearch has stored the batch, before PostgreSQL knows.
    send = index._bulk

    async def die(*arguments: Any) -> None:
        await send(*arguments)
        raise asyncio.CancelledError

    index._bulk = die  # type: ignore[method-assign]
    with pytest.raises(asyncio.CancelledError):
        await index.write_changes()
    index._bulk = send  # type: ignore[method-assign]
    assert await pages.query("SELECT count(*) FROM documents WHERE indexed_version = 0") == [(30,)]
    await run()
    assert len(await contents(opensearch)) == 30


async def test_lost_index_is_rebuilt(
    pages: Pages, run: Run, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    await pages.put("a", prose(1))
    await run()
    await opensearch.indices.delete(index=f"{ALIAS}-*")
    await run()
    assert await titles(opensearch) == ["a"]
    names = list(await opensearch.indices.get(index=f"{ALIAS}*"))
    assert len(names) == 1, "no index may be created under the name of the alias"


async def test_changed_schema_starts_a_rebuild(
    pages: Pages,
    run: Run,
    index: SearchIndex,
    opensearch: AsyncOpenSearch,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await pages.put("a", prose(1))
    await run()
    monkeypatch.setattr(schema, "FINGERPRINT", "0badc0de")
    await run()
    assert "0badc0de" in (await index.current() or "")
    assert await titles(opensearch) == ["a"]
    assert len(await opensearch.indices.get(index=f"{ALIAS}-*")) == 1


async def test_failed_rebuild_keeps_the_old_index(
    pages: Pages, run: Run, index: SearchIndex, opensearch: AsyncOpenSearch
) -> None:
    await pages.put("a", prose(1))
    await run()
    before = await index.current()

    async def fail(name: str) -> int:
        raise RuntimeError("disk full")

    index._copy_all = fail  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        await index.rebuild()
    assert await index.current() == before
    assert len(await opensearch.indices.get(index=f"{ALIAS}-*")) == 1


async def test_indexer_waits_for_opensearch(
    pages: Pages, settings: Settings, opensearch: AsyncOpenSearch, resources: Resources
) -> None:
    await pages.put("a", prose(1))
    down = open_client(
        settings.model_copy(
            update={"opensearch_url": type(settings.opensearch_url)("http://127.0.0.1:1")}
        )
    )
    index = SearchIndex(down, resources.engine, resources.sessions, ALIAS)
    indexer = Indexer(index, resources.sessions)
    running = asyncio.create_task(indexer.run())
    await asyncio.sleep(1)
    assert not running.done()
    index._client = opensearch
    async with asyncio.timeout(20):
        while await pages.query("SELECT 1 FROM documents WHERE indexed_version < version"):
            await asyncio.sleep(0.1)
    indexer.stop()
    await running
    await down.close()
    assert await titles(opensearch) == ["a"]
