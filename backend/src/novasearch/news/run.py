"""Command line jobs for news feeds."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from novasearch.config import Settings
from novasearch.crawler.frontier import Frontier, News
from novasearch.db.engine import create_engine
from novasearch.news.catalog import feeds


@dataclass(frozen=True, slots=True)
class FeedStatus:
    url: str
    country: str
    section: str
    last_status: int | None
    last_crawled_at: datetime | None
    host_answers: bool


async def subscribe(settings: Settings, extra: tuple[str, News] | None = None) -> int:
    """Follow the feeds of the catalog, or one other feed. Returns how many are new."""
    engine = create_engine(settings)
    try:
        frontier = Frontier(async_sessionmaker(engine), settings)
        return await frontier.add_feeds([extra] if extra else feeds())
    finally:
        await engine.dispose()


async def status(settings: Settings) -> list[FeedStatus]:
    engine = create_engine(settings)
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(
                text("""
                    SELECT u.url, u.country, u.section, u.last_status, u.last_crawled_at,
                           h.failures = 0 AND NOT h.blocked AND u.state <> 'excluded'
                    FROM urls u JOIN hosts h ON h.id = u.host_id
                    WHERE u.kind = 'feed' ORDER BY u.section, u.country, u.url
                """)
            )
            return [FeedStatus(*row) for row in rows]
    finally:
        await engine.dispose()
