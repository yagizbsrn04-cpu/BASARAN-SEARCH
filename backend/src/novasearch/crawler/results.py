"""What can come out of one lease. The worker produces these and the frontier stores them."""

from dataclasses import dataclass, field
from datetime import datetime

from novasearch.crawler.extract import Extracted
from novasearch.crawler.sitemaps import Sitemap


@dataclass(frozen=True, slots=True)
class RobotsFetched:
    """robots.txt was read. The leased URL goes back to the queue."""

    status: int
    text: str
    delay_seconds: float | None
    sitemaps: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class RobotsUnavailable:
    """No answer about robots.txt, so the host may not be crawled for now."""

    status: int | None
    retry_after_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class PageFetched:
    page: Extracted
    etag: str | None
    last_modified: str | None


@dataclass(frozen=True, slots=True)
class SitemapFetched:
    sitemap: Sitemap
    etag: str | None
    last_modified: str | None


@dataclass(frozen=True, slots=True)
class FeedFetched:
    articles: dict[str, datetime]  # normalized URL to time of publication
    etag: str | None
    last_modified: str | None


@dataclass(frozen=True, slots=True)
class NotModified:
    """The server confirmed that our copy is current."""


@dataclass(frozen=True, slots=True)
class Redirected:
    status: int
    target: str | None


@dataclass(frozen=True, slots=True)
class Unusable:
    """An answer that we respect and do not index: missing, forbidden, too large, not HTML."""

    status: int
    reason: str


@dataclass(frozen=True, slots=True)
class Failed:
    """A temporary problem. ``host_problem`` means that other URLs would fail as well."""

    status: int | None
    reason: str
    host_problem: bool
    retry_after_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class Disallowed:
    """robots.txt forbids this URL. It was not requested."""


@dataclass(frozen=True, slots=True)
class HostBlocked:
    """The host points at an address that is not public."""


type Result = (
    RobotsFetched
    | RobotsUnavailable
    | PageFetched
    | SitemapFetched
    | FeedFetched
    | NotModified
    | Redirected
    | Unusable
    | Failed
    | Disallowed
    | HostBlocked
)
