import gzip

import pytest

from novasearch.crawler.robots import parse_robots
from novasearch.crawler.sitemaps import SitemapError, parse_sitemap

SITE = "https://example.com"
SITEMAP = f"{SITE}/sitemap.xml"


def test_longest_rule_wins_and_wildcards_work() -> None:
    robots = parse_robots(
        "User-agent: *\nDisallow: /private\nAllow: /private/open\nDisallow: /*.zip$"
    )
    assert robots.allows(f"{SITE}/")
    assert not robots.allows(f"{SITE}/private/x")
    assert robots.allows(f"{SITE}/private/open/x")
    assert not robots.allows(f"{SITE}/file.zip")
    assert robots.allows(f"{SITE}/file.zip?x")


def test_group_for_our_name_replaces_the_general_group() -> None:
    robots = parse_robots(
        "User-agent: *\nDisallow: /\n\nUser-agent: basaransearchbot\nDisallow: /no\nCrawl-delay: 7"
    )
    assert robots.allows(f"{SITE}/yes")
    assert not robots.allows(f"{SITE}/no")
    assert robots.crawl_delay_seconds == 7


@pytest.mark.parametrize("delay", ["-5", "nan", "inf", "soon"])
def test_senseless_delays_are_ignored(delay: str) -> None:
    assert parse_robots(f"User-agent: *\nCrawl-delay: {delay}").crawl_delay_seconds is None


def test_html_error_page_as_robots_allows_everything() -> None:
    assert parse_robots("<html><body>Not found</body></html>").allows(f"{SITE}/a")


def sitemap(entries: str) -> bytes:
    xmlns = "http://www.sitemaps.org/schemas/sitemap/0.9"
    return f'<?xml version="1.0"?><urlset xmlns="{xmlns}">{entries}</urlset>'.encode()


def test_sitemap_keeps_own_host_only() -> None:
    body = sitemap(
        f"<url><loc> {SITE}/a </loc><lastmod>2024-01-02</lastmod></url>"
        "<url><loc>https://victim.example/</loc></url><url><loc>/b</loc></url>"
    )
    for data in (body, gzip.compress(body)):
        pages = parse_sitemap(data, SITEMAP).pages
        assert list(pages) == [f"{SITE}/a", f"{SITE}/b"]
        assert pages[f"{SITE}/a"] is not None


def test_sitemap_index() -> None:
    body = f"<sitemapindex><sitemap><loc>{SITE}/1.xml</loc></sitemap></sitemapindex>".encode()
    assert parse_sitemap(body, SITEMAP).sitemaps == [f"{SITE}/1.xml"]


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html><p>not xml",
        b"\x1f\x8b broken",
        b'<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;">]><urlset><loc>&b;</loc></urlset>',
        b'<!DOCTYPE x [<!ENTITY f SYSTEM "file:///etc/passwd">]><urlset><loc>&f;</loc></urlset>',
        gzip.compress(b" " * 60_000_000, compresslevel=1),
    ],
    ids=["empty", "html", "bad-gzip", "entity-bomb", "external-entity", "gzip-bomb"],
)
def test_unusable_sitemaps(body: bytes) -> None:
    with pytest.raises(SitemapError):
        parse_sitemap(body, SITEMAP)
