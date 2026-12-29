"""The crawl queue and everything a crawl writes, in PostgreSQL.

Rules that hold with any number of workers:

* One lease is one request. (robots.txt redirects are the only exception.)
* A host has at most one lease. Leasing moves ``hosts.next_fetch_at`` to the lease expiry, and
  finishing moves it to "now plus the crawl delay".
* A lease expires. The expiry doubles as a fencing token: a worker that comes back too late finds
  that its token no longer matches, and its result is dropped.

Lock order is hosts by id, then URLs. Every transaction here follows it, so they cannot deadlock.
"""

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, NamedTuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from novasearch.config import CrawlScope, Settings
from novasearch.crawler import results
from novasearch.crawler.extract import Document
from novasearch.crawler.urls import Origin, normalize, origin_of
from novasearch.db.models import UrlKind

LEASE_SECONDS = 180
ROBOTS_LIFETIME_SECONDS = 24 * 3600
MAX_ATTEMPTS = 5
MAX_SITEMAP_DEPTH = 3
MAX_BACKOFF_SECONDS = 24 * 3600
DAY = 24 * 3600
MIN_INTERVAL_SECONDS = 1 * DAY
MAX_INTERVAL_SECONDS = 30 * DAY
MIN_FEED_INTERVAL_SECONDS = 15 * 60
MAX_FEED_INTERVAL_SECONDS = 2 * 3600
_BATCH = 5_000


@dataclass(frozen=True, slots=True)
class Lease:
    url_id: int
    host_id: int
    url: str
    kind: UrlKind
    depth: int
    attempts: int
    etag: str | None
    last_modified: str | None
    expires_at: datetime
    robots_txt: str | None  # None if it must be fetched first
    feed_only: bool = False
    news_at: datetime | None = None
    country: str | None = None
    section: str | None = None
    sport: str | None = None

    @property
    def origin(self) -> Origin:
        return origin_of(self.url)

    @property
    def news(self) -> "News | None":
        """What this URL passes on to the address that it redirects to or names as canonical."""
        if self.country is None or self.section is None:
            return None
        return News(self.country, self.section, self.sport, self.news_at)


class News(NamedTuple):
    """What a feed says about its articles. ``at`` is None for the feed itself."""

    country: str
    section: str
    sport: str | None = None
    at: datetime | None = None


class NewUrl(NamedTuple):
    url: str
    kind: UrlKind = UrlKind.PAGE
    depth: int = 0
    changed_at: datetime | None = None
    news: News | None = None


_LEASE = text("""
WITH ready AS (
    SELECT h.id FROM hosts h
    WHERE NOT h.blocked AND h.next_fetch_at <= now()
      AND EXISTS (SELECT FROM urls u WHERE u.host_id = h.id AND u.state = 'queued'
                  AND u.next_crawl_at <= now())
    ORDER BY h.next_fetch_at
    LIMIT :count
    FOR NO KEY UPDATE SKIP LOCKED
), held AS (
    UPDATE hosts h SET next_fetch_at = now() + make_interval(secs => :lease)
    FROM ready WHERE h.id = ready.id
    RETURNING h.id, h.feed_only, h.next_fetch_at AS expires_at,
        CASE WHEN h.robots_fetched_at > now() - make_interval(secs => :robots_lifetime)
             THEN h.robots_txt END AS robots_txt
), picked AS (
    SELECT held.*, coalesce(
        (SELECT u.id FROM urls u
         WHERE u.host_id = held.id AND u.state = 'queued' AND u.urgent AND u.next_crawl_at <= now()
         ORDER BY u.next_crawl_at LIMIT 1),
        (SELECT u.id FROM urls u
         WHERE u.host_id = held.id AND u.state = 'queued' AND u.next_crawl_at <= now()
         ORDER BY u.next_crawl_at LIMIT 1)
    ) AS url_id
    FROM held
)
UPDATE urls u SET state = 'leased', lease_expires_at = picked.expires_at
FROM picked WHERE u.id = picked.url_id AND u.state = 'queued'
RETURNING u.id AS url_id, u.host_id, u.url, u.kind, u.depth, u.attempts, u.etag, u.last_modified,
    u.lease_expires_at AS expires_at, picked.robots_txt, picked.feed_only,
    u.news_at, u.country, u.section, u.sport
""")

_REAP = text("""
WITH expired AS (
    SELECT id FROM urls WHERE state = 'leased' AND lease_expires_at < now()
    FOR UPDATE SKIP LOCKED
)
UPDATE urls u SET
    attempts = attempts + 1,
    lease_expires_at = NULL,
    state = CASE WHEN attempts + 1 >= :max_attempts AND kind <> 'feed' THEN 'failed'
                 ELSE 'queued' END,
    next_crawl_at = now() + make_interval(secs => least(60 * 4 ^ least(attempts, 10), 86400))
FROM expired WHERE u.id = expired.id
""")

# Host backoff is ignored on purpose: a host that is down must not keep a crawl from being idle.
_HAS_WORK = text("""
SELECT EXISTS (SELECT FROM urls WHERE state = 'leased') OR EXISTS (
    SELECT FROM hosts h WHERE NOT h.blocked AND h.failures = 0 AND EXISTS (
        SELECT FROM urls u WHERE u.host_id = h.id AND u.state = 'queued'
        AND u.next_crawl_at <= now()))
""")

# A row changes, and so asks to be indexed again, only if some field differs.
_SAVE_DOCUMENT = text("""
INSERT INTO documents AS d (url_id, canonical_url_id, title, description, content, language,
                            published_at, content_hash, minhash, images)
VALUES (:url_id, :canonical_url_id, :title, :description, :content, :language,
        :published_at, :content_hash, CAST(:minhash AS bigint[]),
        CAST(:images AS jsonb))
ON CONFLICT (url_id) DO UPDATE SET
    canonical_url_id = excluded.canonical_url_id, title = excluded.title,
    description = excluded.description, content = excluded.content, language = excluded.language,
    published_at = excluded.published_at, content_hash = excluded.content_hash,
    minhash = excluded.minhash, images = excluded.images,
    removed_at = NULL, version = d.version + 1, updated_at = now()
WHERE d.removed_at IS NOT NULL
   OR (d.canonical_url_id, d.title, d.description, d.language, d.published_at, d.content_hash,
       d.minhash, d.images)
      IS DISTINCT FROM
      (excluded.canonical_url_id, excluded.title, excluded.description, excluded.language,
       excluded.published_at, excluded.content_hash, excluded.minhash,
       excluded.images)
RETURNING url_id
""")


class Frontier:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], settings: Settings) -> None:
        self._sessions = sessions
        self._delay = settings.crawler_delay_seconds
        self._max_depth = settings.crawler_max_depth
        self._max_urls = settings.crawler_max_urls_per_host
        self._open = settings.crawler_scope is CrawlScope.OPEN

    async def add_seeds(self, urls: Iterable[str]) -> tuple[list[str], list[str]]:
        """Queue URLs for immediate crawling. Returns the accepted and the rejected ones."""
        accepted: dict[str, None] = {}
        rejected = []
        for url in urls:
            if normal := normalize(url):
                accepted[normal] = None
            else:
                rejected.append(url)
        async with self._sessions.begin() as session:
            origins = {origin_of(url) for url in accepted}
            await _add_hosts(session, origins)
            hosts = await _lock_hosts(session, origins)
            # A host that only a feed had named becomes a full part of the crawl. Reading its
            # robots.txt again also finds its sitemaps.
            await session.execute(
                text("""
                    UPDATE hosts SET feed_only = false, robots_fetched_at = NULL
                    WHERE id = ANY(CAST(:ids AS bigint[])) AND feed_only
                """),
                {"ids": [host.id for host in hosts.values()]},
            )
            for host in hosts.values():
                host.feed_only = False
            await self._insert_urls(session, [NewUrl(url) for url in accepted], hosts)
            await session.execute(
                text("""
                    UPDATE hosts SET blocked = false, failures = 0,
                        next_fetch_at = CASE WHEN blocked OR failures > 0 THEN now()
                                             ELSE next_fetch_at END
                    WHERE id IN (SELECT host_id FROM urls WHERE url = ANY(CAST(:urls AS text[])))
                """),
                {"urls": list(accepted)},
            )
            await session.execute(
                text("""
                    UPDATE urls SET state = 'queued', attempts = 0, depth = 0,
                        next_crawl_at = least(next_crawl_at, now())
                    WHERE url = ANY(CAST(:urls AS text[])) AND state <> 'leased'
                """),
                {"urls": list(accepted)},
            )
        return list(accepted), rejected

    async def add_feeds(self, feeds: Iterable[tuple[str, News]]) -> int:
        """Subscribe to news feeds. Returns how many are new."""
        urls = [
            NewUrl(normal, UrlKind.FEED, news=news)
            for url, news in feeds
            if (normal := normalize(url))
        ]
        async with self._sessions.begin() as session:
            origins = {origin_of(new.url) for new in urls}
            await _add_hosts(session, origins, feed_only=True)
            _, added = await self._insert_urls(session, urls, await _lock_hosts(session, origins))
            return added + await _turn_into_feeds(session, urls)

    async def lease(self, count: int) -> list[Lease]:
        """Lease up to ``count`` URLs, each from a different host that is ready."""
        async with self._sessions.begin() as session:
            rows = await session.execute(
                _LEASE,
                {
                    "count": count,
                    "lease": LEASE_SECONDS,
                    "robots_lifetime": ROBOTS_LIFETIME_SECONDS,
                },
            )
            return [Lease(**{**row, "kind": UrlKind(row["kind"])}) for row in rows.mappings()]

    async def reap(self) -> None:
        """Return the URLs of dead workers to the queue."""
        async with self._sessions.begin() as session:
            await session.execute(_REAP, {"max_attempts": MAX_ATTEMPTS})

    async def has_work(self) -> bool:
        """Whether something is due now or in progress."""
        async with self._sessions() as session:
            return bool(await session.scalar(_HAS_WORK))

    async def finish(self, lease: Lease, result: results.Result) -> bool:
        """Store a result and release the lease, in one transaction.

        Returns False, and stores nothing, if the lease was lost.
        """
        # New hosts are committed first: a later failure leaves at most an empty host behind.
        new_urls, new_hosts = self._discovered(lease, result)
        if new_hosts and new_urls:
            async with self._sessions.begin() as session:
                origins = {origin_of(new.url) for new in new_urls}
                await _add_hosts(session, origins, feed_only=any(new.news for new in new_urls))

        async with self._sessions.begin() as session:
            hosts = await _lock_hosts(session, {origin_of(new.url) for new in new_urls}, lease)
            held = await session.scalar(
                text("""
                    SELECT id FROM urls
                    WHERE id = :id AND state = 'leased' AND lease_expires_at = :token
                    FOR NO KEY UPDATE
                """),
                {"id": lease.url_id, "token": lease.expires_at},
            )
            if held is None:
                return False
            ids, added = await self._insert_urls(session, new_urls, hosts)
            await self._store(session, lease, result, ids, added)
            return True

    def _discovered(self, lease: Lease, result: results.Result) -> tuple[list[NewUrl], bool]:
        """URLs that a result mentions, and whether they may introduce new hosts."""
        depth = lease.depth + 1
        articles_only = lease.feed_only and not self._open
        match result:
            case results.RobotsFetched() if articles_only:
                return [], False
            case results.FeedFetched(articles=articles) if lease.news:
                news = lease.news
                found_news = [
                    NewUrl(url, UrlKind.PAGE, 1, news=news._replace(at=at))
                    for url, at in articles.items()
                ]
                return found_news, True
            case results.RobotsFetched():
                listed = [normal for item in result.sitemaps if (normal := normalize(item))]
                hostname = lease.origin.hostname
                sitemaps = {url for url in listed if origin_of(url).hostname == hostname}
                sitemaps = sitemaps or {f"{lease.origin}/sitemap.xml"}
                return [NewUrl(url, UrlKind.SITEMAP) for url in sitemaps], self._open
            case results.SitemapFetched(sitemap=sitemap):
                pages = [NewUrl(url, UrlKind.PAGE, 1, at) for url, at in sitemap.pages.items()]
                nested = [NewUrl(url, UrlKind.SITEMAP, depth) for url in sitemap.sitemaps]
                return pages + (nested if depth <= MAX_SITEMAP_DEPTH else []), self._open
            case results.PageFetched(page=page):
                found = {
                    url: NewUrl(url, UrlKind.PAGE, depth)
                    for url in page.links
                    if depth <= self._max_depth and not articles_only
                }
                if page.canonical and page.canonical != lease.url:
                    found[page.canonical] = NewUrl(
                        page.canonical, UrlKind.PAGE, lease.depth, news=lease.news
                    )
                return list(found.values()), self._open
            case results.Redirected(target=target) if target and target != lease.url:
                # A seed may lead to its real host, as example.com does to www.example.com.
                seeded = lease.depth == 0 and lease.kind is UrlKind.PAGE
                # Each hop adds depth, so an endless chain of new URLs stops at the limit.
                if depth > self._max_depth:
                    return [], False
                trusted = seeded or lease.news is not None
                return [NewUrl(target, lease.kind, depth, news=lease.news)], self._open or trusted
            case _:
                return [], False

    async def _insert_urls(
        self, session: AsyncSession, urls: list[NewUrl], hosts: Mapping[Origin, "_HostRow"]
    ) -> tuple[dict[str, int], int]:
        """Insert URLs of known hosts, within the limit per host.

        Returns the id of every one, and how many were new.

        The hosts are locked, so nobody else adds URLs to them at the same time.
        """
        ids: dict[str, int] = {}
        added = 0
        for start in range(0, len(urls), _BATCH):
            batch = [new for new in urls[start : start + _BATCH] if origin_of(new.url) in hosts]
            known = await _ids(session, [new.url for new in batch])
            ids |= known
            await self._recrawl_changed(session, [new for new in batch if new.url in known])
            await _mark_news(session, [new for new in batch if new.url in known])

            fresh: list[tuple[int, NewUrl]] = []
            for new in batch:
                host = hosts[origin_of(new.url)]
                if new.url in known or (host.feed_only and not new.news and not self._open):
                    continue
                if new.news or host.url_count < self._max_urls:
                    host.url_count += 1
                    fresh.append((host.id, new))
            if not fresh:
                continue
            added += len(fresh)
            news = [new.news or _NO_NEWS for _, new in fresh]
            rows = await session.execute(
                text("""
                    INSERT INTO urls (host_id, url, kind, depth, news_at, country, section, sport,
                                      urgent, crawl_interval_seconds)
                    SELECT *, country IS NOT NULL,
                        CASE kind WHEN 'feed' THEN CAST(:feed_interval AS int)
                                  ELSE CAST(:interval AS int) END
                    FROM unnest(CAST(:hosts AS bigint[]), CAST(:urls AS text[]),
                                CAST(:kinds AS text[]), CAST(:depths AS smallint[]),
                                CAST(:times AS timestamptz[]), CAST(:countries AS text[]),
                                CAST(:sections AS text[]), CAST(:sports AS text[]))
                         new(host_id, url, kind, depth, news_at, country, section, sport)
                    RETURNING url, id
                """),
                {
                    "hosts": [host_id for host_id, _ in fresh],
                    "urls": [new.url for _, new in fresh],
                    "kinds": [new.kind.value for _, new in fresh],
                    "depths": [new.depth for _, new in fresh],
                    "times": [item.at for item in news],
                    "countries": [item.country or None for item in news],
                    "sections": [item.section or None for item in news],
                    "sports": [item.sport for item in news],
                    "feed_interval": MIN_FEED_INTERVAL_SECONDS,
                    "interval": 7 * DAY,
                },
            )
            ids |= {row.url: row.id for row in rows}
            counts = {host_id: 0 for host_id, _ in fresh}
            for host_id, _ in fresh:
                counts[host_id] += 1
            await session.execute(
                text("""
                    UPDATE hosts h SET url_count = h.url_count + added.count
                    FROM unnest(CAST(:hosts AS bigint[]), CAST(:counts AS int[])) added(id, count)
                    WHERE h.id = added.id
                """),
                {"hosts": list(counts), "counts": list(counts.values())},
            )
        return ids, added

    async def _recrawl_changed(self, session: AsyncSession, urls: list[NewUrl]) -> None:
        """Bring pages forward that a sitemap reports as changed since our last visit."""
        dated = [new for new in urls if new.changed_at]
        if dated:
            await session.execute(
                text("""
                    UPDATE urls u SET next_crawl_at = now()
                    FROM unnest(CAST(:urls AS text[]), CAST(:dates AS timestamptz[])) s(url, at)
                    WHERE u.url = s.url AND u.state = 'queued' AND u.next_crawl_at > now()
                      AND u.last_crawled_at < s.at
                """),
                {"urls": [new.url for new in dated], "dates": [new.changed_at for new in dated]},
            )

    async def _store(
        self,
        session: AsyncSession,
        lease: Lease,
        result: results.Result,
        ids: dict[str, int],
        added: int,
    ) -> None:
        match result:
            case results.RobotsFetched():
                await self._store_robots(session, lease, result)
                await _release(session, lease)
            case results.RobotsUnavailable(retry_after_seconds=wait):
                await self._back_off(session, lease, wait)
                await _release(session, lease)
            case results.HostBlocked():
                await session.execute(
                    text("UPDATE hosts SET blocked = true WHERE id = :id"), {"id": lease.host_id}
                )
                await _remove_document(session, lease)
                await _release(session, lease)
            case results.Disallowed():
                # Nothing was requested, so the host is free at once.
                await self._free_host(session, lease, delay=False)
                await _remove_document(session, lease)
                await _release(session, lease, state="excluded")
            case results.Failed():
                await self._store_failure(session, lease, result)
            case results.PageFetched(page=page, etag=etag, last_modified=modified):
                changed = await _save_page(session, lease, result, ids)
                if lease.feed_only:  # its links were not added, but some may be known
                    ids = ids | await _ids(session, list(page.links))
                await _replace_links(
                    session, lease, {ids[u]: t for u, t in page.links.items() if u in ids}
                )
                await self._free_host(session, lease)
                await _schedule(session, lease, 200, changed, etag, modified)
            case results.SitemapFetched(sitemap=sitemap, etag=etag, last_modified=modified):
                await self._free_host(session, lease)
                await _schedule(session, lease, 200, bool(sitemap.pages), etag, modified)
            case results.FeedFetched(etag=etag, last_modified=modified):
                await self._free_host(session, lease)
                await _schedule(session, lease, 200, added > 0, etag, modified)
            case results.NotModified():
                await self._free_host(session, lease)
                await _schedule(session, lease, 304, False, lease.etag, lease.last_modified)
            case results.Redirected(status=status, target=target):
                await _remove_document(session, lease)
                target_id = ids.get(target or "")
                # The redirect becomes a link, so that authority flows to the new address.
                await _replace_links(session, lease, {target_id: ""} if target_id else {})
                await self._free_host(session, lease)
                await _schedule(session, lease, status, False)
            case results.Unusable(status=status):
                await _remove_document(session, lease)
                await _replace_links(session, lease, {})
                await self._free_host(session, lease)
                await _schedule(session, lease, status, False)

    async def _store_robots(
        self, session: AsyncSession, lease: Lease, result: results.RobotsFetched
    ) -> None:
        delay = max(self._delay, result.delay_seconds or 0)
        await session.execute(
            text("""
                WITH before AS (SELECT id, robots_txt FROM hosts WHERE id = :id),
                requeued AS (
                    UPDATE urls u SET state = 'queued', next_crawl_at = now()
                    FROM before WHERE u.host_id = before.id AND u.state = 'excluded'
                      AND before.robots_txt IS DISTINCT FROM :text
                )
                UPDATE hosts SET robots_txt = :text, robots_status = :status,
                    robots_fetched_at = now(), crawl_delay_ms = :delay_ms, failures = 0,
                    next_fetch_at = clock_timestamp() + make_interval(secs => :delay)
                WHERE id = :id
            """),
            {
                "id": lease.host_id,
                "text": result.text.replace("\0", ""),
                "status": result.status,
                "delay_ms": round(delay * 1000),
                "delay": delay,
            },
        )

    async def _store_failure(
        self, session: AsyncSession, lease: Lease, result: results.Failed
    ) -> None:
        if result.host_problem:
            await self._back_off(session, lease, result.retry_after_seconds)
        else:
            await self._free_host(session, lease)
        if lease.attempts + 1 >= MAX_ATTEMPTS:
            await _remove_document(session, lease)
        await session.execute(
            text("""
                UPDATE urls SET attempts = attempts + 1, last_status = :status,
                    lease_expires_at = NULL,
                    state = CASE WHEN attempts + 1 >= :max AND kind <> 'feed' THEN 'failed'
                                 ELSE 'queued' END,
                    next_crawl_at = now() + make_interval(secs => :wait)
                WHERE id = :id
            """),
            {
                "id": lease.url_id,
                "status": result.status,
                "max": MAX_ATTEMPTS,
                "wait": min(60.0 * 4 ** min(lease.attempts, 10), MAX_BACKOFF_SECONDS),
            },
        )

    async def _free_host(self, session: AsyncSession, lease: Lease, *, delay: bool = True) -> None:
        """Let the host be leased again after its crawl delay."""
        await session.execute(
            text("""
                UPDATE hosts SET failures = CASE WHEN :delay THEN 0 ELSE failures END,
                    next_fetch_at = clock_timestamp() + CASE WHEN :delay
                    THEN make_interval(secs => greatest(coalesce(crawl_delay_ms, 0) / 1000.0,
                                                        :minimum))
                    ELSE interval '0' END
                WHERE id = :id
            """),
            {"id": lease.host_id, "minimum": self._delay, "delay": delay},
        )

    async def _back_off(self, session: AsyncSession, lease: Lease, wait: float | None) -> None:
        """Leave a struggling host alone: as long as it asks, or longer after each failure."""
        await session.execute(
            text("""
                UPDATE hosts SET failures = failures + 1,
                    next_fetch_at = clock_timestamp() + make_interval(secs => least(:max, greatest(
                        coalesce(:wait, 60 * 2 ^ least(failures, 20)),
                        coalesce(crawl_delay_ms, 0) / 1000.0, :minimum)))
                WHERE id = :id
            """),
            {
                "id": lease.host_id,
                "wait": wait,
                "max": float(MAX_BACKOFF_SECONDS),
                "minimum": self._delay,
            },
        )


@dataclass(slots=True)
class _HostRow:
    id: int
    url_count: int
    feed_only: bool


_NO_NEWS = News("", "")


def _origin_arrays(origins: Iterable[Origin]) -> dict[str, list[Any]]:
    ordered = sorted(origins, key=lambda origin: (origin.scheme, origin.hostname, origin.port))
    return {
        "schemes": [origin.scheme for origin in ordered],
        "hostnames": [origin.hostname for origin in ordered],
        "ports": [origin.port for origin in ordered],
    }


async def _add_hosts(
    session: AsyncSession, origins: set[Origin], *, feed_only: bool = False
) -> None:
    await session.execute(
        text("""
            INSERT INTO hosts (scheme, hostname, port, feed_only)
            SELECT *, :feed_only FROM unnest(CAST(:schemes AS text[]), CAST(:hostnames AS text[]),
                                 CAST(:ports AS int[]))
            ON CONFLICT DO NOTHING
        """),
        {"feed_only": feed_only, **_origin_arrays(origins)},
    )


async def _lock_hosts(
    session: AsyncSession, origins: set[Origin], lease: Lease | None = None
) -> dict[Origin, _HostRow]:
    """Lock hosts in id order, and return the ones that were asked for and exist."""
    rows = await session.execute(
        text("""
            SELECT id, scheme, hostname, port, url_count, feed_only FROM hosts
            WHERE id = :own OR (scheme, hostname, port) IN (
                SELECT * FROM unnest(CAST(:schemes AS text[]), CAST(:hostnames AS text[]),
                                     CAST(:ports AS int[])))
            ORDER BY id FOR NO KEY UPDATE
        """),
        {"own": lease.host_id if lease else 0, **_origin_arrays(origins)},
    )
    return {
        Origin(row.scheme, row.hostname, row.port): _HostRow(row.id, row.url_count, row.feed_only)
        for row in rows
    }


async def _ids(session: AsyncSession, urls: list[str]) -> dict[str, int]:
    rows = await session.execute(
        text("SELECT url, id FROM urls WHERE url = ANY(CAST(:urls AS text[]))"), {"urls": urls}
    )
    return {row.url: row.id for row in rows}


async def _turn_into_feeds(session: AsyncSession, feeds: list[NewUrl]) -> int:
    """Convert known pages to feeds. Sites link to their feeds, so the crawler finds some first.

    This also ends a lease on such a page: its result would be that of a page.
    """
    listed = [(new.url, new.news) for new in feeds if new.news]
    changed = await session.scalars(
        text("""
            UPDATE urls u SET kind = 'feed', country = f.country, section = f.section,
                sport = f.sport, news_at = NULL, urgent = true, state = 'queued',
                lease_expires_at = NULL, attempts = 0, etag = NULL, last_modified = NULL,
                next_crawl_at = now(), last_crawled_at = NULL, last_status = NULL,
                crawl_interval_seconds = :interval
            FROM unnest(CAST(:urls AS text[]), CAST(:countries AS text[]),
                        CAST(:sections AS text[]), CAST(:sports AS text[]))
                 f(url, country, section, sport)
            WHERE u.url = f.url AND u.kind <> 'feed'
            RETURNING u.id
        """),
        {
            "urls": [url for url, _ in listed],
            "countries": [news.country for _, news in listed],
            "sections": [news.section for _, news in listed],
            "sports": [news.sport for _, news in listed],
            "interval": MIN_FEED_INTERVAL_SECONDS,
        },
    )
    ids = list(changed)
    await session.execute(
        text("""
            UPDATE documents SET removed_at = now(), updated_at = now(), version = version + 1
            WHERE url_id = ANY(CAST(:ids AS bigint[])) AND removed_at IS NULL
        """),
        {"ids": ids},
    )
    return len(ids)


async def _mark_news(session: AsyncSession, urls: list[NewUrl]) -> None:
    """Tell known pages that a feed lists them, or that a more specific feed does."""
    listed = [(new.url, new.news) for new in urls if new.news and new.kind is UrlKind.PAGE]
    if not listed:
        return
    await session.execute(
        text("""
            WITH marked AS (
                UPDATE urls u SET
                    news_at = coalesce(u.news_at, s.at), country = coalesce(u.country, s.country),
                    section = CASE WHEN coalesce(u.section, 'news') = 'news' THEN s.section
                                   ELSE u.section END,
                    sport = coalesce(u.sport, s.sport),
                    urgent = u.last_crawled_at IS NULL
                FROM unnest(CAST(:urls AS text[]), CAST(:times AS timestamptz[]),
                            CAST(:countries AS text[]), CAST(:sections AS text[]),
                            CAST(:sports AS text[])) s(url, at, country, section, sport)
                WHERE u.url = s.url AND u.kind = 'page' AND (
                    u.news_at IS NULL OR (u.section = 'news' AND s.section <> 'news')
                    OR (u.sport IS NULL AND s.sport IS NOT NULL))
                RETURNING u.id
            )
            UPDATE documents d SET version = version + 1, updated_at = now()
            FROM marked WHERE d.url_id = marked.id AND d.removed_at IS NULL
        """),
        {
            "urls": [url for url, _ in listed],
            "times": [news.at for _, news in listed],
            "countries": [news.country for _, news in listed],
            "sections": [news.section for _, news in listed],
            "sports": [news.sport for _, news in listed],
        },
    )


async def _release(session: AsyncSession, lease: Lease, state: str = "queued") -> None:
    await session.execute(
        text("UPDATE urls SET state = :state, lease_expires_at = NULL WHERE id = :id"),
        {"id": lease.url_id, "state": state},
    )


async def _schedule(
    session: AsyncSession,
    lease: Lease,
    status: int,
    changed: bool,
    etag: str | None = None,
    last_modified: str | None = None,
) -> None:
    """Queue the next visit: sooner for pages that change, later for pages that do not."""
    feed = lease.kind is UrlKind.FEED
    await session.execute(
        text("""
            WITH next AS (
                SELECT CASE
                    WHEN last_crawled_at IS NULL THEN crawl_interval_seconds
                    WHEN :changed THEN greatest(crawl_interval_seconds / 2, :min)
                    ELSE least(crawl_interval_seconds * 3 / 2, :max) END AS seconds
                FROM urls WHERE id = :id
            )
            UPDATE urls SET state = 'queued', lease_expires_at = NULL, attempts = 0,
                last_status = :status, last_crawled_at = now(), etag = :etag,
                last_modified = :last_modified, crawl_interval_seconds = next.seconds,
                urgent = (kind = 'feed'),  -- an article is urgent only once
                next_crawl_at = now() + make_interval(secs => next.seconds)
            FROM next WHERE id = :id
        """),
        {
            "id": lease.url_id,
            "status": status,
            "changed": changed,
            "etag": etag,
            "last_modified": last_modified,
            "min": MIN_FEED_INTERVAL_SECONDS if feed else MIN_INTERVAL_SECONDS,
            "max": MAX_FEED_INTERVAL_SECONDS if feed else MAX_INTERVAL_SECONDS,
        },
    )


async def _save_page(
    session: AsyncSession, lease: Lease, result: results.PageFetched, ids: dict[str, int]
) -> bool:
    document: Document | None = result.page.document
    if document is None:
        await _remove_document(session, lease)
        return False
    saved = await session.scalar(
        _SAVE_DOCUMENT,
        {
            "url_id": lease.url_id,
            "canonical_url_id": ids.get(result.page.canonical or ""),
            "title": document.title,
            "description": document.description,
            "content": document.content,
            "language": document.language,
            "published_at": document.published_at,
            "content_hash": document.content_hash,
            "minhash": document.minhash,
            "images": json.dumps(document.images),
        },
    )
    return saved is not None


async def _remove_document(session: AsyncSession, lease: Lease) -> None:
    await session.execute(
        text("""
            UPDATE documents SET removed_at = now(), updated_at = now(), version = version + 1
            WHERE url_id = :id AND removed_at IS NULL
        """),
        {"id": lease.url_id},
    )


async def _replace_links(session: AsyncSession, lease: Lease, targets: dict[int, str]) -> None:
    await session.execute(text("DELETE FROM links WHERE source_url_id = :id"), {"id": lease.url_id})
    targets.pop(lease.url_id, None)
    if targets:
        await session.execute(
            text("""
                INSERT INTO links (source_url_id, target_url_id, anchor_text)
                SELECT :id, * FROM unnest(CAST(:targets AS bigint[]), CAST(:texts AS text[]))
            """),
            {"id": lease.url_id, "targets": list(targets), "texts": list(targets.values())},
        )
