"""robots.txt rules, following RFC 9309."""

import math
from functools import lru_cache

from protego import Protego

USER_AGENT_TOKEN = "BasaranSearchBot"  # noqa: S105  # a name, not a secret
MAX_ROBOTS_BYTES = 500 * 1024  # the size that RFC 9309 asks crawlers to support at least
MAX_CRAWL_DELAY_SECONDS = 24 * 3600


class Robots:
    def __init__(self, text: str) -> None:
        self._rules = Protego.parse(text)

    def allows(self, url: str) -> bool:
        return bool(self._rules.can_fetch(url, USER_AGENT_TOKEN))

    @property
    def crawl_delay_seconds(self) -> float | None:
        delay = self._rules.crawl_delay(USER_AGENT_TOKEN)
        if delay is None or not math.isfinite(delay) or delay < 0:
            return None
        return min(float(delay), MAX_CRAWL_DELAY_SECONDS)

    @property
    def sitemaps(self) -> list[str]:
        return list(self._rules.sitemaps)


@lru_cache(maxsize=128)
def parse_robots(text: str) -> Robots:
    return Robots(text)
