"""Error responses in the RFC 9457 ``application/problem+json`` format."""

from http import HTTPStatus
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from novasearch.search.engine import SearchUnavailableError

log = structlog.get_logger(__name__)


def problem(
    status: int,
    detail: str | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    title = HTTPStatus(status).phrase
    body: dict[str, Any] = {"type": "about:blank", "title": title, "status": status, **extra}
    if detail and detail != title:
        body["detail"] = detail
    return JSONResponse(body, status, headers=headers, media_type="application/problem+json")


async def _http_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, HTTPException)  # noqa: S101  # guaranteed by registration below
    return problem(error.status_code, str(error.detail), dict(error.headers or {}))


async def _validation_error(_: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)  # noqa: S101
    # Say where and why, but do not echo the rejected input back.
    errors = [
        {"location": [str(part) for part in item["loc"]], "message": item["msg"]}
        for item in error.errors()
    ]
    return problem(422, "The request is not valid.", errors=errors)


async def _search_unavailable(_: Request, error: Exception) -> JSONResponse:
    log.warning("search_unavailable", reason=str(error))
    return problem(503, "Search is not available right now.", {"Retry-After": "5"})


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(SearchUnavailableError, _search_unavailable)
    app.add_exception_handler(RequestValidationError, _validation_error)
