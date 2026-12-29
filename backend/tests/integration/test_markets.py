from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import aiohttp
import httpx
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from sqlalchemy import text

from novasearch.markets import worker
from novasearch.markets.sources import Quote
from novasearch.markets.store import MarketStore, Range
from novasearch.resources import Resources

pytestmark = pytest.mark.integration

NOW = datetime.now(UTC)


def quote(symbol: str, price: float, ago: timedelta, change: str | None = None) -> Quote:
    value = Decimal(str(price))
    return Quote(symbol, NOW - ago, value, value, Decimal(change) if change else None)


@pytest.fixture
async def store(resources: Resources) -> AsyncIterator[MarketStore]:
    async with resources.engine.begin() as connection:
        await connection.execute(text("TRUNCATE quotes"))
    yield MarketStore(resources.sessions)
    async with resources.engine.begin() as connection:
        await connection.execute(text("TRUNCATE quotes"))


async def test_fresh_market_price_wins_over_official(store: MarketStore) -> None:
    await store.save(
        [quote("USD", 50, timedelta(days=2)), quote("USD", 51, timedelta(days=1))], "official"
    )
    [price] = await store.latest()
    assert (price.source, price.selling, price.change_percent) == ("official", 51, 2.0)
    await store.save([quote("USD", 51.5, timedelta(minutes=5), "0.06")], "market")
    [price] = await store.latest()
    assert (price.source, price.selling, price.change_percent) == ("market", 51.5, 0.06)


async def test_old_market_price_gives_way_to_official(store: MarketStore) -> None:
    await store.save([quote("USD", 51.5, timedelta(hours=20))], "market")
    [price] = await store.latest()
    assert price.source == "market", "better than nothing"
    await store.save([quote("USD", 51, timedelta(hours=10))], "official")
    [price] = await store.latest()
    assert price.source == "official"


async def test_wrong_market_price_is_refused(store: MarketStore) -> None:
    """The real feed gave the yen a hundred times too low."""
    await store.save([quote("JPY", 0.318156, timedelta(hours=20))], "official")
    saved = await store.save(
        [quote("JPY", 0.003196, timedelta(0)), quote("GOLD_GRAM", 6010, timedelta(0))], "market"
    )
    assert saved == 1
    assert {price.symbol: price.source for price in await store.latest()} == {
        "GOLD_GRAM": "market",
        "JPY": "official",
    }


async def test_same_price_twice_is_stored_once(store: MarketStore) -> None:
    prices = [quote("USD", 51, timedelta(hours=1))]
    assert await store.save(prices, "market") == 1
    assert await store.save(prices, "market") == 0


async def test_history_joins_official_and_market(store: MarketStore) -> None:
    await store.save([quote("USD", 40 + n, timedelta(days=20 - n)) for n in range(15)], "official")
    await store.save([quote("USD", 60 + n, timedelta(days=3 - n)) for n in range(3)], "market")
    points = [point.selling for point in await store.history("USD", Range.MONTH)]
    assert points == [*range(40, 55), 60, 61, 62]
    assert [point.selling for point in await store.history("USD", Range.DAY)] == []


async def test_thinning_keeps_one_sample_per_hour(store: MarketStore) -> None:
    hour = (NOW - timedelta(days=10)).replace(minute=0, second=0, microsecond=0)
    old = [
        Quote("USD", hour + timedelta(minutes=5 * n), Decimal(n + 1), Decimal(n + 1))
        for n in range(12)
    ]
    await store.save([*old, quote("USD", 99, timedelta(hours=1))], "market")
    await store.thin_out()
    points = [point.selling for point in await store.history("USD", Range.QUARTER)]
    assert points == [12, 99]


async def test_api(client: httpx.AsyncClient, store: MarketStore) -> None:
    await store.save([quote("GOLD_GRAM", 6010.05, timedelta(minutes=1), "0.71")], "market")
    [price] = (await client.get("/api/v1/markets")).json()
    assert (price["symbol"], price["kind"], price["selling"]) == ("GOLD_GRAM", "metal", 6010.05)
    points = (await client.get("/api/v1/markets/GOLD_GRAM?range=day")).json()
    assert [point["selling"] for point in points] == [6010.05]
    assert (await client.get("/api/v1/markets/XYZ")).status_code == 404
    assert (await client.get("/api/v1/markets/USD?range=year")).status_code == 422


async def test_collector_survives_bad_answers(
    store: MarketStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def handle(request: web.Request) -> web.Response:
        return {
            "/broken": web.Response(text="<html>"),
            "/down": web.Response(status=500),
        }[request.path]

    app = web.Application()
    app.router.add_get("/{path}", handle)
    async with TestServer(app) as server, aiohttp.ClientSession() as session:
        for path in ("/broken", "/down"):
            monkeypatch.setattr(worker, "MARKET_URL", str(server.make_url(path)))
            await worker.Collector(store, session).market()
    assert await store.latest() == []


async def test_coins_get_their_history_once(
    store: MarketStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []
    days = [NOW - timedelta(days=n) for n in range(90)]
    prices = [[int(day.timestamp() * 1000), 4_000_000 + n] for n, day in enumerate(days)]

    async def handle(request: web.Request) -> web.Response:
        asked.append(request.path)
        return web.json_response({"prices": prices})

    app = web.Application()
    app.router.add_get("/{path}", handle)
    monkeypatch.setattr(worker, "COIN_PAUSE_SECONDS", 0)
    async with TestServer(app) as server, aiohttp.ClientSession() as session:
        monkeypatch.setattr(
            worker, "coin_history_url", lambda symbol, days: str(server.make_url(f"/{symbol}"))
        )
        collector = worker.Collector(store, session)
        await collector.coin_history()
        first = len(asked)
        await collector.coin_history()
    assert (first, len(asked)) == (12, 12)
    price = next(price for price in await store.latest() if price.symbol == "BTC")
    assert (price.kind, price.selling) == ("crypto", 4_000_000)
    assert len(await store.history("BTC", Range.QUARTER)) >= 88
