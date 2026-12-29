"""URL normalization: one spelling per page, so that a page is crawled once."""

import re
from collections import Counter
from dataclasses import dataclass
from urllib.parse import quote, unquote_to_bytes, urljoin, urlsplit

import idna

MAX_URL_BYTES = 2048
MAX_REPEATED_SEGMENTS = 3
DEFAULT_PORTS = {"http": 80, "https": 443}

# Parameters that identify a visit or a campaign, never a different page.
_TRACKING = re.compile(
    r"utm_[a-z_]+|gclid|dclid|gbraid|wbraid|fbclid|msclkid|yclid|twclid|mc_[ce]id|_hs(enc|mi)",
    re.IGNORECASE,
)
_HOSTNAME = re.compile(r"(?=.{4,253}$)([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z][a-z0-9-]*")
_ESCAPE = re.compile(r"%([0-9A-Fa-f]{2})")
_STRIPPED = re.compile(r"[\t\n\r]")
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


@dataclass(frozen=True, slots=True)
class Origin:
    scheme: str
    hostname: str
    port: int

    def __str__(self) -> str:
        port = "" if self.port == DEFAULT_PORTS[self.scheme] else f":{self.port}"
        return f"{self.scheme}://{self.hostname}{port}"


def origin_of(normalized_url: str) -> Origin:
    """The origin of a URL that ``normalize`` returned."""
    parts = urlsplit(normalized_url)
    return Origin(
        parts.scheme, parts.hostname or "", parts.port or DEFAULT_PORTS.get(parts.scheme, 0)
    )


def normalize(url: str, base: str | None = None) -> str | None:
    """Return the normal form of a crawlable URL, or None if we should not crawl it.

    Rejects other schemes, embedded credentials, IP addresses, single-label names and URLs that
    look like the product of an endless link loop. The result is ASCII.
    """
    url = _STRIPPED.sub("", url.strip())
    try:
        parts = urlsplit(urljoin(base, url) if base else url)
        hostname, port = _hostname(parts.hostname), parts.port
    except (ValueError, UnicodeError):
        return None
    scheme = parts.scheme.lower()
    if hostname is None or scheme not in DEFAULT_PORTS or port == 0 or "@" in parts.netloc:
        return None

    path = _remove_dot_segments(_escape(parts.path, "/:@!$&'()*+,;=")) or "/"
    segments = Counter(segment for segment in path.split("/") if segment)
    if segments and max(segments.values()) > MAX_REPEATED_SEGMENTS:
        return None

    origin = Origin(scheme, hostname, port or DEFAULT_PORTS[scheme])
    # Parameter order is kept: some servers give it a meaning.
    query = "&".join(
        _escape(pair, "/:@!$'()*+,;=?")
        for pair in parts.query.split("&")
        if pair and not _TRACKING.fullmatch(pair.partition("=")[0])
    )
    result = f"{origin}{path}{'?' if query else ''}{query}"
    return result if len(result) <= MAX_URL_BYTES else None


def _hostname(raw: str | None) -> str | None:
    name = (raw or "").rstrip(".").lower()
    if not name.isascii():
        name = idna.encode(name, uts46=True).decode()
    # The last label must start with a letter, which excludes every spelling of an IPv4 address.
    return name if _HOSTNAME.fullmatch(name) else None


def _escape(text: str, safe: str) -> str:
    """Escape what must be escaped, unescape what need not be, and use upper-case hex."""

    def tidy(match: re.Match[str]) -> str:
        char = unquote_to_bytes(match[0]).decode("latin-1")
        return char if char in _UNRESERVED else match[0].upper()

    text = re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", text)
    return quote(_ESCAPE.sub(tidy, text), safe=safe + "%", errors="replace")


def _remove_dot_segments(path: str) -> str:
    output: list[str] = []
    segments = path.split("/")
    for segment in segments:
        if segment == "..":
            if len(output) > 1:
                output.pop()
        elif segment != ".":
            output.append(segment)
    if segments[-1] in (".", ".."):
        output.append("")
    return "/".join(output)
