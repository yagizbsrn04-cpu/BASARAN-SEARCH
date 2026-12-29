import pytest
from hypothesis import given
from hypothesis import strategies as st

from novasearch.crawler.urls import Origin, normalize, origin_of


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("HTTP://Example.COM", "http://example.com/"),
        ("https://example.com:443/a", "https://example.com/a"),
        ("https://example.com:8443/a", "https://example.com:8443/a"),
        ("https://example.com./a", "https://example.com/a"),
        ("https://example.com/a/./b/../c", "https://example.com/a/c"),
        ("https://example.com/../../a", "https://example.com/a"),
        ("https://example.com/a/..", "https://example.com/"),
        ("https://example.com/%7euser/%c3%a7", "https://example.com/~user/%C3%A7"),
        ("https://example.com/çay ev", "https://example.com/%C3%A7ay%20ev"),
        ("https://example.com/a%2Fb", "https://example.com/a%2Fb"),
        ("https://example.com/100%", "https://example.com/100%25"),
        ("https://example.com/a#part", "https://example.com/a"),
        ("https://example.com/a?", "https://example.com/a"),
        ("https://example.com/?b=2&a=1", "https://example.com/?b=2&a=1"),
        ("https://example.com/?utm_source=x&id=7&fbclid=y", "https://example.com/?id=7"),
        ("https://türkiye.example/", "https://xn--trkiye-3ya.example/"),
        (" https://example.com/a\n", "https://example.com/a"),
    ],
)
def test_normalize(url: str, expected: str) -> None:
    assert normalize(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        "",
        "mailto:a@example.com",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "https://user:pass@example.com/",
        "https://example.com@evil.example/",
        "http://localhost/",
        "http://127.0.0.1/",
        "http://2130706433/",
        "http://0x7f.0.0.1/",
        "http://0x7f000001/",
        "http://127.1/",
        "http://[::1]/",
        "http://example.com:99999/",
        "http://exa mple.com/",
        "https://example.com/a/b/a/b/a/b/a/b/",
        "https://example.com/" + "a" * 2048,
    ],
)
def test_rejects(url: str) -> None:
    assert normalize(url) is None


def test_resolves_relative_links() -> None:
    assert normalize("../c?x=1", "https://example.com/a/b/") == "https://example.com/a/c?x=1"
    assert normalize("//other.example/x", "https://example.com/") == "https://other.example/x"


def test_origin() -> None:
    assert origin_of("https://example.com/a") == Origin("https", "example.com", 443)
    assert str(origin_of("http://example.com:8080/a")) == "http://example.com:8080"


@given(path=st.text(max_size=60), query=st.text(max_size=60))
def test_normal_form_is_stable_and_ascii(path: str, query: str) -> None:
    once = normalize(f"https://example.com/{path}?{query}")
    if once is not None:
        assert once.isascii()
        assert normalize(once) == once


@given(st.text(max_size=200))
def test_never_raises(url: str) -> None:
    normalize(url)
    normalize(url, "https://example.com/")
