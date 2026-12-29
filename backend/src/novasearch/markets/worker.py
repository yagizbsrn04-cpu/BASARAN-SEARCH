"""Collect prices at regular times."""

import asyncio
import signal
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from functools import partial

import aiohttp
import structlog
from prometheus_client import start_http_server
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker

from novasearch import __version__
from novasearch.config import Settings
from novasearch.db.engine import create_engine
from novasearch.markets.sources import (
    COINS_URL,
    ISTANBUL,
    MARKET_URL,
    OFFICIAL_URL,
    Quote,
    SourceError,
    archive_days,
    coin_history_url,
    official_archive_url,
    parse_coin_history,
    parse_coins,
    parse_market,
    parse_official,
)
from novasearch.markets.store import MarketStore, Source
from novasearch.metrics import MARKET_UPDATES

MARKET_SECONDS = 5 * 60
OFFICIAL_SECONDS = 60 * 60
ARCHIVE_DAYS = 90
ARCHIVE_PAUSE_SECONDS = 1.0
COIN_PAUSE_SECONDS = 20.0  # the free interface allows few requests per minute
MAX_BYTES = 5 * 1024 * 1024

type Job = Callable[[], Awaitable[None]]

log = structlog.get_logger(__name__)


class Collector:
    def __init__(self, store: MarketStore, session: aiohttp.ClientSession) -> None:
        self._store = store
        self._session = session

    async def official(self) -> None:
        """Before the market, because market prices are checked against these."""
        await self._update("official", OFFICIAL_URL, parse_official)

    async def market(self) -> None:
        await self._update("market", MARKET_URL, parse_market)

    async def coins(self) -> None:
        await self._update("market", COINS_URL, parse_coins, label="coins")

    async def coin_history(self) -> None:
        """Fetch daily prices of the last months for coins that have none."""
        for symbol in await self._store.coins_without_history(ARCHIVE_DAYS):
            await asyncio.sleep(COIN_PAUSE_SECONDS)
            await self._update(
                "market",
                coin_history_url(symbol, ARCHIVE_DAYS),
                partial(parse_coin_history, symbol),
                label="coin_history",
            )

    async def archive(self) -> None:
        """Fetch the bulletins of the last months that we do not have. Holidays have none."""
        have = await self._store.official_days()
        for day in archive_days(datetime.now(ISTANBUL).date(), ARCHIVE_DAYS):
            if day not in have:
                await self._update(
                    "official", official_archive_url(day), parse_official, quiet=True
                )
                await asyncio.sleep(ARCHIVE_PAUSE_SECONDS)

    async def tidy(self) -> None:
        await self._store.thin_out()

    async def _update(
        self,
        source: Source,
        url: str,
        parse: Callable[[bytes], list[Quote]],
        *,
        label: str | None = None,
        quiet: bool = False,
    ) -> None:
        label = label or source
        try:
            async with self._session.get(url) as response:
                response.raise_for_status()
                body = await _read(response)
            saved = await self._store.save(parse(body), source)
        except (aiohttp.ClientError, TimeoutError, SourceError, DBAPIError, OSError) as error:
            MARKET_UPDATES.labels(label, "missing" if quiet else "failed").inc()
            if not quiet:
                log.warning("prices_unavailable", source=label, error=type(error).__name__)
            return
        MARKET_UPDATES.labels(label, "ok").inc()
        log.info("prices_updated", source=label, saved=saved)


async def _read(response: aiohttp.ClientResponse) -> bytes:
    body = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        body += chunk
        if len(body) > MAX_BYTES:
            raise SourceError("too large")
    return bytes(body)


async def collect(settings: Settings, *, once: bool = False) -> None:
    engine = create_engine(settings)
    headers = {"User-Agent": f"BasaranSearch/{__version__}"}
    timeout = aiohttp.ClientTimeout(total=20)
    try:
        async with aiohttp.ClientSession(headers=headers, timeout=timeout) as session:
            collector = Collector(MarketStore(async_sessionmaker(engine)), session)
            await collector.official()
            await collector.market()
            await collector.coins()
            if once:
                return
            stopping = asyncio.Event()
            loop = asyncio.get_running_loop()
            for number in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(number, stopping.set)
            if settings.metrics_port:
                start_http_server(settings.metrics_port)
            log.info("markets_started")
            jobs = [
                asyncio.create_task(_every(MARKET_SECONDS, collector.market, wait_first=True)),
                asyncio.create_task(_every(MARKET_SECONDS, collector.coins, wait_first=True)),
                asyncio.create_task(_every(24 * 3600, collector.coin_history)),
                asyncio.create_task(_every(OFFICIAL_SECONDS, collector.official, wait_first=True)),
                asyncio.create_task(_every(24 * 3600, collector.archive)),
                asyncio.create_task(_every(24 * 3600, collector.tidy)),
            ]
            await stopping.wait()
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
    finally:
        await engine.dispose()


async def _every(seconds: float, job: Job, *, wait_first: bool = False) -> None:
    if wait_first:
        await asyncio.sleep(seconds)
    while True:
        start = time.monotonic()
        try:
            await job()
        except (DBAPIError, OSError):
            log.exception("markets_job_failed")
        await asyncio.sleep(max(0.0, seconds - (time.monotonic() - start)))
