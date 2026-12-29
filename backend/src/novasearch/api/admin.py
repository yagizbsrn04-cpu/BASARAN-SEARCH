"""Administrative endpoints. Every route here needs the admin key."""

import hashlib
import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from novasearch.api.rate_limit import enforce_rate_limit
from novasearch.config import Settings
from novasearch.crawler.frontier import Frontier
from novasearch.db.models import Document, Host, Link, Url, UrlState
from novasearch.resources import Resources

_bearer = HTTPBearer(auto_error=False, description="Admin key")


async def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> None:
    settings: Settings = request.app.state.settings
    if settings.admin_key_sha256 is None:
        raise HTTPException(503, "Administration is not configured on this server.")
    # The key is 256 random bits, so a fast hash is safe: there is no dictionary to try.
    supplied = hashlib.sha256((credentials.credentials if credentials else "").encode())
    if not hmac.compare_digest(supplied.hexdigest(), settings.admin_key_sha256):
        raise HTTPException(
            401, "A valid admin key is required.", headers={"WWW-Authenticate": "Bearer"}
        )


# The rate limit runs first, so it also slows down guessing of the key.
router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    dependencies=[Depends(enforce_rate_limit), Depends(require_admin)],
)


class Stats(BaseModel):
    hosts: int
    urls: dict[UrlState, int]
    documents: int
    documents_awaiting_index: int
    links: int


@router.get("/stats")
async def stats(request: Request) -> Stats:
    """Exact size of the crawl and index, read from PostgreSQL."""
    resources: Resources = request.app.state.resources
    async with resources.sessions() as session:
        by_state = await session.execute(select(Url.state, func.count()).group_by(Url.state))
        urls = dict.fromkeys(UrlState, 0) | dict(by_state.all())
        documents, awaiting = (
            await session.execute(
                select(
                    func.count(),
                    func.count().filter(Document.indexed_version < Document.version),
                ).select_from(Document)
            )
        ).one()
        return Stats(
            hosts=await session.scalar(select(func.count()).select_from(Host)) or 0,
            urls=urls,
            documents=documents,
            documents_awaiting_index=awaiting,
            links=await session.scalar(select(func.count()).select_from(Link)) or 0,
        )


class Seeds(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=1_000)


class SeedsResult(BaseModel):
    queued: list[str]
    rejected: list[str]


@router.post("/seeds", status_code=202)
async def add_seeds(seeds: Seeds, request: Request) -> SeedsResult:
    """Queue URLs for crawling and make their hosts part of the crawl."""
    frontier = Frontier(request.app.state.resources.sessions, request.app.state.settings)
    queued, rejected = await frontier.add_seeds(seeds.urls)
    return SeedsResult(queued=queued, rejected=rejected)
