"""Content fingerprints: SHA-256 finds exact copies, MinHash finds near copies."""

import hashlib
import random
import re

SHINGLE = 3
BANDS = 8
ROWS = 4
MAX_WORDS = 20_000  # enough to recognize a text, and bounds the work for huge pages

WORD = re.compile(r"\w+")
_PRIME = (1 << 61) - 1
# Fixed for ever: stored fingerprints are comparable only if these numbers stay the same.
_random = random.Random(0x4E4F5641)  # noqa: S311  # not used for security
_HASHES = [(_random.randrange(1, _PRIME), _random.randrange(_PRIME)) for _ in range(BANDS * ROWS)]


def content_hash(text: str) -> bytes:
    return hashlib.sha256(text.encode()).digest()


def shingles(text: str) -> set[tuple[str, ...]]:
    """All runs of three words. A shorter text is one shingle."""
    words = WORD.findall(text.lower())[:MAX_WORDS]
    if len(words) <= SHINGLE:
        return {tuple(words)} if words else set()
    return {tuple(words[start : start + SHINGLE]) for start in range(len(words) - SHINGLE + 1)}


def similarity(first: str, second: str) -> float:
    """The share of shingles that two texts have in common (Jaccard similarity)."""
    one, two = shingles(first), shingles(second)
    return len(one & two) / len(one | two) if one or two else 1.0


def minhash_bands(text: str) -> list[int]:
    """Eight numbers such that similar texts share at least one with high probability.

    For texts with similarity s, the probability is 1 - (1 - s^4)^8: over 0.9999 at s = 0.9, and
    0.004 at s = 0.15.
    """
    hashes = [
        int.from_bytes(hashlib.blake2b(" ".join(shingle).encode(), digest_size=8).digest())
        for shingle in shingles(text)
    ]
    if not hashes:
        return []
    minima = [min((a * value + b) % _PRIME for value in hashes) for a, b in _HASHES]
    bands = []
    for band in range(BANDS):
        # The band number keeps equal minima in different bands apart.
        key = repr((band, minima[band * ROWS : (band + 1) * ROWS])).encode()
        digest = hashlib.blake2b(key, digest_size=8).digest()
        bands.append(int.from_bytes(digest, signed=True))
    return bands
