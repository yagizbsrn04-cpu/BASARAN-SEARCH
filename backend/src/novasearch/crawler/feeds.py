"""RSS and Atom parsing. Only links and dates are taken: the text comes from the article itself."""

import html
import re
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from io import BytesIO
from xml.etree.ElementTree import ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import iterparse

from novasearch.crawler.extract import parse_date
from novasearch.crawler.urls import normalize

MAX_ARTICLES = 200
MAX_AGE = timedelta(days=30)
_ENTITY = re.compile(rb"&([A-Za-z][A-Za-z0-9]*);")
_XML_ENTITIES = (b"amp", b"lt", b"gt", b"quot", b"apos")
_DATE_TAGS = ("pubDate", "published", "date", "updated")


class FeedError(Exception):
    """The file is not a usable feed."""


def parse_feed(body: bytes, url: str) -> dict[str, datetime]:
    """Return the recent articles of a feed with their time of publication."""
    now = datetime.now(UTC)
    articles: dict[str, datetime] = {}
    link, guid, dates = "", "", dict[str, str]()
    is_feed = False
    try:
        for event, element in iterparse(BytesIO(_known_entities(body)), ("start", "end")):
            tag = element.tag.rpartition("}")[2]
            if event == "start":
                is_feed = is_feed or tag in ("rss", "RDF", "feed")
                if tag in ("item", "entry"):
                    link, guid, dates = "", "", {}
                continue
            text = (element.text or "").strip()
            if tag == "link" and element.get("rel", "alternate") == "alternate":
                link = link or text or element.get("href", "")
            elif tag == "guid" and element.get("isPermaLink") != "false":
                guid = text
            elif tag in _DATE_TAGS:
                dates[tag] = text
            elif tag in ("item", "entry"):
                at = _published(dates, now)
                address = link or guid
                target = normalize(address, url) if address else None
                if target and at > now - MAX_AGE:
                    articles.setdefault(target, at)
                element.clear()
                if len(articles) >= MAX_ARTICLES:
                    break
    except (ParseError, DefusedXmlException, ValueError, LookupError) as error:
        raise FeedError(type(error).__name__) from error
    if not is_feed:
        raise FeedError("not a feed")
    return articles


def _published(dates: dict[str, str], now: datetime) -> datetime:
    """The first date that can be read. Never in the future, or it would stay on top."""
    for tag in _DATE_TAGS:
        value = dates.get(tag, "")
        parsed = parse_date(value)
        if parsed is None and value:
            try:
                parsed = parsedate_to_datetime(value)
                parsed = (parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)).astimezone(UTC)
            except (ValueError, OverflowError):
                continue
        if parsed:
            return min(parsed, now)
    return now


def _known_entities(body: bytes) -> bytes:
    """Replace HTML entities such as &nbsp;, which XML does not know and many feeds contain."""

    def replace(match: re.Match[bytes]) -> bytes:
        if match[1] in _XML_ENTITIES:
            return match[0]
        text = html.unescape(match[0].decode("ascii"))
        return "".join(f"&#{ord(char)};" for char in text).encode() if len(text) < 3 else b""

    return _ENTITY.sub(replace, body)
