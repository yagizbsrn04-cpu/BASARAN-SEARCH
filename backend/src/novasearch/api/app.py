"""Application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from prometheus_client import start_http_server

from novasearch import __version__
from novasearch.api import admin, health, markets, search
from novasearch.api.errors import install_error_handlers
from novasearch.api.middleware import RequestMiddleware
from novasearch.api.rate_limit import RateLimiter
from novasearch.config import Settings, load_settings
from novasearch.logs import configure_logging
from novasearch.resources import Resources
from novasearch.search.engine import SearchEngine
from novasearch.search.wikimedia import Wikimedia, open_session

log = structlog.get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resources = Resources.open(settings)
        app.state.resources = resources
        app.state.search = SearchEngine(resources.opensearch, settings.opensearch_index)
        images = open_session(settings.crawler_contact) if settings.wikimedia_images else None
        app.state.wikimedia = Wikimedia(images, resources.redis) if images else None
        app.state.rate_limiter = RateLimiter(
            resources.redis,
            rate_per_second=settings.rate_limit_per_second,
            burst=settings.rate_limit_burst,
        )
        metrics = start_http_server(settings.metrics_port) if settings.metrics_port else None
        log.info("api_started", version=__version__, environment=settings.environment.value)
        try:
            yield
        finally:
            if metrics:
                server, thread = metrics
                server.shutdown()
                server.server_close()
                thread.join()
            if images:
                await images.close()
            await resources.close()
            log.info("api_stopped")

    app = FastAPI(
        title="BAŞARAN SEARCH API",
        version=__version__,
        lifespan=lifespan,
        redoc_url=None,
    )
    app.state.settings = settings
    app.add_middleware(RequestMiddleware)
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(search.router)
    app.include_router(markets.router)
    app.include_router(admin.router)
    return app
