"""Free images from Wikipedia and Wikimedia Commons, for topics that our own index does not cover.

Wikipedia finds the subject in the language of the visitor, and Commons adds many more pictures.
A search still works without them: every problem here means fewer images, not an error.
"""

import asyncio
import contextlib
import hashlib
import html
import json
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import unquote, urlsplit

import aiohttp
import structlog
from redis.asyncio import Redis
from redis.exceptions import RedisError

from novasearch import __version__
from novasearch.search.engine import Image

THUMBNAIL_WIDTH = 500  # one of the few sizes that Wikimedia serves to other sites
ARTICLES = 10
FILES = 30
CACHE_SECONDS = 24 * 3600
TIMEOUT_SECONDS = 5
MAX_BYTES = 2 * 1024 * 1024
_IMAGE_HOST = "upload.wikimedia.org"
_COMMONS = "commons.wikimedia.org"
_TAG = re.compile(r"<[^>]*>")
# The words that Commons uses for its categories. It is a filter, not a guarantee.
_ADULT = re.compile(
    r"\b(nud(e|es|ity|ism)|naked|topless|sex(ual)? (acts?|positions?|toys?|intercourse)|porn\w*|"
    r"erotic\w*|genital\w*|penis\w*|vulva\w*|vagina\w*|masturbat\w*|ejaculat\w*|bdsm|fetish\w*)\b",
    re.IGNORECASE,
)

log = structlog.get_logger(__name__)


def open_session(contact: str | None) -> aiohttp.ClientSession:
    """Wikimedia asks every program to say who it is and how to reach its owner."""
    agent = f"BasaranSearch/{__version__}" + (f" ({contact})" if contact else "")
    return aiohttp.ClientSession(
        headers={"User-Agent": agent}, timeout=aiohttp.ClientTimeout(total=TIMEOUT_SECONDS)
    )


class Wikimedia:
    def __init__(self, session: aiohttp.ClientSession, redis: Redis) -> None:
        self._session = session
        self._redis = redis

    async def search(self, text: str, language: str, page: int) -> tuple[list[Image], list[Image]]:
        """Images of articles about the subject, and other files."""
        articles, files = await asyncio.gather(
            self._ask(f"{language}.wikipedia.org", _article_query(text, page)),
            self._ask(_COMMONS, _file_query(text, page)),
        )
        return parse_articles(articles, f"{language}.wikipedia.org"), parse_files(files)

    async def _ask(self, host: str, query: dict[str, str]) -> Any:
        identity = json.dumps([host, query], sort_keys=True).encode()
        key = f"nova:images:{hashlib.sha256(identity).hexdigest()}"
        try:
            if cached := await self._redis.get(key):
                return json.loads(cached)
        except RedisError:
            pass  # only slower
        try:
            async with self._session.get(
                f"https://{host}/w/api.php", params=query, allow_redirects=False
            ) as response:
                body = await response.content.read(MAX_BYTES)
                if response.status != 200:
                    raise ValueError(f"status {response.status}")
                while chunk := await response.content.read(MAX_BYTES):
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise ValueError("answer is too large")
            answer = json.loads(body)
            if "error" in answer:
                raise ValueError(str(answer["error"])[:200])
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError) as error:
            log.warning("image_source_failed", host=host, error=f"{type(error).__name__}: {error}")
            return None
        with contextlib.suppress(RedisError):
            await self._redis.set(key, body, ex=CACHE_SECONDS)
        return answer


_COMMON = {"action": "query", "format": "json", "formatversion": "2", "generator": "search"}


def _article_query(text: str, page: int) -> dict[str, str]:
    return _COMMON | {
        "gsrsearch": text,
        "gsrlimit": str(ARTICLES),
        "gsroffset": str((page - 1) * ARTICLES),
        "prop": "pageimages|info",
        "inprop": "url",
        "piprop": "thumbnail",
        "pilimit": str(ARTICLES),
        "pithumbsize": str(THUMBNAIL_WIDTH),
    }


def _file_query(text: str, page: int) -> dict[str, str]:
    # Without the colon, words such as "insource:" would act as operators of the search there.
    return _COMMON | {
        "gsrsearch": f"filetype:bitmap {text.replace(':', ' ')}",
        "gsrnamespace": "6",
        "gsrlimit": str(FILES),
        "gsroffset": str((page - 1) * FILES),
        "prop": "imageinfo",
        "iiprop": "url|extmetadata",
        "iiurlwidth": str(THUMBNAIL_WIDTH),
        "iiextmetadatafilter": "Categories|Artist|LicenseShortName",
    }


def parse_articles(answer: Any, host: str) -> list[Image]:
    images = []
    for page in _pages(answer):
        thumbnail = page.get("thumbnail")
        title = str(page.get("title", ""))
        if isinstance(thumbnail, dict) and not _ADULT.search(title):
            image = _image(thumbnail, "source", title, page.get("fullurl"), host)
            images += [image] if image else []
    return images


def parse_files(answer: Any) -> list[Image]:
    images = []
    for page in _pages(answer):
        info = page.get("imageinfo")
        if not isinstance(info, list) or not info or not isinstance(info[0], dict):
            continue
        details = info[0].get("extmetadata")
        details = details if isinstance(details, dict) else {}
        title = str(page.get("title", "")).partition(":")[2].rpartition(".")[0]
        if _ADULT.search(f"{title} {_detail(details, 'Categories')}".replace("_", " ")):
            continue
        credit = ", ".join(
            part[:80] for key in ("Artist", "LicenseShortName") if (part := _detail(details, key))
        )
        image = _image(info[0], "thumburl", title, info[0].get("descriptionurl"), _COMMONS, credit)
        images += [image] if image else []
    return images


def _pages(answer: Any) -> Iterator[dict[str, Any]]:
    """The found pages in order of relevance. ``index`` is their place, the list has no order."""
    query = answer.get("query") if isinstance(answer, dict) else None
    pages = query.get("pages") if isinstance(query, dict) else None
    found = [page for page in pages if isinstance(page, dict)] if isinstance(pages, list) else []
    yield from sorted(found, key=lambda page: int(page.get("index", 0)))


def _detail(details: dict[str, Any], key: str) -> str:
    """One value as text. Authors arrive as HTML."""
    entry = details.get(key)
    value = str(entry.get("value", "")) if isinstance(entry, dict) else ""
    return " ".join(html.unescape(_TAG.sub(" ", value)).split())


def _image(
    data: dict[str, Any], key: str, title: str, page: Any, host: str, credit: str = ""
) -> Image | None:
    url = data.get(key)
    if not isinstance(url, str) or not isinstance(page, str):
        return None
    if urlsplit(url).scheme != "https" or urlsplit(url).hostname != _IMAGE_HOST:
        return None
    if urlsplit(page).scheme != "https":
        return None
    prefix = "thumb" if key == "thumburl" else ""
    width, height = data.get(f"{prefix}width"), data.get(f"{prefix}height")
    return Image(
        url=url,
        title=title[:300],
        page_url=page,
        host=host,
        width=width if isinstance(width, int) and width > 0 else None,
        height=height if isinstance(height, int) and height > 0 else None,
        credit=credit or None,
    )


def file_name(url: str) -> str:
    """The same file has one name in every size: ".../a/ab/Cat.jpg/500px-Cat.jpg"."""
    return re.sub(r"^\d+px-", "", unquote(urlsplit(url).path.rpartition("/")[2])).casefold()
