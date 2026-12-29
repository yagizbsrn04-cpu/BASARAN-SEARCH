"""Where prices come from, and how to read them.

``market``: Truncgil Finans, a free feed of Turkish market prices, updated every few minutes.
``coins``: CoinGecko, whose free interface needs no key but asks to be named.
``official``: the daily bulletin of the Central Bank of Türkiye (TCMB), with an archive.
"""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

MARKET_URL = "https://finans.truncgil.com/v4/today.json"
OFFICIAL_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
ISTANBUL = ZoneInfo("Europe/Istanbul")

CURRENCIES = (
    "USD", "EUR", "GBP", "CHF", "JPY", "CAD", "AUD", "CNY", "RUB", "SAR", "AED", "KWD", "QAR",
    "AZN", "SEK", "NOK", "DKK", "BGN", "RON", "PLN", "INR", "KRW",
)  # fmt: skip
# Our symbol to the name in the market feed. Prices are per gram, or per coin.
METALS = {
    "GOLD_GRAM": "GRA",
    "GOLD_QUARTER": "CEYREKALTIN",
    "GOLD_HALF": "YARIMALTIN",
    "GOLD_FULL": "TAMALTIN",
    "GOLD_REPUBLIC": "CUMHURIYETALTINI",
    "GOLD_22K_GRAM": "YIA",
    "GOLD_18K_GRAM": "18AYARALTIN",
    "GOLD_14K_GRAM": "14AYARALTIN",
    "SILVER_GRAM": "GUMUS",
    "PLATINUM_GRAM": "GPL",
    "PALLADIUM_GRAM": "PAL",
}

# Our symbol to the name at CoinGecko.
COINS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "USDT": "tether",
    "BNB": "binancecoin",
    "XRP": "ripple",
    "SOL": "solana",
    "USDC": "usd-coin",
    "DOGE": "dogecoin",
    "TRX": "tron",
    "ADA": "cardano",
    "AVAX": "avalanche-2",
    "LINK": "chainlink",
}
SYMBOLS = frozenset((*CURRENCIES, *METALS, *COINS))
COINS_URL = (
    "https://api.coingecko.com/api/v3/simple/price?vs_currencies=try&include_24hr_change=true"
    f"&include_last_updated_at=true&ids={'%2C'.join(COINS.values())}"
)


class SourceError(Exception):
    """The answer is not what this source normally sends."""


@dataclass(frozen=True, slots=True)
class Quote:
    symbol: str
    at: datetime
    buying: Decimal
    selling: Decimal
    change_percent: Decimal | None = None


def official_archive_url(day: date) -> str:
    return f"https://www.tcmb.gov.tr/kurlar/{day:%Y%m}/{day:%d%m%Y}.xml"


def parse_market(body: bytes) -> list[Quote]:
    try:
        data = json.loads(body)
        updated = datetime.strptime(data["Update_Date"], "%Y-%m-%d %H:%M:%S")
    except (ValueError, KeyError, TypeError) as error:
        raise SourceError("unexpected format") from error
    at = min(updated.replace(tzinfo=ISTANBUL).astimezone(UTC), datetime.now(UTC))
    names = {code: code for code in CURRENCIES} | METALS
    quotes = []
    for symbol, name in names.items():
        entry = data.get(name)
        if not isinstance(entry, dict):
            continue
        buying, selling = _price(entry.get("Buying")), _price(entry.get("Selling"))
        if buying and selling:
            change = _number(entry.get("Change"))
            quotes.append(Quote(symbol, at, buying, selling, change))
    return quotes


def coin_history_url(symbol: str, days: int) -> str:
    return (
        f"https://api.coingecko.com/api/v3/coins/{COINS[symbol]}/market_chart"
        f"?vs_currency=try&interval=daily&days={days}"
    )


def parse_coins(body: bytes) -> list[Quote]:
    data = _json_object(body)
    now = datetime.now(UTC)
    quotes = []
    for symbol, name in COINS.items():
        entry = data.get(name)
        if not isinstance(entry, dict):
            continue
        price, at = _price(entry.get("try")), entry.get("last_updated_at")
        if price and isinstance(at, int | float):
            quotes.append(Quote(symbol, min(_from_unix(at), now), price, price, _change(entry)))
    if not quotes:
        raise SourceError("no prices")
    return quotes


def parse_coin_history(symbol: str, body: bytes) -> list[Quote]:
    points = _json_object(body).get("prices")
    if not isinstance(points, list):
        raise SourceError("no prices")
    quotes = []
    for point in points:
        if isinstance(point, list) and len(point) == 2 and isinstance(point[0], int | float):
            price = _price(point[1])
            if price:
                quotes.append(Quote(symbol, _from_unix(point[0] / 1000), price, price))
    return quotes


def _json_object(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError as error:
        raise SourceError("unexpected format") from error
    if not isinstance(data, dict):
        raise SourceError("unexpected format")
    return data


def _from_unix(seconds: float) -> datetime:
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (ValueError, OverflowError, OSError) as error:
        raise SourceError("unexpected time") from error


def _change(entry: dict[str, Any]) -> Decimal | None:
    change = _number(entry.get("try_24h_change"))
    return change if change is not None and abs(change) < 100_000 else None


def parse_official(body: bytes) -> list[Quote]:
    """Rates for one unit. The bulletin gives some currencies per 100 units."""
    try:
        root = fromstring(body, forbid_dtd=True)
        day = datetime.strptime(root.attrib["Date"], "%m/%d/%Y").date()
    except (ParseError, DefusedXmlException, ValueError, KeyError) as error:
        raise SourceError("unexpected format") from error
    # The bank publishes at 15:30.
    at = datetime.combine(day, time(15, 30), ISTANBUL).astimezone(UTC)
    quotes = []
    for item in root.iter("Currency"):
        symbol = item.get("CurrencyCode", "")
        unit = _price(item.findtext("Unit"))
        buying = _price(item.findtext("ForexBuying"))
        selling = _price(item.findtext("ForexSelling")) or buying
        if symbol in CURRENCIES and unit and buying and selling:
            quotes.append(Quote(symbol, at, buying / unit, selling / unit))
    return quotes


def archive_days(today: date, days: int) -> list[date]:
    """Working days before today. There is no bulletin for the weekend."""
    before = (today - timedelta(days=number) for number in range(1, days + 1))
    return [day for day in before if day.weekday() < 5]


def _number(value: Any) -> Decimal | None:
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return number if number.is_finite() and abs(number) < 100_000_000_000 else None


def _price(value: Any) -> Decimal | None:
    number = _number(value)
    return number if number and number > 0 else None
