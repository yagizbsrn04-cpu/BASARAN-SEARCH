"""Which language analyzer fits a page."""

import re
from collections import Counter

# Languages with their own stemmer and stop words. The names are OpenSearch analyzers.
ANALYZERS = {
    "de": "german",
    "en": "english",
    "es": "spanish",
    "fr": "french",
    "tr": "turkish",
}

# Frequent words that the other languages here do not use, or use rarely.
_COMMON = {
    "de": "der die und das ist nicht ein eine mit auf für sich dem den von zu auch werden sind",
    "en": "the and of to is that it for was with as are this be have from or by not you which",
    "es": "el los las que y en una por con para del se su como más pero está son esta muy",
    "fr": "le les des et est une dans pour qui sur pas plus avec ce il sont au par cette nous",
    "tr": "ve bir bu için ile olarak daha çok gibi olan en ne ama var da de kadar sonra değil her",
}
_LANGUAGES_OF = {
    word: [code for code, words in _COMMON.items() if word in words.split()]
    for words in _COMMON.values()
    for word in words.split()
}
_WORD = re.compile(r"[^\W\d_]+")
_SAMPLE_CHARS = 20_000
_MIN_WORDS = 20
_MIN_SHARE = 0.05


def detect(text: str) -> str | None:
    """Guess a supported language from its function words, or None if the evidence is weak."""
    words = _WORD.findall(text[:_SAMPLE_CHARS].replace("İ", "i").lower())
    if len(words) < _MIN_WORDS:
        return None
    hits = Counter(code for word in words for code in _LANGUAGES_OF.get(word, ()))
    ranked = hits.most_common(2)
    if not ranked or ranked[0][1] < _MIN_SHARE * len(words):
        return None
    if len(ranked) > 1 and ranked[0][1] < 1.5 * ranked[1][1]:
        return None
    return ranked[0][0]


def choose(declared: str | None, text: str) -> str | None:
    """The page's language. Strong evidence in the text beats a declaration.

    Site templates often declare "en" for pages in any language.
    """
    return detect(text) or declared
