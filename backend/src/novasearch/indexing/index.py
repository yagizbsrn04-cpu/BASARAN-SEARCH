"""Writing to OpenSearch, and rebuilding an index without downtime."""

import json
import re
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any

import structlog
from opensearchpy import AsyncOpenSearch, NotFoundError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from novasearch.config import Settings
from novasearch.indexing import duplicates, schema
from novasearch.indexing.schema import IndexedPage
from novasearch.metrics import INDEX_OPERATIONS

BATCH = 200
_MAX_BULK_BYTES = 10 * 1024 * 1024
_REBUILD_LOCK = 0x4E4F5641_00000002

log = structlog.get_logger(__name__)

# A document belongs in the index if it exists and is not a copy.
_COLUMNS = """
    d.url_id, d.version, d.removed_at IS NULL AND d.duplicate_of IS NULL AS wanted,
    u.url, h.hostname, d.title, d.description, d.content, d.language, d.published_at,
    u.last_crawled_at, u.news_at, u.country, u.section, u.sport, d.images
    FROM documents d JOIN urls u ON u.id = d.url_id JOIN hosts h ON h.id = u.host_id
"""
_CHANGED = text(f"""
SELECT {_COLUMNS} WHERE d.indexed_version < d.version AND d.deduped_version = d.version
ORDER BY d.updated_at, d.url_id LIMIT :limit FOR NO KEY UPDATE OF d SKIP LOCKED
""")  # built from constants
_ALL = text(f"""
SELECT {_COLUMNS} WHERE d.url_id > :after ORDER BY d.url_id LIMIT :limit
""")


class IndexUnavailableError(Exception):
    """OpenSearch accepted only a part of a batch. Trying again later will help."""


def open_client(settings: Settings) -> AsyncOpenSearch:
    return AsyncOpenSearch(
        settings.opensearch_url.get_secret_value(),
        timeout=settings.opensearch_timeout_seconds,
        max_retries=0,
    )


class SearchIndex:
    """One searchable index behind an alias. Readers and writers use only the alias."""

    def __init__(
        self,
        client: AsyncOpenSearch,
        engine: AsyncEngine,
        sessions: async_sessionmaker[AsyncSession],
        alias: str,
    ) -> None:
        self._client = client
        self._engine = engine
        self._sessions = sessions
        self._alias = alias

    async def current(self) -> str | None:
        """The name of the index behind the alias."""
        try:
            return str(next(iter(await self._client.indices.get_alias(name=self._alias))))
        except NotFoundError:
            return None

    async def ensure(self) -> None:
        """Rebuild if there is no index, or if its schema is not the one in this code."""
        if self._matches(await self.current()):
            return
        async with self._rebuild_lock():
            if not self._matches(await self.current()):  # another process may have been faster
                await self._rebuild()

    async def rebuild(self) -> str:
        async with self._rebuild_lock():
            return await self._rebuild()

    async def write_changes(self) -> int:
        """Bring up to one batch of changed documents into the index. Returns how many.

        The rows stay locked until OpenSearch has answered. Another indexer therefore takes other
        rows, and ``rebuild`` can tell which index a finished write went to.
        """
        async with self._sessions.begin() as session:
            rows = (await session.execute(_CHANGED, {"limit": BATCH})).mappings().all()
            if rows:
                await self._bulk(self._alias, rows)
                await session.execute(
                    text("""
                        UPDATE documents SET indexed_version = version
                        WHERE url_id = ANY(CAST(:ids AS bigint[]))
                    """),
                    {"ids": [row["url_id"] for row in rows]},
                )
            return len(rows)

    def _matches(self, name: str | None) -> bool:
        return name is not None and name.startswith(f"{self._alias}-{schema.FINGERPRINT}-")

    @asynccontextmanager
    async def _rebuild_lock(self) -> AsyncIterator[None]:
        async with self._engine.connect() as connection:
            autocommit = await connection.execution_options(isolation_level="AUTOCOMMIT")
            # A rebuild takes longer than the statement timeout, and others wait for it here.
            await autocommit.execute(text("SET statement_timeout = 0"))
            await autocommit.execute(text("SELECT pg_advisory_lock(:key)"), {"key": _REBUILD_LOCK})
            try:
                yield
            finally:
                # Closing the connection frees the lock and forgets the changed timeout.
                await autocommit.invalidate()

    async def _rebuild(self) -> str:
        """Fill a new index from PostgreSQL, then point the alias at it in one step.

        Searches use the old index until the switch. Changes made in the meantime may have gone to
        the old index only, so they are queued again after the switch.
        """
        name = f"{self._alias}-{schema.FINGERPRINT}-{time.time_ns() // 1_000_000}"
        settings = {**schema.SETTINGS, "index": {**schema.SETTINGS["index"]}}
        settings["index"]["refresh_interval"] = "-1"  # faster while nobody searches it
        await self._client.indices.create(
            index=name, body={"settings": settings, "mappings": schema.MAPPINGS}
        )
        log.info("rebuild_started", index=name)
        try:
            async with self._sessions() as session:
                # The margin covers transactions that began earlier and commit during the copy.
                started = await session.scalar(text("SELECT now() - interval '10 minutes'"))
            count = await self._copy_all(name)
            await self._client.indices.put_settings(
                index=name,
                body={"index": {"refresh_interval": schema.SETTINGS["index"]["refresh_interval"]}},
            )
            await self._client.indices.refresh(index=name)
        except BaseException:
            await self._client.indices.delete(index=name, ignore_unavailable=True)
            raise
        await self._switch(name)
        async with self._sessions.begin() as session:
            # Waits for writers that still hold rows, and then undoes what they recorded.
            await session.execute(text("SET LOCAL statement_timeout = '10min'"))
            await duplicates.lock(session)  # both change many rows and could deadlock
            await session.execute(
                text("UPDATE documents SET indexed_version = 0 WHERE updated_at >= :started"),
                {"started": started},
            )
        log.info("rebuild_finished", index=name, documents=count)
        return name

    async def _copy_all(self, name: str) -> int:
        after, count = 0, 0
        while True:
            async with self._sessions() as session:
                result = await session.execute(_ALL, {"after": after, "limit": BATCH})
                rows = result.mappings().all()
            if not rows:
                return count
            wanted = [row for row in rows if row["wanted"]]
            if wanted:
                await self._bulk(name, wanted)
            after, count = rows[-1]["url_id"], count + len(wanted)

    async def _switch(self, name: str) -> None:
        existing = await self._client.indices.get(index=f"{self._alias}-*")
        ours = re.compile(rf"{re.escape(self._alias)}-[0-9a-f]{{8}}-\d+")
        old = [index for index in existing if index != name and ours.fullmatch(index)]
        actions = [{"add": {"index": name, "alias": self._alias}}]
        actions += [{"remove_index": {"index": index}} for index in old]
        await self._client.indices.update_aliases(body={"actions": actions})

    async def _bulk(self, index: str, rows: Sequence[Any]) -> None:
        lines: list[str] = []
        size = 0
        for row in rows:
            operation = _operation(row)
            length = sum(len(line.encode()) for line in operation)
            if lines and size + length > _MAX_BULK_BYTES:
                await self._send(index, lines)
                lines, size = [], 0
            lines += operation
            size += length
        await self._send(index, lines)

    async def _send(self, index: str, lines: list[str]) -> None:
        # Without require_alias a missing alias would silently create an index of that name.
        response = await self._client.bulk(
            body="\n".join(lines) + "\n",
            index=index,
            params={"require_alias": "true" if index == self._alias else "false"},
        )
        overloaded = 0
        for item in response["items"]:
            [(action, result)] = item.items()
            status = result["status"]
            if status < 300 or (action == "delete" and status == 404):
                outcome = "deleted" if action == "delete" else "indexed"
            elif status == 409:
                outcome = "superseded"  # the index already holds a newer version
            elif status == 429 or status >= 500 or "index_not_found" in str(result.get("error")):
                outcome = "deferred"
                overloaded += 1
            else:
                # Trying again cannot help. Blocking the queue would stop all other pages.
                outcome = "rejected"
                log.error("document_rejected", url_id=result["_id"], error=result.get("error"))
            INDEX_OPERATIONS.labels(outcome).inc()
        if overloaded:
            raise IndexUnavailableError(f"{overloaded} of {len(response['items'])} deferred")


def _operation(row: Any) -> list[str]:
    """Bulk lines for one row. Its version lets OpenSearch refuse writes that arrive late."""
    target = {"_id": str(row["url_id"]), "version": row["version"], "version_type": "external_gte"}
    if not row["wanted"]:
        return [json.dumps({"delete": target})]
    page = IndexedPage(**{name: row[name] for name in IndexedPage._fields})
    return [json.dumps({"index": target}), json.dumps(schema.to_document(page))]
