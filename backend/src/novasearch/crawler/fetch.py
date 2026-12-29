"""HTTP requests with limits on time, size and destination."""

import time
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from types import TracebackType
from typing import Self
from urllib.parse import urljoin

import aiohttp
from aiohttp.abc import AbstractResolver
from multidict import CIMultiDict, CIMultiDictProxy
from yarl import URL

from novasearch import __version__
from novasearch.crawler.network import Guard, guarded_connector
from novasearch.crawler.robots import MAX_ROBOTS_BYTES, USER_AGENT_TOKEN
from novasearch.crawler.urls import normalize

MAX_ROBOTS_REDIRECTS = 5
REDIRECTS = frozenset({301, 302, 303, 307, 308})


class FetchError(Exception):
    """No usable response: DNS, connection, TLS, protocol or time limit."""


class TooLargeError(Exception):
    """The body is over the limit."""


@dataclass(frozen=True, slots=True)
class Response:
    status: int
    headers: CIMultiDictProxy[str]
    body: bytes

    @property
    def content_type(self) -> str:
        return self.headers.get("Content-Type", "").partition(";")[0].strip().lower()

    @property
    def charset(self) -> str | None:
        for parameter in self.headers.get("Content-Type", "").split(";")[1:]:
            name, _, value = parameter.partition("=")
            if name.strip().lower() == "charset":
                return value.strip().strip("\"'") or None
        return None

    @property
    def retry_after_seconds(self) -> float | None:
        value = self.headers.get("Retry-After", "").strip()
        if value.isascii() and value.isdigit():
            return float(value[:9])
        try:
            return max(0.0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, OverflowError):
            return None


class Fetcher:
    """Sends requests that identify the crawler, keep no cookies and follow no redirects."""

    def __init__(
        self,
        *,
        contact: str,
        concurrency: int,
        timeout_seconds: float,
        guard: Guard | None = None,
        resolver: AbstractResolver | None = None,
    ) -> None:
        self._session = aiohttp.ClientSession(
            connector=guarded_connector(guard or Guard(), limit=concurrency, resolver=resolver),
            cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=timeout_seconds),
            headers={
                "User-Agent": f"Mozilla/5.0 (compatible; {USER_AGENT_TOKEN}/{__version__}; "
                f"+{contact})",
                "Accept-Encoding": "gzip, deflate",
            },
            max_field_size=32 * 1024,
            trust_env=False,  # a proxy would connect for us and bypass the guard
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        await self._session.close()

    async def get(
        self,
        url: str,
        *,
        max_bytes: int,
        accept: str = "*/*",
        etag: str | None = None,
        last_modified: str | None = None,
        truncate: bool = False,
    ) -> Response:
        headers = CIMultiDict({"Accept": accept})
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        try:
            # The URL is already normalized. Encoding it again would change it.
            async with self._session.get(
                URL(url, encoded=True), headers=headers, allow_redirects=False
            ) as response:
                body = b""
                if response.status == 200:
                    body = await _read(response, max_bytes, truncate=truncate)
                return Response(response.status, response.headers, body)
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError) as error:
            raise FetchError(type(error).__name__) from error

    async def get_robots(self, origin: str) -> Response:
        """Fetch robots.txt, following redirects as RFC 9309 asks. The guard checks each hop."""
        url: str | None = f"{origin}/robots.txt"
        for _ in range(MAX_ROBOTS_REDIRECTS + 1):
            if url is None:
                break
            response = await self.get(url, max_bytes=MAX_ROBOTS_BYTES, truncate=True)
            if response.status not in REDIRECTS:
                return response
            url = redirect_target(response, url)
        # RFC 9309 lets a crawler treat a broken redirect chain as a missing file.
        return Response(404, CIMultiDictProxy(CIMultiDict()), b"")


def redirect_target(response: Response, url: str) -> str | None:
    location = response.headers.get("Location")
    return normalize(urljoin(url, location)) if location else None


async def _read(response: aiohttp.ClientResponse, limit: int, *, truncate: bool) -> bytes:
    """Read the body. Counts bytes after decompression, so a compression bomb stops early."""
    body = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        body += chunk
        if len(body) > limit:
            if truncate:
                return bytes(body[:limit])
            raise TooLargeError
    return bytes(body)
