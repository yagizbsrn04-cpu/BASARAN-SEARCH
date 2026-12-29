"""Fixtures. Integration tests use a real PostgreSQL and Redis, never mocks.

They erase the database that NOVA_TEST_DATABASE_URL names, so its name must end in ``_test``.
"""

import hashlib
import os
import subprocess
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text
from sqlalchemy.engine import make_url

from novasearch.api.app import create_app
from novasearch.config import Environment, Settings
from novasearch.resources import Resources

BACKEND = Path(__file__).parent.parent
ADMIN_KEY = "test-admin-key"


def alembic(database_url: str, *args: str) -> None:
    result = subprocess.run(  # noqa: S603  # fixed command, no shell
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env={**os.environ, "NOVA_DATABASE_URL": database_url},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("NOVA_TEST_DATABASE_URL")
    if not url:
        if os.environ.get("CI"):
            pytest.fail("NOVA_TEST_DATABASE_URL must be set in CI")
        pytest.skip("NOVA_TEST_DATABASE_URL is not set")
    if not (make_url(url).database or "").endswith("_test"):
        pytest.fail("The test database name must end in _test, because tests erase it.")
    alembic(url, "upgrade", "head")
    return url


@pytest.fixture
def settings(database_url: str) -> Settings:
    return Settings(
        environment=Environment.TEST,
        database_url=database_url,
        redis_url=os.environ.get("NOVA_TEST_REDIS_URL", "redis://127.0.0.1:6379/15"),
        opensearch_url=os.environ.get("NOVA_TEST_OPENSEARCH_URL", "http://127.0.0.1:9200"),
        opensearch_index="novasearch-test",
        wikimedia_images=False,  # tests must not need the internet
        admin_key_sha256=hashlib.sha256(ADMIN_KEY.encode()).hexdigest(),
    )


@pytest.fixture
async def resources(settings: Settings) -> AsyncIterator[Resources]:
    opened = Resources.open(settings)
    async with opened.engine.begin() as connection:
        await connection.execute(text("TRUNCATE hosts RESTART IDENTITY CASCADE"))
    async for key in opened.redis.scan_iter("nova:*"):
        await opened.redis.delete(key)
    yield opened
    await opened.close()


@pytest.fixture
async def client(settings: Settings, resources: Resources) -> AsyncIterator[httpx.AsyncClient]:
    async with serve(create_app(settings)) as http:
        yield http


class serve:  # noqa: N801  # reads as a function at call sites
    """Run an app's lifespan and yield an in-process HTTP client for it."""

    def __init__(self, app: FastAPI) -> None:
        self._lifespan = app.router.lifespan_context(app)
        transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        self._client = httpx.AsyncClient(transport=transport, base_url="http://test")

    async def __aenter__(self) -> httpx.AsyncClient:
        await self._lifespan.__aenter__()
        return self._client

    async def __aexit__(self, *error: object) -> None:
        await self._client.aclose()
        await self._lifespan.__aexit__(None, None, None)
