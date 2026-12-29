"""Sitemap parsing. A sitemap is untrusted: it may be a compression or an entity bomb."""

import zlib
from dataclasses import dataclass, field
from datetime import datetime
from io import BytesIO
from xml.etree.ElementTree import ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import iterparse

from novasearch.crawler.extract import parse_date
from novasearch.crawler.urls import normalize, origin_of

MAX_SITEMAP_BYTES = 50 * 1024 * 1024  # limits of the sitemaps.org protocol
MAX_SITEMAP_URLS = 50_000


class SitemapError(Exception):
    """The file is not a usable sitemap."""


@dataclass(frozen=True, slots=True)
class Sitemap:
    pages: dict[str, datetime | None] = field(default_factory=dict)  # URL to last change
    sitemaps: list[str] = field(default_factory=list)


def parse_sitemap(body: bytes, url: str) -> Sitemap:
    """Parse a sitemap or sitemap index. Keeps only URLs on the sitemap's own hostname."""
    result = Sitemap()
    hostname = origin_of(url).hostname
    location, changed = "", ""
    try:
        for _, element in iterparse(BytesIO(_unzip(body)), forbid_dtd=True):
            tag = element.tag.rpartition("}")[2]
            if tag == "loc":
                location = element.text or ""
            elif tag == "lastmod":
                changed = element.text or ""
            elif tag in ("url", "sitemap"):
                target = normalize(location, url)
                if target and origin_of(target).hostname == hostname:
                    if tag == "url":
                        result.pages[target] = parse_date(changed)
                    else:
                        result.sitemaps.append(target)
                location, changed = "", ""
                element.clear()
                if len(result.pages) + len(result.sitemaps) >= MAX_SITEMAP_URLS:
                    break
    except (ParseError, DefusedXmlException, ValueError, LookupError) as error:
        raise SitemapError(type(error).__name__) from error
    return result


def _unzip(body: bytes) -> bytes:
    if not body.startswith(b"\x1f\x8b"):
        return body
    inflater = zlib.decompressobj(wbits=31)
    try:
        data = inflater.decompress(body, MAX_SITEMAP_BYTES)
    except zlib.error as error:
        raise SitemapError("bad gzip data") from error
    if inflater.unconsumed_tail:
        raise SitemapError("too large when unpacked")
    return data
