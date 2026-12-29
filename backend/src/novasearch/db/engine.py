"""Database engine construction."""

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from novasearch.config import Settings


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=5,
        pool_pre_ping=True,
        connect_args={
            "timeout": 5,
            "server_settings": {
                "application_name": "novasearch",
                "statement_timeout": str(settings.database_statement_timeout_ms),
            },
        },
    )
