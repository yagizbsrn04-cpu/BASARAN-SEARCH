"""The OpenSearch index: analyzers, fields, and how a stored page becomes a document.

Every text exists in two forms:

* ``title``, ``description``, ``content``: words as written, lower-case, without accents. They
  match in any language, and match names and exact words.
* ``stemmed.<language>.title`` and so on: with that language's stemmer and stop words, so that
  "crawling" finds "crawl" and "kitaplar" finds "kitap". Only the page's language is filled.
"""

import hashlib
import json
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any, NamedTuple
from urllib.parse import unquote, urlsplit

from novasearch.indexing import language
from novasearch.news.topics import classify

_NOT_WORD = re.compile(r"[\W_]+")


class IndexedPage(NamedTuple):
    url_id: int
    version: int
    url: str
    hostname: str
    title: str
    description: str
    content: str
    language: str | None
    published_at: datetime | None
    last_crawled_at: datetime | None
    news_at: datetime | None = None
    country: str | None = None
    section: str | None = None
    sport: str | None = None
    images: Sequence[dict[str, Any]] = ()


def _text(analyzer: str, **options: Any) -> dict[str, Any]:
    return {"type": "text", "analyzer": analyzer, **options}


def _stemmed(analyzer: str) -> dict[str, Any]:
    fields = ("title", "description", "content")
    return {"properties": {name: _text(analyzer) for name in fields}}


SETTINGS: dict[str, Any] = {
    "index": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "refresh_interval": "5s",
        "similarity": {"default": {"type": "BM25", "k1": 1.2, "b": 0.75}},
    },
    "analysis": {
        "filter": {
            # Two forms of an accented word would count it twice, so keep the folded one only.
            "fold": {"type": "asciifolding", "preserve_original": False},
        },
        "analyzer": {
            "plain": {
                "type": "custom",
                "tokenizer": "standard",
                "filter": ["lowercase", "fold"],
            },
        },
    },
}

MAPPINGS: dict[str, Any] = {
    "dynamic": "strict",
    "properties": {
        "url": {"type": "keyword"},
        "host": {"type": "keyword"},
        "url_words": _text("plain"),
        "title": _text("plain"),
        "description": _text("plain"),
        # Offsets make highlighting of long pages fast.
        "content": _text("plain", index_options="offsets"),
        "stemmed": {
            "properties": {code: _stemmed(name) for code, name in language.ANALYZERS.items()}
        },
        "language": {"type": "keyword"},
        "published_at": {"type": "date"},
        "crawled_at": {"type": "date"},
        "word_count": {"type": "integer"},
        # For news only: these come from the feed that listed the article.
        "section": {"type": "keyword"},
        "country": {"type": "keyword"},
        "sport": {"type": "keyword"},
        "transfer": {"type": "boolean"},
        # Nested, so that every image is judged by its own words.
        "images": {
            "type": "nested",
            "properties": {
                "text": _text("plain"),
                "url": {"type": "keyword", "index": False, "doc_values": False},
                "width": {"type": "integer", "index": False},
                "height": {"type": "integer", "index": False},
            },
        },
    },
}

# Part of every index name: a changed schema gets a new index instead of a broken old one.
FINGERPRINT = hashlib.sha256(json.dumps([SETTINGS, MAPPINGS], sort_keys=True).encode()).hexdigest()[
    :8
]


def to_document(page: IndexedPage) -> dict[str, Any]:
    texts = {"title": page.title, "description": page.description, "content": page.content}
    code = language.choose(page.language, page.content)
    parts = urlsplit(page.url)
    words = _NOT_WORD.sub(" ", unquote(f"{page.hostname} {parts.path} {parts.query}")).strip()
    document: dict[str, Any] = {
        "url": page.url,
        "host": page.hostname,
        "url_words": words,
        "language": code,
        "published_at": page.published_at.isoformat() if page.published_at else None,
        "crawled_at": page.last_crawled_at.isoformat() if page.last_crawled_at else None,
        "word_count": len(page.content.split()),
        "images": list(page.images),
        **texts,
    }
    if page.news_at and page.country and page.section:
        topic = classify(page.section, page.sport, page.url, page.title)
        document |= {
            "published_at": page.news_at.isoformat(),
            "country": page.country,
            "section": topic.section,
            "sport": topic.sport,
            "transfer": topic.transfer,
        }
    if code in language.ANALYZERS:
        document["stemmed"] = {code: texts}
    return document
