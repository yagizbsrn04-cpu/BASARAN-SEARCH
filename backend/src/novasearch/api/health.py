"""Liveness and readiness probes."""

import asyncio
from collections.abc import Awaitable
from typing import Literal

import structlog
from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import text

from novasearch.resources import Resources

log = structlog.get_logger(__name__)
router = APIRouter(prefix="/health", tags=["health"])

State = Literal["up", "down"]


class Live(BaseModel):
    status: Literal["ok"] = "ok"


class Ready(BaseModel):
    status: Literal["ready", "degraded", "unavailable"]
    checks: dict[str, State]


@router.get("/live")
async def live() -> Live:
    """The process responds. Checks nothing else, so an outage elsewhere causes no restarts."""
    return Live()


async def _ping_database(resources: Resources) -> None:
    async with resources.engine.connect() as connection:
        await connection.execute(text("SELECT 1"))


async def _ping_redis(resources: Resources) -> None:
    await resources.redis.ping()


async def _probe(name: str, ping: Awaitable[None], timeout_seconds: float) -> State:
    try:
        async with asyncio.timeout(timeout_seconds):
            await ping
    except Exception as error:
        # Any failure means "down". Details go to the log, not to anonymous callers.
        log.warning("health_check_failed", check=name, error=type(error).__name__)
        return "down"
    return "up"


@router.get("/ready", responses={503: {"model": Ready}})
async def ready(request: Request, response: Response) -> Ready:
    """PostgreSQL is required. Without Redis or the search index the service is degraded.

    A missing index does not stop traffic, because the first crawl has to be started somehow.
    """
    resources: Resources = request.app.state.resources
    limit: float = request.app.state.settings.health_timeout_seconds
    database, redis, search = await asyncio.gather(
        _probe("database", _ping_database(resources), limit),
        _probe("redis", _ping_redis(resources), limit),
        _probe("search", request.app.state.search.ping(), limit),
    )
    checks: dict[str, State] = {"database": database, "redis": redis, "search": search}
    if database == "down":
        response.status_code = 503
        return Ready(status="unavailable", checks=checks)
    return Ready(status="degraded" if "down" in checks.values() else "ready", checks=checks)
