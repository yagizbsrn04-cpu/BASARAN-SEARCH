"""Crawls real HTTP servers on this machine and stores into a real PostgreSQL."""

import asyncio
import itertools
import socket
import time
from collections import Counter, defaultdict
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any

import httpx
import pytest
from aiohttp import web
from aiohttp.abc import AbstractResolver, ResolveResult
from aiohttp.test_utils import TestServer
from sqlalchemy import text

from conftest import ADMIN_KEY
from novasearch.config import CrawlScope, Settings
from novasearch.crawler import results
from novasearch.crawler.fetch import Fetcher
from novasearch.crawler.frontier import MAX_ATTEMPTS, Frontier, News
from novasearch.crawler.network import Guard
from novasearch.crawler.sandbox import Sandbox
from novasearch.crawler.worker import Crawler
from novasearch.resources import Resources

pytestmark = pytest.mark.integration

DELAY = 0.1


class Web:
    """A small web on one local port. The Host header selects the site."""

    def __init__(self) -> None:
        self.pages: dict[str, Any] = {}
        self.requests: list[tuple[float, str, dict[str, str]]] = []
        self.active: Counter[str] = Counter()
        self.overlaps = 0
        self.port = 0

    def url(self, address: str) -> str:
        host, _, path = address.partition("/")
        return f"http://{host}:{self.port}/{path}"

    def seen(self, address: str) -> int:
        return sum(1 for _, requested, _ in self.requests if requested == address)

    async def handle(self, request: web.Request) -> web.StreamResponse:
        host = request.url.host or ""
        address = f"{host}{request.path_qs}"
        self.requests.append((time.monotonic(), address, dict(request.headers)))
        self.active[host] += 1
        self.overlaps += self.active[host] > 1
        try:
            await asyncio.sleep(0.01)
            page = self.pages.get(address)
            if callable(page):
                result = page(request)
                page = await result if asyncio.iscoroutine(result) else result
            if page is None:
                return web.Response(status=404)
            if isinstance(page, str):
                kind = "text/plain" if address.endswith("robots.txt") else "text/html"
                return web.Response(text=page, content_type=kind)
            return page
        finally:
            self.active[host] -= 1


class LocalDns(AbstractResolver):
    """Every name is this machine, except names that start with ``internal``."""

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[ResolveResult]:
        ip = "10.0.0.1" if host.startswith("internal") else "127.0.0.1"
        return [
            ResolveResult(
                hostname=host, host=ip, port=port, family=socket.AF_INET, proto=0, flags=0
            )
        ]

    async def close(self) -> None:
        pass


@pytest.fixture
async def site() -> AsyncIterator[Web]:
    fake = Web()
    app = web.Application()
    app.router.add_get("/{path:.*}", fake.handle)
    async with TestServer(app) as server:
        fake.port = server.port or 0
        yield fake


type Crawl = Callable[..., Awaitable[None]]


@pytest.fixture
async def sandbox() -> AsyncIterator[Sandbox]:
    async with Sandbox(1, time_limit_seconds=2) as running:
        yield running


@pytest.fixture
def crawl(site: Web, settings: Settings, resources: Resources, sandbox: Sandbox) -> Crawl:
    async def run(*seeds: str, workers: int = 1, **changes: Any) -> None:
        config = settings.model_copy(
            update={"crawler_delay_seconds": DELAY, "crawler_timeout_seconds": 2, **changes}
        )
        frontier = Frontier(resources.sessions, config)
        if seeds:
            accepted, _ = await frontier.add_seeds([site.url(seed) for seed in seeds])
            assert len(accepted) == len(seeds)
        fetchers = [
            Fetcher(
                contact="https://example.com/bot",
                concurrency=10,
                timeout_seconds=2,
                guard=Guard(ports=[site.port], trusted_addresses=["127.0.0.1"]),
                resolver=LocalDns(),
            )
            for _ in range(workers)
        ]
        crawlers = [
            Crawler(Frontier(resources.sessions, config), fetcher, sandbox, config)
            for fetcher in fetchers
        ]
        try:
            async with asyncio.timeout(40):
                await asyncio.gather(*(crawler.run(until_idle=True) for crawler in crawlers))
        finally:
            for fetcher in fetchers:
                await fetcher.__aexit__(None, None, None)

    return run


@pytest.fixture
def query(resources: Resources) -> Callable[..., Awaitable[list[Any]]]:
    async def run(sql: str, **values: Any) -> list[Any]:
        async with resources.sessions.begin() as session:
            result = await session.execute(text(sql), values)
            return [tuple(row) for row in result] if result.returns_rows else []

    return run


type Query = Callable[..., Awaitable[list[Any]]]


def page(title: str, *links: str, head: str = "") -> str:
    anchors = "".join(f'<a href="{link}">to {link}</a>' for link in links)
    return (
        f"<html><head><title>{title}</title>{head}</head><body>{title} body {anchors}</body></html>"
    )


async def make_everything_due(query: Query) -> None:
    await query("UPDATE urls SET next_crawl_at = now() WHERE state = 'queued'")
    await query("UPDATE hosts SET next_fetch_at = now()")


async def test_crawls_a_site_and_stores_pages_and_links(
    site: Web, crawl: Crawl, query: Query
) -> None:
    site.pages = {
        "a.test/robots.txt": "User-agent: *\nDisallow: /private",
        "a.test/": page("Home", "/one", "/one#x", "/private/x", "http://other.test/"),
        "a.test/one": page("One", "/", "/missing"),
        "a.test/private/x": page("Secret"),
    }
    await crawl("a.test/")
    documents = await query("SELECT title, content, version FROM documents ORDER BY title")
    assert documents[0] == ("Home", documents[0][1], 1)
    assert [row[0] for row in documents] == ["Home", "One"]
    links = await query("""
        SELECT s.url, t.url, anchor_text FROM links
        JOIN urls s ON s.id = source_url_id JOIN urls t ON t.id = target_url_id ORDER BY 1, 2
    """)
    assert (site.url("a.test/"), site.url("a.test/one"), "to /one") in links

    assert site.seen("a.test/private/x") == 0
    assert site.requests[0][1] == "a.test/robots.txt"
    states = dict(await query("SELECT url, state FROM urls"))
    assert states[site.url("a.test/private/x")] == "excluded"
    assert not any("other.test" in url for url in states), "out of scope"
    headers = site.requests[0][2]
    assert "BasaranSearchBot" in headers["User-Agent"]
    assert "https://example.com/bot" in headers["User-Agent"]
    assert await query("SELECT count(*) FROM urls WHERE state = 'leased'") == [(0,)]


async def test_many_workers_keep_the_delay_and_fetch_each_page_once(
    site: Web, crawl: Crawl, query: Query
) -> None:
    hosts = [f"h{number}.test" for number in range(4)]
    for host in hosts:
        site.pages[f"{host}/robots.txt"] = "User-agent: *\nDisallow: /never"
        site.pages[f"{host}/"] = page(host, *[f"/p{n}" for n in range(8)], "/never")
        for number in range(8):
            site.pages[f"{host}/p{number}"] = page(f"{host} {number}", "/", "/never/again")
    await crawl(*[f"{host}/" for host in hosts], workers=4)

    times: dict[str, list[float]] = defaultdict(list)
    for at, address, _ in site.requests:
        times[address.partition("/")[0]].append(at)
    for host in hosts:
        gaps = [later - sooner for sooner, later in zip(times[host], times[host][1:], strict=False)]
        assert min(gaps) >= DELAY, f"{host} was asked again after {min(gaps):.3f} s"
    assert site.overlaps == 0
    assert max(Counter(address for _, address, _ in site.requests).values()) == 1
    assert not any("/never" in address for _, address, _ in site.requests)
    assert await query("SELECT count(*) FROM documents") == [(36,)]


async def test_crawl_delay_from_robots_is_kept(site: Web, crawl: Crawl) -> None:
    site.pages = {
        "a.test/robots.txt": "User-agent: *\nCrawl-delay: 0.6",
        "a.test/": page("Home", "/one"),
        "a.test/one": page("One"),
    }
    await crawl("a.test/")
    times = [at for at, _, _ in site.requests]
    assert min(b - a for a, b in itertools.pairwise(times)) >= 0.6


async def test_sitemaps_lead_to_unlinked_pages(site: Web, crawl: Crawl, query: Query) -> None:
    def xml(body: str) -> Callable[[web.Request], web.Response]:
        return lambda _: web.Response(text=body, content_type="application/xml")

    site.pages = {
        "a.test/robots.txt": f"Sitemap: {site.url('a.test/index.xml')}",
        "a.test/index.xml": xml(
            f"<sitemapindex><sitemap><loc>{site.url('a.test/s1.xml')}</loc></sitemap></sitemapindex>"
        ),
        "a.test/s1.xml": xml(f"<urlset><url><loc>{site.url('a.test/hidden')}</loc></url></urlset>"),
        "a.test/": page("Home"),
        "a.test/hidden": page("Hidden"),
    }
    await crawl("a.test/")
    assert await query("SELECT title FROM documents ORDER BY 1") == [("Hidden",), ("Home",)]


async def test_traps_end(site: Web, crawl: Crawl, query: Query) -> None:
    def calendar(request: web.Request) -> str:
        day = int(request.query.get("day", "0"))
        return page(f"Day {day}", f"/calendar?day={day + 1}")

    def loop(request: web.Request) -> web.Response:
        step = int(request.query["n"])
        return web.Response(status=302, headers={"Location": f"/loop?n={step + 1}"})

    class Any_(dict[str, Any]):
        def get(self, key: str, default: Any = None) -> Any:
            if key.startswith("a.test/calendar"):
                return calendar
            return loop if key.startswith("a.test/loop") else super().get(key, default)

    site.pages = Any_({"a.test/": page("Home", "/calendar", "/loop?n=0", "/self", "x/")})
    site.pages["a.test/self"] = lambda _: web.Response(status=301, headers={"Location": "/self"})
    await crawl("a.test/", crawler_max_depth=4)
    assert sum("calendar" in address for _, address, _ in site.requests) == 4
    assert sum("loop" in address for _, address, _ in site.requests) == 4
    assert site.seen("a.test/self") == 1


async def test_url_limit_per_host(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {"a.test/": page("Home", *[f"/p{number}" for number in range(50)])}
    await crawl("a.test/", crawler_max_urls_per_host=10)
    assert await query("SELECT count(*), max(url_count) FROM urls, hosts") == [(10, 10)]


async def test_seed_may_redirect_to_its_real_host(site: Web, crawl: Crawl, query: Query) -> None:
    target = {"Location": site.url("www.a.test/")}
    site.pages = {
        "a.test/": lambda _: web.Response(status=301, headers=target),
        "www.a.test/": page("Real", "http://elsewhere.test/"),
    }
    await crawl("a.test/")
    assert await query("SELECT title FROM documents") == [("Real",)]
    assert await query("SELECT count(*) FROM hosts") == [(2,)]
    assert await query("SELECT count(*) FROM links") == [(1,)]


async def test_open_scope_follows_other_hosts(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {
        "a.test/": page("A", site.url("b.test/")),
        "b.test/": page("B", site.url("internal.test/admin")),
    }
    await crawl("a.test/", crawler_scope=CrawlScope.OPEN)
    assert await query("SELECT title FROM documents ORDER BY 1") == [("A",), ("B",)]
    assert await query("SELECT hostname FROM hosts WHERE blocked") == [("internal.test",)]
    assert not any("internal" in address for _, address, _ in site.requests)


async def test_recrawl_is_conditional_and_detects_changes(
    site: Web, crawl: Crawl, query: Query
) -> None:
    body = page("Old")

    def tagged(request: web.Request) -> web.Response:
        tag = f'"{hash(body)}"'
        if request.headers.get("If-None-Match") == tag:
            return web.Response(status=304)
        return web.Response(text=body, content_type="text/html", headers={"ETag": tag})

    site.pages = {"a.test/": tagged}
    state = """SELECT title, version, crawl_interval_seconds / 86400.0 FROM documents
               JOIN urls ON urls.id = url_id"""
    await crawl("a.test/")
    assert await query(state) == [("Old", 1, 7)]

    await make_everything_due(query)
    await crawl()
    assert await query("SELECT last_status FROM urls WHERE kind = 'page'") == [(304,)]
    assert await query(state) == [("Old", 1, 10.5)]

    body = page("New")
    await make_everything_due(query)
    await crawl()
    assert await query(state) == [("New", 2, 5.25)]


async def test_new_images_count_as_a_change(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {"a.test/": page("Home")}
    await crawl("a.test/")
    state = "SELECT version, images FROM documents"
    assert await query(state) == [(1, [])]
    picture = '<meta property="og:image" content="https://a.test/cat.jpg">'
    site.pages = {"a.test/": page("Home", head=picture)}
    await make_everything_due(query)
    await crawl()
    images = [{"url": "https://a.test/cat.jpg", "text": "Home"}]
    assert await query(state) == [(2, images)]
    await make_everything_due(query)
    await crawl()
    assert await query(state) == [(2, images)]


async def test_vanished_page_is_marked_removed(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {"a.test/": page("Home")}
    await crawl("a.test/")
    site.pages = {}
    await make_everything_due(query)
    await crawl()
    state = "SELECT removed_at IS NOT NULL, version FROM documents"
    assert await query(state) == [(True, 2)]

    site.pages = {"a.test/": page("Home")}
    await make_everything_due(query)
    await crawl()
    assert await query(state) == [(False, 3)]


async def test_answers_that_are_not_indexed(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {
        "a.test/": page("Home", "/login", "/file.pdf", "/huge", "/noindex", "/deep"),
        "a.test/login": lambda _: web.Response(status=401),
        "a.test/file.pdf": lambda _: web.Response(body=b"%PDF", content_type="application/pdf"),
        "a.test/huge": "x" * 6_000_000,
        "a.test/noindex": page("No", "/after", head='<meta name="robots" content="noindex">'),
        "a.test/deep": "<div>" * 500_000,
        "a.test/after": page("After"),
    }
    await crawl("a.test/")
    assert await query("SELECT title FROM documents ORDER BY 1") == [("After",), ("Home",)]


async def test_robots_failure_stops_the_host(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {
        "a.test/robots.txt": lambda _: web.Response(status=500),
        "a.test/": page("Home"),
    }
    await crawl("a.test/")
    assert site.seen("a.test/") == 0
    assert (await query("SELECT failures, next_fetch_at > now() + interval '50 s' FROM hosts")) == [
        (1, True)
    ]


async def test_changed_robots_frees_excluded_urls(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {"a.test/robots.txt": "User-agent: *\nDisallow: /", "a.test/": page("Home")}
    await crawl("a.test/")
    assert site.seen("a.test/") == 0
    site.pages["a.test/robots.txt"] = "User-agent: *\nDisallow:"
    await query("UPDATE hosts SET robots_fetched_at = now() - interval '2 days'")
    await query("INSERT INTO urls (host_id, url) SELECT id, :u FROM hosts", u=site.url("a.test/n"))
    await make_everything_due(query)
    await crawl()
    assert await query("SELECT title FROM documents") == [("Home",)]


async def test_overload_answer_backs_off_as_asked(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {
        "a.test/": page("Home", "/busy", "/next"),
        "a.test/busy": lambda _: web.Response(status=429, headers={"Retry-After": "3000"}),
        "a.test/next": page("Next"),
    }
    await crawl("a.test/")
    assert site.seen("a.test/next") == 0
    wait = "SELECT next_fetch_at BETWEEN now() + interval '2900 s' AND now() + interval '3000 s'"
    assert await query(f"{wait} FROM hosts") == [(True,)]


async def test_gives_up_on_a_page_that_keeps_failing(site: Web, crawl: Crawl, query: Query) -> None:
    site.pages = {"a.test/": lambda _: web.Response(status=500)}
    await crawl("a.test/")
    for _ in range(MAX_ATTEMPTS + 1):
        await make_everything_due(query)
        await crawl()
    assert site.seen("a.test/") == MAX_ATTEMPTS
    assert await query("SELECT state FROM urls WHERE kind = 'page'") == [("failed",)]


async def test_dead_worker_loses_its_lease_and_cannot_write_later(
    site: Web, settings: Settings, resources: Resources, query: Query
) -> None:
    frontier = Frontier(resources.sessions, settings)
    await frontier.add_seeds([site.url("a.test/")])
    [first] = await frontier.lease(5)
    assert await frontier.lease(5) == []

    past = "now() - interval '1 s'"
    await query(f"UPDATE urls SET lease_expires_at = {past}")  # noqa: S608
    await query(f"UPDATE hosts SET next_fetch_at = {past}")  # noqa: S608
    await frontier.reap()
    assert await query("SELECT state, attempts FROM urls") == [("queued", 1)]

    await query("UPDATE urls SET next_crawl_at = now()")
    [second] = await frontier.lease(5)
    assert not await frontier.finish(first, results.Unusable(404, "late"))
    assert await query("SELECT state, last_status FROM urls") == [("leased", None)]
    assert await frontier.finish(second, results.Unusable(404, "in time"))


async def test_stop_lets_running_requests_finish(
    site: Web, settings: Settings, resources: Resources, sandbox: Sandbox, query: Query
) -> None:
    started = asyncio.Event()

    async def slow(_: web.Request) -> str:
        started.set()
        await asyncio.sleep(0.5)
        return page("Slow")

    site.pages = {"a.test/": slow}
    config = settings.model_copy(update={"crawler_delay_seconds": DELAY})
    frontier = Frontier(resources.sessions, config)
    await frontier.add_seeds([site.url("a.test/")])
    async with Fetcher(
        contact="https://example.com/bot",
        concurrency=5,
        timeout_seconds=5,
        guard=Guard(ports=[site.port], trusted_addresses=["127.0.0.1"]),
        resolver=LocalDns(),
    ) as fetcher:
        crawler = Crawler(frontier, fetcher, sandbox, config)
        running = asyncio.create_task(crawler.run())
        async with asyncio.timeout(10):
            await started.wait()
            crawler.stop()
            await running
    assert await query("SELECT title FROM documents") == [("Slow",)]


def feed(*articles: str) -> Callable[[web.Request], web.Response]:
    items = "".join(f"<item><link>{link}</link></item>" for link in articles)
    body = f"<rss><channel>{items}</channel></rss>"
    return lambda _: web.Response(text=body, content_type="application/rss+xml")


async def test_feed_brings_its_articles_and_nothing_else(
    site: Web, crawl: Crawl, query: Query, settings: Settings, resources: Resources
) -> None:
    news = News("tr", "sport", "football")
    frontier = Frontier(resources.sessions, settings)
    assert await frontier.add_feeds([(site.url("feeds.test/rss"), news)]) == 1
    assert await frontier.add_feeds([(site.url("feeds.test/rss"), news)]) == 0
    site.pages = {
        "feeds.test/rss": feed(site.url("go.test/1"), site.url("paper.test/2")),
        "go.test/1": lambda _: web.Response(
            status=302, headers={"Location": site.url("paper.test/1")}
        ),
        "paper.test/1": page("One", "/archive", "/2"),
        "paper.test/2": page("Two", "/archive"),
        "paper.test/archive": page("Archive"),
    }
    await crawl()
    rows = await query("""SELECT title, country, section, sport, news_at <= now(), urgent
                          FROM documents JOIN urls ON urls.id = url_id ORDER BY 1""")
    assert rows == [
        ("One", "tr", "sport", "football", True, False),
        ("Two", "tr", "sport", "football", True, False),
    ]
    assert site.seen("paper.test/archive") == 0
    assert site.seen("paper.test/sitemap.xml") == 0
    interval = "SELECT crawl_interval_seconds, state, urgent FROM urls WHERE kind = 'feed'"
    assert await query(interval) == [(900, "queued", True)]
    assert await query("SELECT count(*) FROM links") == [(2,)], "the redirect, and One to Two"

    # Seeding the site makes it a full part of the crawl.
    await crawl("paper.test/1")
    assert site.seen("paper.test/archive") == 1


async def test_news_goes_before_older_pages(
    site: Web, crawl: Crawl, query: Query, settings: Settings, resources: Resources
) -> None:
    site.pages = {"a.test/": page("Home", *[f"/p{number}" for number in range(20)])}
    for number in range(20):
        site.pages[f"a.test/p{number}"] = page(f"Page {number}")
    site.pages |= {"a.test/rss": feed("/fresh"), "a.test/fresh": page("Fresh")}
    frontier = Frontier(resources.sessions, settings)
    await frontier.add_seeds([site.url("a.test/")])
    await query(
        """INSERT INTO urls (host_id, url)
           SELECT id, :base || n FROM hosts, generate_series(0, 19) n""",
        base=site.url("a.test/p"),
    )
    await frontier.add_feeds([(site.url("a.test/rss"), News("tr", "news"))])
    await crawl()
    order = [address for _, address, _ in site.requests]
    assert order[1:3] == ["a.test/rss", "a.test/fresh"], "right after robots.txt"


async def test_known_page_becomes_news(
    site: Web, crawl: Crawl, query: Query, settings: Settings, resources: Resources
) -> None:
    site.pages = {"a.test/": page("Home"), "a.test/rss": feed("/")}
    await crawl("a.test/")
    assert await query("SELECT version FROM documents") == [(1,)]
    frontier = Frontier(resources.sessions, settings)
    await frontier.add_feeds([(site.url("a.test/rss"), News("tr", "news"))])
    await crawl()
    state = """SELECT version, section, sport FROM documents JOIN urls ON urls.id = url_id"""
    assert await query(state) == [(2, "news", None)], "the index must learn about it"
    await frontier.add_feeds([(site.url("a.test/sport"), News("tr", "sport", "tennis"))])
    site.pages["a.test/sport"] = feed("/")
    await crawl()
    assert await query(state) == [(3, "sport", "tennis")]


async def test_feed_that_was_found_as_a_page_first(
    site: Web, crawl: Crawl, query: Query, settings: Settings, resources: Resources
) -> None:
    """Sites link to their feeds, so the crawler may know the address already."""
    site.pages = {
        "a.test/": page("Home", "/rss"),
        "a.test/rss": feed("/article"),
        "a.test/article": page("Article"),
    }
    await crawl("a.test/")
    assert site.seen("a.test/article") == 0
    frontier = Frontier(resources.sessions, settings)
    news = News("tr", "news")
    assert await frontier.add_feeds([(site.url("a.test/rss"), news)]) == 1
    assert await frontier.add_feeds([(site.url("a.test/rss"), news)]) == 0
    await crawl()
    assert await query(
        "SELECT section, title FROM documents JOIN urls ON urls.id = url_id"
        " WHERE news_at IS NOT NULL"
    ) == [("news", "Article")]


async def test_broken_feed_is_tried_again_for_ever(
    site: Web, crawl: Crawl, query: Query, settings: Settings, resources: Resources
) -> None:
    site.pages = {"a.test/rss": lambda _: web.Response(status=500)}
    frontier = Frontier(resources.sessions, settings)
    await frontier.add_feeds([(site.url("a.test/rss"), News("tr", "news"))])
    for _ in range(MAX_ATTEMPTS + 2):
        await crawl()
        await make_everything_due(query)
    assert await query("SELECT state, last_status FROM urls") == [("queued", 500)]
    site.pages = {"a.test/rss": "<html>moved</html>"}
    await crawl()
    assert await query("SELECT state, last_status FROM urls") == [("queued", 200)]


async def test_seeds_endpoint(client: httpx.AsyncClient, query: Query) -> None:
    path = "/api/v1/admin/seeds"
    seeds = {"urls": ["https://Example.com", "http://127.0.0.1/", "ftp://example.com/"]}
    assert (await client.post(path, json=seeds)).status_code == 401
    response = await client.post(path, json=seeds, headers={"Authorization": f"Bearer {ADMIN_KEY}"})
    assert response.status_code == 202
    assert response.json() == {
        "queued": ["https://example.com/"],
        "rejected": ["http://127.0.0.1/", "ftp://example.com/"],
    }
    assert await query("SELECT url, state FROM urls") == [("https://example.com/", "queued")]
