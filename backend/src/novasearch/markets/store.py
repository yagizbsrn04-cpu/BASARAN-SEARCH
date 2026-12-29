"""Saving and reading prices."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from novasearch.markets.sources import COINS, CURRENCIES, METALS, Quote

# A market price this far from the official rate is an error in the feed, not a movement.
MAX_DEVIATION = Decimal("0.15")
FRESH = timedelta(hours=6)

type Source = Literal["market", "official"]


class Range(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"


_SPANS = {
    Range.DAY: timedelta(days=1),
    Range.WEEK: timedelta(days=7),
    Range.MONTH: timedelta(days=30),
    Range.QUARTER: timedelta(days=90),
}
# One point per step keeps every chart below about 300 points.
_STEPS = {
    Range.DAY: timedelta(minutes=5),
    Range.WEEK: timedelta(hours=1),
    Range.MONTH: timedelta(days=1),
    Range.QUARTER: timedelta(days=1),
}


@dataclass(frozen=True, slots=True)
class Price:
    symbol: str
    kind: Literal["currency", "metal", "crypto"]
    source: Source
    at: datetime
    buying: float
    selling: float
    change_percent: float | None


@dataclass(frozen=True, slots=True)
class Point:
    at: datetime
    selling: float


def _kind(symbol: str) -> Literal["currency", "metal", "crypto"]:
    if symbol in COINS:
        return "crypto"
    return "metal" if symbol in METALS else "currency"


class MarketStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def save(self, quotes: Sequence[Quote], source: Source) -> int:
        """Store prices that are new. Returns how many."""
        if source == "market":
            quotes = await self._plausible(quotes)
        if not quotes:
            return 0
        async with self._sessions.begin() as session:
            saved = await session.execute(
                text("""
                    INSERT INTO quotes (symbol, source, at, buying, selling, change_percent)
                    SELECT symbol, :source, at, buying, selling, change
                    FROM unnest(CAST(:symbols AS text[]), CAST(:times AS timestamptz[]),
                                CAST(:buying AS numeric[]), CAST(:selling AS numeric[]),
                                CAST(:changes AS numeric[]))
                         new(symbol, at, buying, selling, change)
                    ON CONFLICT DO NOTHING RETURNING 1
                """),
                {
                    "source": source,
                    "symbols": [quote.symbol for quote in quotes],
                    "times": [quote.at for quote in quotes],
                    "buying": [quote.buying for quote in quotes],
                    "selling": [quote.selling for quote in quotes],
                    "changes": [quote.change_percent for quote in quotes],
                },
            )
            return len(saved.all())

    async def _plausible(self, quotes: Sequence[Quote]) -> list[Quote]:
        async with self._sessions() as session:
            rows = await session.execute(
                text("""
                    SELECT DISTINCT ON (symbol) symbol, selling FROM quotes
                    WHERE source = 'official' AND at > now() - interval '15 days'
                    ORDER BY symbol, at DESC
                """)
            )
            official: dict[str, Decimal] = {row.symbol: row.selling for row in rows}
        return [
            quote
            for quote in quotes
            if quote.symbol not in official
            or abs(quote.selling / official[quote.symbol] - 1) <= MAX_DEVIATION
        ]

    async def official_days(self) -> set[date]:
        async with self._sessions() as session:
            rows = await session.scalars(
                text("""SELECT DISTINCT (at AT TIME ZONE 'Europe/Istanbul')::date FROM quotes
                        WHERE source = 'official'""")
            )
            return set(rows)

    async def coins_without_history(self, days: int) -> list[str]:
        """Coins with a price on fewer than two thirds of the last days."""
        async with self._sessions() as session:
            rows = await session.scalars(
                text("""
                    SELECT symbol FROM quotes
                    WHERE symbol = ANY(CAST(:symbols AS text[]))
                      AND at > now() - make_interval(days => :days)
                    GROUP BY symbol HAVING count(DISTINCT at::date) >= :enough
                """),
                {"symbols": list(COINS), "days": days, "enough": days * 2 // 3},
            )
            complete = set(rows)
        return [symbol for symbol in COINS if symbol not in complete]

    async def thin_out(self) -> None:
        """Keep every sample for 8 days, one per hour for a year, and one per day after that."""
        async with self._sessions.begin() as session:
            await session.execute(
                text("""
                    DELETE FROM quotes q USING (
                        SELECT symbol, at, row_number() OVER (
                            PARTITION BY symbol, date_trunc(
                                CASE WHEN at > now() - interval '1 year' THEN 'hour'
                                     ELSE 'day' END, at)
                            ORDER BY at DESC) AS position
                        FROM quotes
                        WHERE source = 'market' AND at < now() - interval '8 days'
                    ) old
                    WHERE q.symbol = old.symbol AND q.at = old.at AND q.source = 'market'
                      AND old.position > 1
                """)
            )

    async def latest(self) -> list[Price]:
        """The newest price of every instrument: from the market if it is recent, or official."""
        async with self._sessions() as session:
            rows = await session.execute(
                text("""
                    SELECT DISTINCT ON (symbol, source) symbol, source, at, buying, selling,
                        coalesce(change_percent, 100 * (selling / nullif(lead(selling) OVER (
                            PARTITION BY symbol, source ORDER BY at DESC), 0) - 1)) AS change,
                        at > now() - make_interval(secs => :fresh) AS fresh
                    FROM quotes WHERE at > now() - interval '15 days'
                    ORDER BY symbol, source, at DESC
                """),
                {"fresh": FRESH.total_seconds()},
            )
            found: dict[str, Price] = {}
            fresh: set[str] = set()
            for row in rows:  # "market" comes before "official"
                if row.symbol in fresh:
                    continue
                if row.source == "market" and row.fresh:
                    fresh.add(row.symbol)
                found[row.symbol] = Price(
                    symbol=row.symbol,
                    kind=_kind(row.symbol),
                    source=row.source,
                    at=row.at,
                    buying=float(row.buying),
                    selling=float(row.selling),
                    change_percent=round(float(row.change), 2) + 0.0
                    if row.change is not None
                    else None,
                )
        order = [*CURRENCIES[:3], *METALS, *CURRENCIES[3:], *COINS]
        return [found[symbol] for symbol in order if symbol in found]

    async def history(self, symbol: str, span: Range) -> list[Point]:
        """Selling prices over time. Official rates fill the time before our own samples."""
        async with self._sessions() as session:
            rows = await session.execute(
                text("""
                    WITH chosen AS (
                        SELECT at, selling, source FROM quotes q
                        WHERE symbol = :symbol AND at > now() - make_interval(secs => :span)
                          AND (source = 'market' OR NOT EXISTS (
                            SELECT FROM quotes m WHERE m.symbol = q.symbol AND m.source = 'market'
                            AND m.at > now() - make_interval(secs => :span) AND m.at < q.at))
                    )
                    SELECT DISTINCT ON (date_bin(make_interval(secs => :step), at, 'epoch'))
                        at, selling
                    FROM chosen
                    ORDER BY date_bin(make_interval(secs => :step), at, 'epoch'), at DESC
                """),
                {
                    "symbol": symbol,
                    "span": _SPANS[span].total_seconds(),
                    "step": _STEPS[span].total_seconds(),
                },
            )
            return [Point(row.at, float(row.selling)) for row in rows]
