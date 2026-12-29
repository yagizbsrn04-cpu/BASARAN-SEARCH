from datetime import UTC, datetime, timedelta

import pytest

from novasearch.crawler.feeds import FeedError, parse_feed
from novasearch.crawler.urls import normalize
from novasearch.news.catalog import feeds
from novasearch.news.topics import SECTIONS, SPORTS, classify

NOW = datetime.now(UTC)
URL = "https://site.test/rss"


def rss(items: str, head: str = "") -> bytes:
    return f"<?xml version='1.0'?>{head}<rss><channel>{items}</channel></rss>".encode()


def rfc822(at: datetime, zone: str = "+0000") -> str:
    return at.strftime(f"%a, %d %b %Y %H:%M:%S {zone}")


def test_rss() -> None:
    hour_ago = (NOW - timedelta(hours=1)).replace(microsecond=0)
    body = rss(
        f"<link>https://site.test/</link><item><link> /a?utm_source=rss </link>"
        f"<pubDate>{rfc822(hour_ago)}</pubDate></item>"
        f"<item><guid>https://site.test/b</guid><pubDate>{rfc822(hour_ago, 'Z')}</pubDate></item>"
        f"<item><guid isPermaLink='false'>123</guid><title>No link&nbsp;here</title></item>"
    )
    assert parse_feed(body, URL) == {
        "https://site.test/a": hour_ago,
        "https://site.test/b": hour_ago,
    }


def test_atom_and_time_zones() -> None:
    body = f"""<feed xmlns="http://www.w3.org/2005/Atom"><link href="https://site.test/"/>
      <entry><link rel="edit" href="/edit"/><link href="/x"/>
      <published>{(NOW - timedelta(hours=2)).isoformat()}</published></entry></feed>""".encode()
    [(url, at)] = parse_feed(body, URL).items()
    assert url == "https://site.test/x"
    assert at == NOW - timedelta(hours=2)
    local = rfc822(NOW + timedelta(hours=2), "+0300")  # one hour ago in Istanbul
    [at] = parse_feed(rss(f"<item><link>/a</link><pubDate>{local}</pubDate></item>"), URL).values()
    assert timedelta(minutes=59) < NOW - at < timedelta(minutes=61)


def test_future_dates_become_now_and_old_articles_are_dropped() -> None:
    items = "".join(
        f"<item><link>/{name}</link><pubDate>{rfc822(NOW + shift)}</pubDate></item>"
        for name, shift in [("future", timedelta(days=3)), ("old", timedelta(days=-60))]
    )
    articles = parse_feed(rss(items + "<item><link>/undated</link></item>"), URL)
    assert set(articles) == {"https://site.test/future", "https://site.test/undated"}
    assert all(at <= datetime.now(UTC) for at in articles.values())


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html><body>Not found</body></html>",
        b"<rss><channel>",
        rss("<item><link>&x;</link></item>", '<!DOCTYPE r [<!ENTITY x "y">]>'),
    ],
)
def test_unusable_feeds(body: bytes) -> None:
    with pytest.raises(FeedError):
        parse_feed(body, URL)


@pytest.mark.parametrize(
    ("section", "sport", "path", "title", "expected"),
    [
        ("news", None, "/haber/dunya/x", "Seçim sonuçları", ("news", None, False)),
        ("news", None, "/haber/spor/x", "Fenerbahçe yeni transferini açıkladı", ("sport", "football", True)),
        ("news", None, "/ekonomi/x", "Merkez Bankası faiz kararı", ("finance", None, False)),
        ("news", None, "/news/business/x", "Prices fall", ("finance", None, False)),
        ("sport", None, "/x", "Yüzme: Milli yüzücü rekor kırdı", ("sport", "swimming", False)),
        ("sport", None, "/x", "EuroLeague'de Anadolu Efes kazandı", ("sport", "basketball", False)),
        ("sport", None, "/x", "FİLENİN SULTANLARI yarı finalde", ("sport", "volleyball", False)),
        ("sport", None, "/nfl/x", "American football results", ("sport", "american-football", False)),
        ("sport", None, "/x", "Striker signs for Arsenal in the Premier League", ("sport", "football", True)),
        ("sport", "swimming", "/x", "World record in Paris", ("sport", "swimming", False)),
        ("sport", None, "/x", "Something else", ("sport", None, False)),
        ("news", None, "/dunya/x", "Bitcoin yeni zirvede", ("crypto", None, False)),
        ("finance", None, "/x", "Kripto borsasına inceleme", ("crypto", None, False)),
        ("finance", None, "/x", "BIST 100 güne yükselişle başladı", ("stocks", None, False)),
        ("finance", None, "/x", "Wall Street closes higher", ("stocks", None, False)),
        ("news", None, "/x", "Minister shares holiday photo", ("news", None, False)),
        ("crypto", None, "/x", "Token listed", ("crypto", None, False)),
        ("finance", None, "/spor/x", "Kulüp hisseleri", ("stocks", None, False)),
    ],
)  # fmt: skip
def test_topics(
    section: str, sport: str | None, path: str, title: str, expected: tuple[str, str | None, bool]
) -> None:
    assert classify(section, sport, f"https://site.test{path}", title) == expected


def test_catalog_is_valid() -> None:
    entries = list(feeds())
    urls = [normalize(url) for url, _ in entries]
    assert None not in urls
    assert len(set(urls)) == len(urls), "a feed is listed twice"
    for _, news in entries:
        assert len(news.country) == 2
        assert news.section in SECTIONS
        assert news.sport is None or news.sport in SPORTS
    assert len({news.country for _, news in entries}) >= 60
