"""Duplicate detection: of several copies of a page, only one is indexed.

``documents.duplicate_of`` points from a copy to its representative. These rules always hold for
documents that were examined at their current version:

* A representative is never a copy itself, so there are no chains.
* Two documents cannot point at each other. Only one transaction examines at a time (an advisory
  lock), and it compares with documents that were already examined.

When a representative changes or disappears, its copies are examined again.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from novasearch.crawler.fingerprint import WORD, similarity

MIN_SIMILARITY = 0.9  # share of common shingles, checked on the texts themselves
MIN_CANONICAL_SIMILARITY = 0.5  # sites often declare a wrong canonical, such as the home page
MIN_NEAR_WORDS = 100  # in a shorter text, one other word is a real difference
_LOCK = 0x4E4F5641_00000001  # any number that nothing else in this database uses

_NEXT = text("""
SELECT d.url_id, d.canonical_url_id, d.title, d.content, d.content_hash, d.minhash,
       d.removed_at IS NOT NULL AS removed
FROM documents d
WHERE d.deduped_version < d.version
ORDER BY d.updated_at, d.url_id
LIMIT :limit
FOR NO KEY UPDATE
""")

# Pages that name this document as their canonical defer to it, so it must not become their copy.
_ELIGIBLE = """
    d.url_id <> :url_id AND d.removed_at IS NULL AND d.duplicate_of IS NULL
    AND d.deduped_version = d.version AND d.canonical_url_id IS DISTINCT FROM :url_id
"""

_CANONICAL = text("""
SELECT d.content FROM documents d
WHERE d.url_id = :canonical AND d.removed_at IS NULL AND d.duplicate_of IS NULL
  AND d.deduped_version = d.version AND d.canonical_url_id IS NULL
""")

_EXACT = text(f"""
SELECT d.url_id FROM documents d
WHERE d.content_hash = :content_hash AND d.content = :content AND {_ELIGIBLE}
  AND (d.title = :title OR :long)
ORDER BY d.url_id LIMIT 1
""")  # noqa: S608  # built from constants

_NEAR = text(f"""
SELECT d.url_id, d.content FROM documents d
WHERE d.minhash && CAST(:minhash AS bigint[]) AND {_ELIGIBLE}
ORDER BY d.url_id LIMIT 10
""")  # noqa: S608  # built from constants


# A new decision counts as a change, because a rebuild may already have copied the document.
_DECIDE = text("""
UPDATE documents SET duplicate_of = CAST(:representative AS bigint), deduped_version = version,
    updated_at = CASE WHEN duplicate_of IS DISTINCT FROM CAST(:representative AS bigint)
                 THEN now() ELSE updated_at END
WHERE url_id = :url_id
""")


@dataclass(frozen=True, slots=True)
class _Row:
    url_id: int
    canonical_url_id: int | None
    title: str
    content: str
    content_hash: bytes
    minhash: list[int]
    removed: bool


async def lock(session: AsyncSession) -> None:
    """Keep others from examining documents until this transaction ends."""
    await session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _LOCK})


async def examine(sessions: async_sessionmaker[AsyncSession], limit: int) -> int:
    """Decide for up to ``limit`` changed documents whether they are copies. Returns how many."""
    async with sessions.begin() as session:
        await lock(session)
        rows = (await session.execute(_NEXT, {"limit": limit})).mappings().all()
        if not rows:
            return 0
        # Copies of these documents were judged against their old content.
        await _examine_again(
            session, "duplicate_of = ANY(CAST(:ids AS bigint[]))", [row["url_id"] for row in rows]
        )
        originals = []
        for values in rows:
            row = _Row(**values)
            # One at a time: each document must see what was decided for the one before.
            representative = None if row.removed else await _representative(session, row)
            await session.execute(_DECIDE, {"url_id": row.url_id, "representative": representative})
            if not row.removed and representative is None and row.canonical_url_id is None:
                originals.append(row.url_id)
        # Pages that name one of these as their canonical could not defer to it until now. Pages
        # that name a canonical themselves are left out, or two could wake each other for ever.
        await _examine_again(
            session,
            "canonical_url_id = ANY(CAST(:ids AS bigint[])) AND duplicate_of IS NULL",
            originals,
        )
        return len(rows)


async def _examine_again(session: AsyncSession, condition: str, ids: list[int]) -> None:
    await session.execute(
        text(f"""
            UPDATE documents SET duplicate_of = NULL, version = version + 1, updated_at = now()
            WHERE {condition} AND removed_at IS NULL AND deduped_version = version
        """),  # noqa: S608  # the conditions are constants in this module
        {"ids": ids},
    )


async def _representative(session: AsyncSession, row: _Row) -> int | None:
    parameters: dict[str, Any] = {"url_id": row.url_id}
    if row.canonical_url_id is not None:
        canonical = await session.scalar(_CANONICAL, {"canonical": row.canonical_url_id})
        if canonical is not None and similarity(row.content, canonical) >= MIN_CANONICAL_SIMILARITY:
            return row.canonical_url_id
    if not row.content:
        return None  # nothing to compare, for example a page that needs JavaScript

    words = len(WORD.findall(row.content))
    exact: int | None = await session.scalar(
        _EXACT,
        {
            **parameters,
            "content_hash": row.content_hash,
            "content": row.content,
            "title": row.title,
            # Short texts such as "Loading" may be equal by chance, so titles must agree as well.
            "long": words >= MIN_NEAR_WORDS,
        },
    )
    if exact is not None or words < MIN_NEAR_WORDS:
        return exact

    candidates = await session.execute(_NEAR, {**parameters, "minhash": row.minhash})
    for candidate in candidates:
        if similarity(row.content, candidate.content) >= MIN_SIMILARITY:
            return int(candidate.url_id)
    return None
