"""Typed application settings, read from ``NOVA_*`` environment variables."""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, SecretStr, StringConstraints, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

MIN_PRODUCTION_PASSWORD_LENGTH = 16


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class CrawlScope(StrEnum):
    SEEDED = "seeded"  # stay on hosts that were seeded, or that a seed redirects to
    OPEN = "open"  # follow links to any host


class Settings(BaseSettings):
    # hide_input_in_errors keeps a malformed DSN, password included, out of tracebacks.
    model_config = SettingsConfigDict(
        env_prefix="NOVA_", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True
    )

    environment: Environment = Environment.DEVELOPMENT
    log_level: Annotated[str, StringConstraints(pattern="^(DEBUG|INFO|WARNING|ERROR)$")] = "INFO"
    log_format: LogFormat = LogFormat.JSON

    # DSNs carry passwords, so they are secrets: their repr never shows the value.
    database_url: SecretStr
    redis_url: SecretStr
    opensearch_url: SecretStr

    database_pool_size: int = Field(default=10, ge=1, le=100)
    database_max_overflow: int = Field(default=5, ge=0, le=100)
    database_statement_timeout_ms: int = Field(default=5_000, ge=100)
    redis_timeout_seconds: float = Field(default=0.25, gt=0)
    opensearch_index: Annotated[str, StringConstraints(pattern="^[a-z][a-z0-9_-]*$")] = "novasearch"
    opensearch_timeout_seconds: float = Field(default=10.0, gt=0)
    health_timeout_seconds: float = Field(default=1.0, gt=0)

    # SHA-256 of the admin key. The server never holds the key itself.
    admin_key_sha256: Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")] | None = None

    # Image search asks Wikipedia and Wikimedia Commons as well, so they see the words.
    wikimedia_images: bool = True

    rate_limit_per_second: float = Field(default=5.0, gt=0)
    rate_limit_burst: int = Field(default=20, ge=1)

    # Metrics listen on their own port so that they can stay off the public network.
    metrics_port: int | None = Field(default=None, ge=1, le=65535)

    # Site owners must be able to reach whoever runs the crawler.
    crawler_contact: Annotated[str, StringConstraints(pattern=r"^(https?://|mailto:)[!-~]+$")] | (
        None
    ) = None
    crawler_scope: CrawlScope = CrawlScope.SEEDED
    crawler_concurrency: int = Field(default=50, ge=1, le=1_000)
    crawler_delay_seconds: float = Field(default=1.0, ge=0.1)
    crawler_timeout_seconds: float = Field(default=20.0, gt=0, le=60)
    crawler_parser_processes: int = Field(default=2, ge=1, le=64)
    crawler_max_depth: int = Field(default=10, ge=0)
    crawler_max_urls_per_host: int = Field(default=50_000, ge=1)

    @field_validator("database_url")
    @classmethod
    def _require_async_postgres(cls, value: SecretStr) -> SecretStr:
        try:
            driver = make_url(value.get_secret_value()).drivername
        except ArgumentError:
            raise ValueError("is not a valid database URL") from None
        if driver != "postgresql+asyncpg":
            raise ValueError("must start with postgresql+asyncpg://")
        return value

    @model_validator(mode="after")
    def _refuse_unsafe_production(self) -> Self:
        if self.environment is not Environment.PRODUCTION:
            return self
        if self.admin_key_sha256 is None:
            raise ValueError("NOVA_ADMIN_KEY_SHA256 is required in production")
        password = make_url(self.database_url.get_secret_value()).password or ""
        if len(password) < MIN_PRODUCTION_PASSWORD_LENGTH:
            raise ValueError(
                "the database password must have at least "
                f"{MIN_PRODUCTION_PASSWORD_LENGTH} characters in production"
            )
        return self


def load_settings() -> Settings:
    """Read settings from the environment."""
    return Settings()  # type: ignore[call-arg, unused-ignore]  # fields come from env vars
