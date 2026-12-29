import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from novasearch.markets.sources import (
    SourceError,
    archive_days,
    official_archive_url,
    parse_coin_history,
    parse_coins,
    parse_market,
    parse_official,
)

# Shortened copies of real answers from December 2026.
MARKET = {
    "Update_Date": "2026-12-29 10:05:02",
    "USD": {"Buying": 51.6748, "Type": "Currency", "Selling": 51.6808, "Change": 0.06},
    "GRA": {"Buying": 6009.25, "Type": "Gold", "Selling": 6010.05, "Change": 0.71},
    "GUMUS": {"Buying": 70.71, "Type": "Gold", "Selling": 70.79, "Change": 1.8},
    "ONS": {"Buying": 0, "Selling": 0, "Change": 0.65},
    "PAL": {"Selling": 0, "Change": 0.83},
    "EUR": {"Buying": "bad", "Selling": 55.1},
}
OFFICIAL = b"""<?xml version="1.0" encoding="UTF-8"?>
<Tarih_Date Tarih="28.12.2026" Date="12/28/2026" Bulten_No="2026/245">
<Currency CrossOrder="0" Kod="USD" CurrencyCode="USD"><Unit>1</Unit><Isim>ABD DOLARI</Isim>
<ForexBuying>51.5575</ForexBuying><ForexSelling>51.6504</ForexSelling></Currency>
<Currency Kod="JPY" CurrencyCode="JPY"><Unit>100</Unit>
<ForexBuying>31.6063</ForexBuying><ForexSelling>31.8156</ForexSelling></Currency>
<Currency Kod="XDR" CurrencyCode="XDR"><Unit>1</Unit><ForexBuying>70</ForexBuying><ForexSelling/>
</Currency></Tarih_Date>"""


def test_market() -> None:
    quotes = {quote.symbol: quote for quote in parse_market(json.dumps(MARKET).encode())}
    assert set(quotes) == {"USD", "GOLD_GRAM", "SILVER_GRAM"}, "zero and broken prices are left out"
    gold = quotes["GOLD_GRAM"]
    assert (gold.buying, gold.selling) == (Decimal("6009.25"), Decimal("6010.05"))
    assert gold.change_percent == Decimal("0.71")
    assert gold.at == datetime(2026, 12, 29, 7, 5, 2, tzinfo=UTC), "Istanbul is 3 hours ahead"


def test_official_rates_are_for_one_unit() -> None:
    quotes = {quote.symbol: quote for quote in parse_official(OFFICIAL)}
    assert set(quotes) == {"USD", "JPY"}
    assert quotes["JPY"].selling == Decimal("0.318156")
    assert quotes["USD"].at == datetime(2026, 12, 28, 12, 30, tzinfo=UTC)


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"Update_Date": "x"}', b"<html>"])
def test_unexpected_answers(body: bytes) -> None:
    with pytest.raises(SourceError):
        parse_market(body)
    with pytest.raises(SourceError):
        parse_official(body)


def test_archive_skips_weekends() -> None:
    days = archive_days(date(2026, 12, 29), 5)
    assert days == [date(2026, 12, 28), date(2026, 12, 25), date(2026, 12, 24)]
    assert official_archive_url(days[0]) == "https://www.tcmb.gov.tr/kurlar/202612/28122026.xml"


def test_coins() -> None:
    body = json.dumps(
        {
            "bitcoin": {
                "try": 4_512_345.67,
                "try_24h_change": -1.234,
                "last_updated_at": 1798545000,
            },
            "tether": {"try": 51.7, "try_24h_change": None, "last_updated_at": 1798545000},
            "ethereum": {},
        }
    ).encode()
    bitcoin, tether = parse_coins(body)
    assert (bitcoin.symbol, bitcoin.selling) == ("BTC", Decimal("4512345.67"))
    assert bitcoin.change_percent == Decimal("-1.234")
    assert bitcoin.at == datetime(2026, 12, 29, 11, 50, tzinfo=UTC)
    assert tether.change_percent is None


def test_coin_history() -> None:
    body = b'{"prices": [[1798416000000, 4400000.5], [1798502400000, null], ["x", 1]]}'
    [quote] = parse_coin_history("BTC", body)
    assert (quote.at, quote.selling) == (datetime(2026, 12, 28, tzinfo=UTC), Decimal("4400000.5"))


@pytest.mark.parametrize("body", [b"", b"[]", b"{}", b'{"status": {"error_code": 429}}'])
def test_refused_coin_requests(body: bytes) -> None:
    with pytest.raises(SourceError):
        parse_coins(body)
    with pytest.raises(SourceError):
        parse_coin_history("BTC", body)
