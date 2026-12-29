from typing import Any

import pytest

from novasearch.crawler.extract import decode, extract
from novasearch.crawler.fingerprint import minhash_bands

URL = "https://example.com/docs/page"
LONG = "The quick brown fox jumps over the lazy dog near the river bank. " * 5


def test_full_page() -> None:
    page = extract(
        f"""<html lang="en-GB"><head><title> Water
          facts </title><meta name="Description" content="About water">
          <link rel="canonical" href="/docs/water">
          <script type="application/ld+json">
            {{"@graph": [{{"datePublished": "2024-05-01T10:00:00+02:00"}}]}}</script></head>
        <body><nav><a href="/">Home</a></nav>
          <main><h1>Water</h1><p>H<sub>2</sub>O is <b>wet</b>.</p><p>{LONG}</p>
            <script>var secret = 1</script></main>
          <footer>Copyright</footer></body></html>""",
        URL,
    )
    document = page.document
    assert document is not None
    assert document.title == "Water facts"
    assert document.description == "About water"
    assert document.language == "en"
    assert document.published_at is not None
    assert document.published_at.isoformat() == "2024-05-01T08:00:00+00:00"
    assert document.content.startswith("Water\nH2O is wet.\nThe quick")
    assert "secret" not in document.content
    assert "Copyright" not in document.content
    assert page.canonical == "https://example.com/docs/water"
    assert page.links == {"https://example.com/": "Home"}


def test_links_respect_base_and_rel() -> None:
    page = extract(
        """<base href="https://example.com/root/"><a href="a">First</a><a href="a"></a>
        <a href="b" rel="NoFollow">B</a><a href="c" rel="ugc">C</a>
        <a href="mailto:x@example.com">Mail</a><a href="/docs/page">Self</a>""",
        URL,
    )
    assert page.links == {"https://example.com/root/a": "First"}


@pytest.mark.parametrize(
    ("meta", "header", "indexed", "followed"),
    [
        ("", "", True, True),
        ('<meta name="robots" content="NOINDEX">', "", False, True),
        ('<meta name="robots" content="nofollow">', "", True, False),
        ('<meta name="basaransearchbot" content="none">', "", False, False),
        ('<meta name="googlebot" content="noindex">', "", True, True),
        ("", "noindex, nofollow", False, False),
        ("", "googlebot: noindex, nofollow", True, True),
        ("", "googlebot: nofollow, BasaranSearchBot: noindex", False, True),
    ],
)
def test_robots_directives(meta: str, header: str, indexed: bool, followed: bool) -> None:
    page = extract(f'<head>{meta}</head><body><a href="/x">x</a></body>', URL, header)
    assert (page.document is not None) is indexed
    assert bool(page.links) is followed


@pytest.mark.parametrize(
    ("body", "header", "expected"),
    [
        ("ığüşöç".encode(), None, "ığüşöç"),
        ("ığüşöç".encode("iso-8859-9"), "ISO-8859-9", "ığüşöç"),
        (b'<meta charset="windows-1254">' + "ş".encode("cp1254"), None, "ş"),
        (b"\xef\xbb\xbf" + "ş".encode(), "iso-8859-1", "ş"),
        ("“quoted”".encode("cp1252"), "iso-8859-1", "“quoted”"),
        (b"caf\xe9", None, "café"),
        (b"plain", "no-such-charset", "plain"),
        (b"plain", "base64", "plain"),
    ],
)
def test_decode(body: bytes, header: str | None, expected: str) -> None:
    assert decode(body, header).endswith(expected)


def test_hostile_markup() -> None:
    assert extract("", URL).document is not None
    assert extract("<div>" * 2_000 + "deep", URL).document is not None
    assert extract("a\0b", URL).document is not None
    page = extract('<script type="application/ld+json">' + "[" * 100_000 + "</script>", URL)
    assert page.document is not None
    assert page.document.published_at is None


def test_impossible_dates_are_ignored() -> None:
    for date in ("0001-01-01T00:00:00+14:00", "2999-01-01", "yesterday"):
        page = extract(f'<meta name="date" content="{date}">', URL)
        assert page.document is not None
        assert page.document.published_at is None


def share_band(first: str, second: str) -> bool:
    return bool(set(minhash_bands(first)) & set(minhash_bands(second)))


def test_minhash_finds_similar_texts_only() -> None:
    words = [f"word{number}" for number in range(300)]
    text = " ".join(words)
    missed = 0
    for position in range(0, 300, 10):
        edited = " ".join([*words[:position], "changed", *words[position + 1 :]])
        missed += not share_band(text, edited)
    assert missed == 0
    assert not share_band(text, " ".join(f"other{number}" for number in range(300)))
    assert minhash_bands("") == []
    assert all(-(2**63) <= band < 2**63 for band in minhash_bands(text))


def test_minhash_never_changes() -> None:
    """Stored fingerprints become useless if this fails."""
    assert minhash_bands("the quick brown fox jumps")[0] == -3907916541385073401


def images(body: str, head: str = "") -> list[dict[str, Any]]:
    page = extract(f"<title>The title</title>{head}<body>{body}", "https://a.test/dir/page")
    assert page.document is not None
    return page.document.images


def test_images_need_an_address_and_words() -> None:
    assert images('<img src="cat.jpg" alt="A  cat" width="640" height="400px">') == [
        {"url": "https://a.test/dir/cat.jpg", "text": "A cat", "width": 640, "height": 400}
    ]
    assert images('<figure><a><img src="/x.jpg"></a><figcaption>Old bridge</figcaption></figure>')[
        0
    ] == {"url": "https://a.test/x.jpg", "text": "Old bridge"}
    preview = '<meta property="og:image" content="//cdn.test/lead.jpg">'
    assert images("", preview) == [{"url": "https://cdn.test/lead.jpg", "text": "The title"}]


def test_the_best_version_of_an_image_is_kept() -> None:
    [image] = images(
        '<img src="data:image/gif;base64,R0" data-src="/late.jpg" alt="cat"'
        ' srcset="/s.jpg 320w, /m.jpg 1024w, /l.jpg 4000w">'
    )
    assert image["url"] == "https://a.test/m.jpg"
    [image] = images('<img src="data:image/gif;base64,R0" data-src="/late.jpg" alt="cat">')
    assert image["url"] == "https://a.test/late.jpg"


@pytest.mark.parametrize(
    "tag",
    [
        '<img src="/cat.jpg">',
        '<img src="http://a.test/cat.jpg" alt="cat">',
        '<img src="javascript:alert(1)" alt="cat">',
        '<img src="http://[" alt="cat">',
        '<img src="/cat.jpg" alt="cat" width="32">',
        '<img src="/site-logo.png" alt="cat">',
        '<nav><img src="/cat.jpg" alt="cat"></nav>',
    ],
)
def test_what_is_no_picture(tag: str) -> None:
    assert images(tag) == []


def test_ordinary_words_in_an_address_are_not_icons() -> None:
    assert images('<img src="/sites/default/silicon.jpg" alt="cat">')
