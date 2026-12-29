"""The indexing loop: find copies, then write what changed."""

import asyncio

import structlog
from opensearchpy import OpenSearchException
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from novasearch.indexing import duplicates
from novasearch.indexing.index import IndexUnavailableError, SearchIndex
from novasearch.metrics import INDEX_BACKLOG

POLL_SECONDS = 2.0
MAX_WAIT_SECONDS = 60.0
EXAMINE_BATCH = 100

log = structlog.get_logger(__name__)


class Indexer:
    def __init__(self, index: SearchIndex, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._index = index
        self._sessions = sessions
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        """Finish the current batch, then return from ``run``."""
        self._stopping.set()

    async def run(self, *, until_idle: bool = False) -> None:
        """Index for ever, or until there is nothing left.

        If OpenSearch or PostgreSQL is down the loop waits and tries again. Nothing is lost, because
        a row counts as indexed only after OpenSearch has confirmed it.
        """
        failures = 0
        while not self._stopping.is_set():
            try:
                await self._index.ensure()
                worked = await self.step()
            except (OpenSearchException, IndexUnavailableError, DBAPIError, OSError) as error:
                failures += 1
                wait = min(2.0**failures, MAX_WAIT_SECONDS)
                log.warning("index_unavailable", error=type(error).__name__, retry_seconds=wait)
                await self._sleep(wait)
                continue
            failures = 0
            if not worked:
                INDEX_BACKLOG.set(0)
                if until_idle:
                    return
                await self._sleep(POLL_SECONDS)

    async def step(self) -> bool:
        """Do one round of work. Returns False if there was none."""
        examined = await duplicates.examine(self._sessions, EXAMINE_BATCH)
        written = await self._index.write_changes()
        if examined or written:
            async with self._sessions() as session:
                backlog = await session.scalar(
                    text("SELECT count(*) FROM documents WHERE indexed_version < version")
                )
            INDEX_BACKLOG.set(backlog or 0)
            log.info("indexed", examined=examined, written=written, backlog=backlog)
        return bool(examined or written)

    async def _sleep(self, seconds: float) -> None:
        try:
            async with asyncio.timeout(seconds):
                await self._stopping.wait()
        except TimeoutError:
            pass
