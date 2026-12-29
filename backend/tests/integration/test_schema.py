import secrets

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from conftest import alembic
from novasearch.db.models import Document, Host, Link, Url, UrlState
from novasearch.resources import Resources

pytestmark = pytest.mark.integration


async def add_url(session: AsyncSession, path: str = "/", **values: object) -> Url:
    host = Host(scheme="https", hostname=f"h{abs(hash(path))}.example", port=443)
    session.add(host)
    await session.flush()
    url = Url(host_id=host.id, url=f"https://{host.hostname}{path}", **values)
    session.add(url)
    await session.flush()
    return url


def document(url: Url, **values: object) -> Document:
    return Document(
        **{
            "url_id": url.id,
            "content": "text",
            "content_hash": b"\0" * 32,
            **values,
        }
    )


def test_migrations_match_models_and_can_be_reversed(database_url: str) -> None:
    alembic(database_url, "check")
    alembic(database_url, "downgrade", "base")
    alembic(database_url, "upgrade", "head")


async def test_new_url_is_ready_to_crawl(resources: Resources) -> None:
    async with resources.sessions() as session:
        url = await add_url(session)
        await session.refresh(url)
        assert url.state is UrlState.QUEUED
        assert url.lease_expires_at is None


async def test_same_url_cannot_be_stored_twice(resources: Resources) -> None:
    async with resources.sessions() as session:
        url = await add_url(session)
        session.add(Url(host_id=url.host_id, url=url.url))
        with pytest.raises(IntegrityError, match="uq_urls_url"):
            await session.flush()


async def test_lease_needs_an_expiry(resources: Resources) -> None:
    async with resources.sessions() as session:
        with pytest.raises(IntegrityError, match="ck_urls_lease_matches_state"):
            await add_url(session, state=UrlState.LEASED)


async def test_longest_allowed_url_fits_in_the_unique_index(resources: Resources) -> None:
    """An incompressible 2048-byte URL, the worst case for a B-tree entry."""
    async with resources.sessions() as session:
        host = Host(scheme="https", hostname="long.example", port=443)
        session.add(host)
        await session.flush()
        prefix = "https://long.example/"
        url = prefix + secrets.token_urlsafe(2048)[: 2048 - len(prefix)]
        session.add(Url(host_id=host.id, url=url))
        await session.flush()
        session.add(Url(host_id=host.id, url=url + "x"))
        with pytest.raises(IntegrityError, match="ck_urls_url_length"):
            await session.flush()


async def test_indexed_version_cannot_pass_version(resources: Resources) -> None:
    async with resources.sessions() as session:
        session.add(document(await add_url(session), version=1, indexed_version=2))
        with pytest.raises(IntegrityError, match="ck_documents_indexed_version"):
            await session.flush()


async def test_deleting_a_host_removes_all_that_it_owns(resources: Resources) -> None:
    async with resources.sessions() as session:
        source, target = await add_url(session, "/a"), await add_url(session, "/b")
        session.add_all([document(source), Link(source_url_id=source.id, target_url_id=target.id)])
        await session.flush()
        await session.execute(text("DELETE FROM hosts WHERE id = :id"), {"id": source.host_id})
        left = await session.execute(
            text(
                "SELECT (SELECT count(*) FROM urls), (SELECT count(*) FROM documents),"
                " (SELECT count(*) FROM links)"
            )
        )
        assert tuple(left.one()) == (1, 0, 0)


async def test_statement_timeout_is_applied(resources: Resources) -> None:
    async with resources.engine.connect() as connection:
        assert await connection.scalar(text("SHOW statement_timeout")) == "5s"
