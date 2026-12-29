"""Start indexing jobs as a process."""

import asyncio
import signal
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from opensearchpy import AsyncOpenSearch
from prometheus_client import start_http_server
from sqlalchemy.ext.asyncio import async_sessionmaker

from novasearch.config import Settings
from novasearch.db.engine import create_engine
from novasearch.indexing.index import SearchIndex, open_client
from novasearch.indexing.worker import Indexer
from novasearch.search.baseline import Hit, bm25

log = structlog.get_logger(__name__)


@asynccontextmanager
async def _client(settings: Settings) -> AsyncIterator[AsyncOpenSearch]:
    client = open_client(settings)
    try:
        yield client
    finally:
        await client.close()


async def index(settings: Settings, *, until_idle: bool) -> None:
    engine = create_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with _client(settings) as client:
            target = SearchIndex(client, engine, sessions, settings.opensearch_index)
            indexer = Indexer(target, sessions)
            loop = asyncio.get_running_loop()
            for number in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(number, indexer.stop)
            if settings.metrics_port:
                start_http_server(settings.metrics_port)
            log.info("indexer_started")
            await indexer.run(until_idle=until_idle)
            log.info("indexer_stopped")
    finally:
        await engine.dispose()


async def rebuild(settings: Settings) -> str:
    engine = create_engine(settings)
    try:
        async with _client(settings) as client:
            sessions = async_sessionmaker(engine)
            return await SearchIndex(client, engine, sessions, settings.opensearch_index).rebuild()
    finally:
        await engine.dispose()


async def search(settings: Settings, query: str) -> list[Hit]:
    async with _client(settings) as client:
        return await bm25(client, settings.opensearch_index, query)
