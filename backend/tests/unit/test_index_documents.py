from datetime import UTC, datetime

import pytest

from novasearch.crawler.fingerprint import similarity
from novasearch.indexing.language import choose, detect
from novasearch.indexing.schema import IndexedPage, to_document

TURKISH = (
    "Bu kitap çok güzel ve her bölümü ayrı bir hikâye gibi. Yazar ne anlatmak istediğini biliyor, "
    "ama sonra daha farklı bir konu için yeni bir yol seçiyor. İstanbul da var."
)
ENGLISH = (
    "The book is a collection of stories that the author wrote for children, and it is as good "
    "as the first one. You can read it with your family or by yourself."
)
GERMAN = (
    "Das Buch ist nicht nur für Kinder, sondern auch für Erwachsene. Der Autor hat sich mit dem "
    "Thema lange beschäftigt und die Geschichte ist sehr gut erzählt."
)


@pytest.mark.parametrize(("text", "code"), [(TURKISH, "tr"), (ENGLISH, "en"), (GERMAN, "de")])
def test_detects_language(text: str, code: str) -> None:
    assert detect(text) == code


def test_weak_evidence_gives_no_answer() -> None:
    assert detect("") is None
    assert detect("the and of") is None
    assert detect("これは日本語の文章です。" * 20) is None
    assert detect(f"{TURKISH} {ENGLISH}") is None


def test_text_beats_a_wrong_declaration() -> None:
    assert choose("en", TURKISH) == "tr"
    assert choose("ja", "短い") == "ja"


def page(**changes: object) -> IndexedPage:
    values = {
        "url_id": 1,
        "version": 1,
        "url": "https://example.com/docs/%C3%A7ay_demleme?id=7",
        "hostname": "example.com",
        "title": "Çay",
        "description": "",
        "content": TURKISH,
        "language": None,
        "published_at": datetime(2024, 1, 2, tzinfo=UTC),
        "last_crawled_at": None,
    }
    return IndexedPage(**{**values, **changes})


def test_document_fills_only_its_language() -> None:
    document = to_document(page())
    assert document["language"] == "tr"
    assert list(document["stemmed"]) == ["tr"]
    assert document["url_words"] == "example com docs çay demleme id 7"
    assert document["published_at"] == "2024-01-02T00:00:00+00:00"


def test_unsupported_language_has_no_stemmed_fields() -> None:
    document = to_document(page(content="短い", language="ja"))
    assert document["language"] == "ja"
    assert "stemmed" not in document


def test_similarity() -> None:
    assert similarity("a b c d", "A, b c d!") == 1
    assert similarity("a b c d", "w x y z") == 0
    assert similarity("", "") == 1
    assert similarity("a", "") == 0
    assert 0 < similarity("a b c d e", "a b c d f") < 1
