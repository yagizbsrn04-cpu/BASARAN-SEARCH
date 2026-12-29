"""Turn an HTML response into text, metadata and links."""

import codecs
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from novasearch.crawler.fingerprint import content_hash, minhash_bands
from novasearch.crawler.robots import USER_AGENT_TOKEN
from novasearch.crawler.urls import normalize

MAX_LINKS = 2_000
MAX_ANCHORS = 10_000  # examined per page, repeated targets included
MAX_TEXT_CHARS = 500_000
MIN_MAIN_CHARS = 200
MAX_IMAGES = 20
MAX_IMAGE_TAGS = 500  # examined per page
MIN_IMAGE_PIXELS = 150  # smaller ones are mostly icons

_META_CHARSET = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([\w.:-]+)", re.IGNORECASE)
_BOMS = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF16_LE, "utf-16-le"), (b"\xfe\xff", "utf-16-be"))
# Browsers read these labels as their Windows supersets, and pages depend on it.
_CHARSET_ALIASES = {
    "iso-8859-1": "cp1252",
    "latin-1": "cp1252",
    "latin1": "cp1252",
    "us-ascii": "cp1252",
    "ascii": "cp1252",
    "iso-8859-9": "cp1254",
}
_NOISE = "script,style,noscript,template,svg,iframe,form,nav,aside,footer,dialog,[hidden]"
_BLOCKS = (
    "address,article,blockquote,br,dd,div,dl,dt,figcaption,figure,h1,h2,h3,h4,h5,h6,header,hr,li,"
    "main,ol,p,pre,section,table,td,th,tr,ul"
)
_NOT_PICTURE = re.compile(
    r"(?<![a-z])(logo|icon|sprite|avatar|placeholder|spacer|blank|pixel)s?(?![a-z])|\.(svg|gif)$",
    re.IGNORECASE,
)
_SRCSET = re.compile(r"(\S+)\s+(\d{2,5})w")
_UNFOLLOWED = frozenset({"nofollow", "ugc", "sponsored"})
_DATE_META = (
    'meta[property="article:published_time"]',
    'meta[itemprop="datePublished"]',
    'meta[name="date"]',
)


@dataclass(frozen=True, slots=True)
class Document:
    title: str
    description: str
    content: str
    language: str | None
    published_at: datetime | None
    content_hash: bytes
    minhash: list[int]
    images: list[dict[str, Any]] = field(default_factory=list)  # url, text, width, height


@dataclass(frozen=True, slots=True)
class Extracted:
    document: Document | None  # None if the page asks not to be indexed
    canonical: str | None
    links: dict[str, str] = field(default_factory=dict)  # normalized URL to anchor text


def decode(body: bytes, header_charset: str | None) -> str:
    """Decode HTML: byte order mark, then HTTP header, then <meta>, then UTF-8, then cp1252."""
    for bom, encoding in _BOMS:
        if body.startswith(bom):
            return body[len(bom) :].decode(encoding, "replace")
    declared = _META_CHARSET.search(body[:2048])
    for label in (header_charset, declared[1].decode("ascii", "ignore") if declared else None):
        if label:
            name = label.strip().lower()
            try:
                return body.decode(_CHARSET_ALIASES.get(name, name), "replace")
            except (LookupError, ValueError):
                continue  # an unknown label, or a codec that is not a text encoding
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp1252", "replace")


def parse_page(body: bytes, charset: str | None, url: str, robots_header: str) -> Extracted:
    """Decode and extract a response. Untrusted pages must go through the sandbox."""
    return extract(decode(body, charset), url, robots_header)


def extract(html: str, url: str, robots_header: str = "") -> Extracted:
    """Extract one page. Links are found before navigation is removed from the text."""
    tree = LexborHTMLParser(html)
    directives = _robots_directives(tree, robots_header)
    base = _attribute(tree, "base[href]", "href")
    base = (normalize(base, url) if base else None) or url
    canonical_href = _attribute(tree, 'link[rel~="canonical"][href]', "href")

    links = {} if directives & {"nofollow", "none"} else _links(tree, base, url)
    document = None
    if not directives & {"noindex", "none"}:
        title = (
            _node_text(tree.css_first("head title"))
            or _attribute(tree, 'meta[property="og:title"]', "content")
            or _node_text(tree.css_first("h1"))
        )
        language = _attribute(tree, "html[lang]", "lang").partition("-")[0].lower()
        description = _attribute(tree, 'meta[name="description" i]', "content") or _attribute(
            tree, 'meta[property="og:description"]', "content"
        )
        published_at = _published_at(tree)
        preview = _attribute(tree, 'meta[property="og:image"]', "content")
        content = _main_text(tree)  # removes navigation, so that images of it are left out
        document = Document(
            title=title[:500],
            description=description[:2_000],
            language=language if re.fullmatch("[a-z]{2,3}", language) else None,
            published_at=published_at,
            content=content,
            content_hash=content_hash(content),
            minhash=minhash_bands(content),
            images=_images(tree, base, preview, title),
        )
    return Extracted(document, normalize(canonical_href, base) if canonical_href else None, links)


def _clean(text: str) -> str:
    # PostgreSQL text cannot hold NUL.
    return " ".join(text.replace("\0", " ").split())


def _node_text(node: LexborNode | None) -> str:
    return _clean(node.text(deep=True)) if node else ""


def _attribute(tree: LexborHTMLParser, selector: str, name: str) -> str:
    node = tree.css_first(selector)
    return _clean(node.attributes.get(name) or "") if node else ""


def _robots_directives(tree: LexborHTMLParser, header: str) -> set[str]:
    values = []
    for node in tree.css("meta[name][content]"):
        name = (node.attributes.get("name") or "").strip().lower()
        if name in ("robots", USER_AGENT_TOKEN.lower()):
            values.append(node.attributes.get("content") or "")
    # X-Robots-Tag may address one crawler: "googlebot: noindex". Skip what is not for us.
    applies = True
    for part in header.split(","):
        agent, colon, rule = part.partition(":")
        if colon and agent.strip().lower() not in ("max-snippet", "unavailable_after"):
            applies = agent.strip().lower() == USER_AGENT_TOKEN.lower()
            part = rule
        if applies:
            values.append(part)
    return {word.strip().lower() for value in values for word in value.split(",")}


def _links(tree: LexborHTMLParser, base: str, own_url: str) -> dict[str, str]:
    links: dict[str, str] = {}
    for node in tree.css("a[href]")[:MAX_ANCHORS]:
        attributes = node.attributes
        if _UNFOLLOWED & set((attributes.get("rel") or "").lower().split()):
            continue
        target = normalize(attributes.get("href") or "", base)
        if target is None or target == own_url:
            continue
        text = _node_text(node)[:300]
        # Many pages link an image and a text to the same place. Keep the text.
        if target not in links and len(links) >= MAX_LINKS:
            break
        links[target] = links.get(target) or text
    return links


def _images(tree: LexborHTMLParser, base: str, preview: str, title: str) -> list[dict[str, Any]]:
    """Images that the page describes. Its preview image stands for the subject of the page."""
    images: dict[str, dict[str, Any]] = {}
    if title and (url := _image_url(preview, base)):
        images[url] = {"url": url, "text": title[:300]}
    for node in tree.css("img")[:MAX_IMAGE_TAGS]:
        if len(images) >= MAX_IMAGES:
            break
        attributes = node.attributes
        size = {
            name: int(value)
            for name in ("width", "height")
            if (value := (attributes.get(name) or "").removesuffix("px"))
            and re.fullmatch("[0-9]{1,5}", value)
        }
        if any(pixels < MIN_IMAGE_PIXELS for pixels in size.values()):
            continue
        words = [_clean(attributes.get("alt") or ""), _caption(node)]
        text = " ".join(dict.fromkeys(word for word in words if word))[:300]
        # Pages that load images late keep the address in another attribute.
        versions = attributes.get("srcset") or attributes.get("data-srcset") or ""
        widths = [(int(width), url) for url, width in _SRCSET.findall(versions[:10_000])]
        fitting = [version for version in widths if version[0] <= 1_280]
        source = max(fitting)[1] if fitting else None
        url = _image_url(source or attributes.get("data-src") or attributes.get("src") or "", base)
        if text and url and url not in images:
            images[url] = {"url": url, "text": text, **(size if len(size) == 2 else {})}
    return list(images.values())


def _caption(node: LexborNode) -> str:
    parent = node.parent
    for _ in range(4):
        if parent is None:
            break
        if parent.tag == "figure":
            return _node_text(parent.css_first("figcaption"))
        parent = parent.parent
    return ""


def _image_url(source: str, base: str) -> str | None:
    """Browsers refuse images without encryption on an encrypted page, so only https counts."""
    try:
        url = urljoin(base, _clean(source)) if source.strip() else ""
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme != "https" or not parts.hostname or len(url) > 2_000:
        return None
    return None if _NOT_PICTURE.search(parts.path) else url


def _main_text(tree: LexborHTMLParser) -> str:
    for node in tree.css(_NOISE):
        node.decompose()
    for node in tree.css(_BLOCKS):
        node.insert_before("\n")
        node.insert_after("\n")
    for selector in ("main", '[role="main"]', "article"):
        candidates = tree.css(selector)
        if len(candidates) == 1:
            text = _lines(candidates[0])
            if len(text) >= MIN_MAIN_CHARS:
                return text
    return _lines(tree.body) if tree.body else ""


def _lines(node: LexborNode) -> str:
    lines = (_clean(line) for line in node.text(deep=True).splitlines())
    return "\n".join(line for line in lines if line)[:MAX_TEXT_CHARS]


def _published_at(tree: LexborHTMLParser) -> datetime | None:
    candidates = [_attribute(tree, selector, "content") for selector in _DATE_META]
    for node in tree.css('script[type="application/ld+json"]'):
        try:
            candidates.extend(_json_dates(json.loads(node.text(deep=True))))
        except (ValueError, RecursionError):
            continue
    candidates.append(_attribute(tree, "article time[datetime]", "datetime"))
    for candidate in candidates:
        if parsed := parse_date(candidate):
            return parsed
    return None


def _json_dates(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        if isinstance(found := value.get("datePublished"), str):
            yield found
        for item in value.values():
            yield from _json_dates(item)
    elif isinstance(value, list):
        for item in value:
            yield from _json_dates(item)


def parse_date(text: str) -> datetime | None:
    """Parse an ISO 8601 date. Dates that no web page can have are treated as missing."""
    try:
        parsed = datetime.fromisoformat(text.strip())
        parsed = (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
    except (ValueError, OverflowError):
        return None
    tomorrow = datetime.now(UTC) + timedelta(days=1)
    return parsed if datetime(1990, 1, 1, tzinfo=UTC) <= parsed <= tomorrow else None
