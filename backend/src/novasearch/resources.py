"""Connections that a process opens once and shares."""

from dataclasses import dataclass
from typing import Self

from opensearchpy import AsyncOpenSearch
from redis.asyncio import Redis
from redis.asyncio.retry import Retry
from redis.backoff import NoBackoff
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from novasearch.config import Settings
from novasearch.db.engine import create_engine
from novasearch.indexing.index import open_client


@dataclass(frozen=True, slots=True)
class Resources:
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    redis: Redis
    opensearch: AsyncOpenSearch

    @classmethod
    def open(cls, settings: Settings) -> Self:
        """Build the pools. Nothing connects until first use."""
        engine = create_engine(settings)
        # Redis is optional at request time, so a slow Redis must fail fast instead of retrying.
        redis = Redis.from_url(
            settings.redis_url.get_secret_value(),
            socket_timeout=settings.redis_timeout_seconds,
            socket_connect_timeout=settings.redis_timeout_seconds,
            retry=Retry(NoBackoff(), 0),
        )
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        return cls(engine, sessions, redis, open_client(settings))

    async def close(self) -> None:
        try:
            await self.redis.aclose()
            await self.opensearch.close()
        finally:
            await self.engine.dispose()
