"""Start the crawler as a process."""

import asyncio
import signal

import structlog
from prometheus_client import start_http_server
from sqlalchemy.ext.asyncio import async_sessionmaker

from novasearch.config import Settings
from novasearch.crawler.fetch import Fetcher
from novasearch.crawler.frontier import Frontier
from novasearch.crawler.sandbox import Sandbox
from novasearch.crawler.worker import Crawler
from novasearch.db.engine import create_engine

log = structlog.get_logger(__name__)


async def crawl(settings: Settings, *, until_idle: bool) -> None:
    if settings.crawler_contact is None:
        raise SystemExit(
            "Set NOVA_CRAWLER_CONTACT to a URL or mailto: address. "
            "Site owners need a way to reach you."
        )
    engine = create_engine(settings)
    try:
        async with (
            Sandbox(settings.crawler_parser_processes) as sandbox,
            Fetcher(
                contact=settings.crawler_contact,
                concurrency=settings.crawler_concurrency,
                timeout_seconds=settings.crawler_timeout_seconds,
            ) as fetcher,
        ):
            frontier = Frontier(async_sessionmaker(engine, expire_on_commit=False), settings)
            crawler = Crawler(frontier, fetcher, sandbox, settings)
            loop = asyncio.get_running_loop()
            for number in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(number, crawler.stop)
            if settings.metrics_port:
                start_http_server(settings.metrics_port)
            log.info("crawler_started", scope=settings.crawler_scope.value)
            await crawler.run(until_idle=until_idle)
            log.info("crawler_stopped")
    finally:
        await engine.dispose()


async def add_seeds(settings: Settings, urls: list[str]) -> tuple[list[str], list[str]]:
    engine = create_engine(settings)
    try:
        return await Frontier(async_sessionmaker(engine), settings).add_seeds(urls)
    finally:
        await engine.dispose()
