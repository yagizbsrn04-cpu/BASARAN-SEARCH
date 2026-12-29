"""The crawl loop: lease, fetch, parse, store."""

import asyncio
import time

import structlog

from novasearch.config import Settings
from novasearch.crawler import results
from novasearch.crawler.extract import parse_page
from novasearch.crawler.feeds import FeedError, parse_feed
from novasearch.crawler.fetch import (
    REDIRECTS,
    Fetcher,
    FetchError,
    Response,
    TooLargeError,
    redirect_target,
)
from novasearch.crawler.frontier import Frontier, Lease
from novasearch.crawler.network import BlockedAddressError
from novasearch.crawler.robots import parse_robots
from novasearch.crawler.sandbox import ParseAbortedError, Sandbox
from novasearch.crawler.sitemaps import MAX_SITEMAP_BYTES, SitemapError, parse_sitemap
from novasearch.db.models import UrlKind
from novasearch.metrics import CRAWL_ACTIVE, CRAWL_BYTES, CRAWL_DURATION, CRAWL_RESULTS

MAX_PAGE_BYTES = 5 * 1024 * 1024
MAX_BYTES = {
    UrlKind.PAGE: MAX_PAGE_BYTES,
    UrlKind.FEED: MAX_PAGE_BYTES,
    UrlKind.SITEMAP: MAX_SITEMAP_BYTES,
}
ACCEPT = {
    UrlKind.PAGE: "text/html,application/xhtml+xml;q=0.9",
    UrlKind.FEED: "application/rss+xml,application/atom+xml,application/xml;q=0.9,*/*;q=0.5",
    UrlKind.SITEMAP: "*/*",
}
HTML_TYPES = frozenset({"text/html", "application/xhtml+xml"})
POLL_SECONDS = 0.5
REAP_SECONDS = 30.0
SHUTDOWN_SECONDS = 30.0

log = structlog.get_logger(__name__)


class Crawler:
    def __init__(
        self, frontier: Frontier, fetcher: Fetcher, sandbox: Sandbox, settings: Settings
    ) -> None:
        self._frontier = frontier
        self._fetcher = fetcher
        self._sandbox = sandbox
        self._concurrency = settings.crawler_concurrency
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        """Finish the requests in progress, then return from ``run``."""
        self._stopping.set()

    async def run(self, *, until_idle: bool = False) -> None:
        active: set[asyncio.Task[None]] = set()
        next_reap = 0.0
        try:
            while not self._stopping.is_set():
                if time.monotonic() >= next_reap:
                    await self._frontier.reap()
                    next_reap = time.monotonic() + REAP_SECONDS
                leases = []
                if len(active) < self._concurrency:
                    leases = await self._frontier.lease(self._concurrency - len(active))
                active |= {asyncio.create_task(self._handle(lease)) for lease in leases}
                CRAWL_ACTIVE.set(len(active))
                if until_idle and not active and not await self._frontier.has_work():
                    return
                active = await self._wait(active)
        finally:
            if active:
                _, unfinished = await asyncio.wait(active, timeout=SHUTDOWN_SECONDS)
                # Their leases expire, and another worker takes the URLs.
                for task in unfinished:
                    task.cancel()
            CRAWL_ACTIVE.set(0)

    async def _wait(self, active: set[asyncio.Task[None]]) -> set[asyncio.Task[None]]:
        """Sleep until a task ends, a poll is due or we are asked to stop."""
        stopping = asyncio.create_task(self._stopping.wait())
        try:
            _, pending = await asyncio.wait(
                {stopping, *active}, timeout=POLL_SECONDS, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            stopping.cancel()
        return {task for task in active if task in pending}

    async def _handle(self, lease: Lease) -> None:
        start = time.perf_counter()
        try:
            result = await self.process(lease)
            name = type(result).__name__
            if not await self._frontier.finish(lease, result):
                name = "LeaseLost"
        except Exception:
            # One bad page must not stop the crawl. The lease expires and counts as an attempt.
            log.exception("crawl_error", url=lease.url)
            name = "Error"
        elapsed = time.perf_counter() - start
        CRAWL_RESULTS.labels(name).inc()
        CRAWL_DURATION.observe(elapsed)
        log.info("crawled", url=lease.url, result=name, duration_ms=round(elapsed * 1000))

    async def process(self, lease: Lease) -> results.Result:
        """Make the one request that this lease allows, and interpret the answer."""
        try:
            if lease.robots_txt is None:
                return await self._robots(lease)
            if not parse_robots(lease.robots_txt).allows(lease.url):
                return results.Disallowed()
            response = await self._fetcher.get(
                lease.url,
                max_bytes=MAX_BYTES[lease.kind],
                accept=ACCEPT[lease.kind],
                etag=lease.etag,
                last_modified=lease.last_modified,
            )
        except BlockedAddressError as error:
            log.warning("host_blocked", url=lease.url, reason=str(error))
            return results.HostBlocked()
        except TooLargeError:
            return results.Unusable(200, "too large")
        except FetchError as error:
            return results.Failed(None, str(error), host_problem=True)
        CRAWL_BYTES.inc(len(response.body))
        try:
            return await self._interpret(lease, response)
        except ParseAbortedError as error:
            log.warning("parse_aborted", url=lease.url, reason=str(error))
            return results.Unusable(response.status, "cannot be parsed")

    async def _robots(self, lease: Lease) -> results.Result:
        try:
            response = await self._fetcher.get_robots(str(lease.origin))
        except FetchError:
            return results.RobotsUnavailable(None)
        if response.status == 200:
            text = response.body.decode("utf-8-sig", "replace")
            robots = parse_robots(text)
            return results.RobotsFetched(200, text, robots.crawl_delay_seconds, robots.sitemaps)
        if 400 <= response.status < 500 and response.status != 429:
            return results.RobotsFetched(response.status, "", None)  # no file means no rules
        return results.RobotsUnavailable(response.status, response.retry_after_seconds)

    async def _interpret(self, lease: Lease, response: Response) -> results.Result:
        status = response.status
        if status == 304 and (lease.etag or lease.last_modified):
            return results.NotModified()
        if status in REDIRECTS:
            return results.Redirected(status, redirect_target(response, lease.url))
        if status == 429 or status >= 500:
            return results.Failed(
                status,
                "server error",
                host_problem=status in (429, 503),
                retry_after_seconds=response.retry_after_seconds,
            )
        if status != 200:
            return results.Unusable(status, "no content")

        etag, modified = response.headers.get("ETag"), response.headers.get("Last-Modified")
        if lease.kind is UrlKind.SITEMAP:
            try:
                sitemap = await self._sandbox.run(parse_sitemap, response.body, lease.url)
            except SitemapError as error:
                return results.Unusable(status, str(error))
            return results.SitemapFetched(sitemap, etag, modified)
        if lease.kind is UrlKind.FEED:
            try:
                articles = await self._sandbox.run(parse_feed, response.body, lease.url)
            except FeedError as error:
                return results.Unusable(status, str(error))
            return results.FeedFetched(articles, etag, modified)
        if response.content_type not in HTML_TYPES:
            return results.Unusable(status, "not HTML")
        robots_header = ",".join(response.headers.getall("X-Robots-Tag", []))
        page = await self._sandbox.run(
            parse_page, response.body, response.charset, lease.url, robots_header
        )
        return results.PageFetched(page, etag, modified)
