"""Core schema: hosts, the URL frontier, documents and the link graph.

docs/database.md explains the design. Change the schema through an Alembic migration.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {  # noqa: RUF012  # SQLAlchemy reads this as class configuration
        datetime: DateTime(timezone=True),
        str: Text,
    }


class UrlState(StrEnum):
    QUEUED = "queued"  # waiting until next_crawl_at
    LEASED = "leased"  # a crawler owns it until lease_expires_at
    FAILED = "failed"  # gave up after repeated errors
    EXCLUDED = "excluded"  # robots.txt or crawl policy forbids it


class UrlKind(StrEnum):
    PAGE = "page"
    SITEMAP = "sitemap"
    FEED = "feed"  # RSS or Atom


def _text_enum(values: type[StrEnum], name: str) -> Enum:
    """Text with a CHECK constraint, which is easier to migrate than a PostgreSQL enum."""
    return Enum(
        values,
        native_enum=False,
        create_constraint=True,
        name=name,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


class Host(Base):
    """One origin. robots.txt rules and politeness both apply per origin."""

    __tablename__ = "hosts"
    __table_args__ = (
        UniqueConstraint("scheme", "hostname", "port"),
        CheckConstraint("scheme IN ('http', 'https')", name="scheme"),
        CheckConstraint("port BETWEEN 1 AND 65535", name="port"),
        CheckConstraint("hostname = lower(hostname)", name="hostname_lowercase"),
        Index("ix_hosts_ready", "next_fetch_at", postgresql_where=text("NOT blocked")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    scheme: Mapped[str]
    hostname: Mapped[str]
    port: Mapped[int]
    blocked: Mapped[bool] = mapped_column(server_default=text("false"))
    robots_txt: Mapped[str | None]
    robots_status: Mapped[int | None] = mapped_column(SmallInteger)
    robots_fetched_at: Mapped[datetime | None]
    crawl_delay_ms: Mapped[int | None]
    # Known only through a news feed: its articles are crawled, the rest of the site is not.
    feed_only: Mapped[bool] = mapped_column(server_default=text("false"))
    failures: Mapped[int] = mapped_column(server_default=text("0"))  # in a row, for backoff
    url_count: Mapped[int] = mapped_column(server_default=text("0"))
    next_fetch_at: Mapped[datetime] = mapped_column(server_default=func.now())
    authority: Mapped[float] = mapped_column(server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Url(Base):
    """A normalized URL and its place in the crawl schedule."""

    __tablename__ = "urls"
    __table_args__ = (
        # Normalized URLs are ASCII. This limit also keeps them inside a B-tree entry.
        CheckConstraint("octet_length(url) <= 2048", name="url_length"),
        CheckConstraint(
            "(state = 'leased') = (lease_expires_at IS NOT NULL)", name="lease_matches_state"
        ),
        Index(
            "ix_urls_frontier",
            "host_id",
            "next_crawl_at",
            postgresql_where=text("state = 'queued'"),
        ),
        Index(
            "ix_urls_urgent",
            "host_id",
            "next_crawl_at",
            postgresql_where=text("state = 'queued' AND urgent"),
        ),
        Index("ix_urls_excluded", "host_id", postgresql_where=text("state = 'excluded'")),
        Index("ix_urls_leases", "lease_expires_at", postgresql_where=text("state = 'leased'")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    host_id: Mapped[int] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"))
    url: Mapped[str] = mapped_column(unique=True)
    state: Mapped[UrlState] = mapped_column(
        _text_enum(UrlState, "state"), server_default=text("'queued'")
    )
    kind: Mapped[UrlKind] = mapped_column(
        _text_enum(UrlKind, "kind"), server_default=text("'page'")
    )
    depth: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    next_crawl_at: Mapped[datetime] = mapped_column(server_default=func.now())
    crawl_interval_seconds: Mapped[int] = mapped_column(server_default=text("604800"))
    lease_expires_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    last_status: Mapped[int | None] = mapped_column(SmallInteger)
    last_crawled_at: Mapped[datetime | None]
    etag: Mapped[str | None]
    last_modified: Mapped[str | None]
    urgent: Mapped[bool] = mapped_column(server_default=text("false"))  # goes before all others
    # What a news feed says about its articles. A feed itself has all but the time.
    news_at: Mapped[datetime | None]
    country: Mapped[str | None]
    section: Mapped[str | None]
    sport: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Document(Base):
    """Extracted content of a fetched URL.

    Every change increments ``version``. The indexer copies rows whose ``indexed_version`` is
    behind, so a crash between the two stores is repaired by the next pass.
    """

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("octet_length(content_hash) = 32", name="content_hash_length"),
        CheckConstraint("indexed_version BETWEEN 0 AND version", name="indexed_version"),
        CheckConstraint("deduped_version BETWEEN 0 AND version", name="deduped_version"),
        CheckConstraint("duplicate_of <> url_id", name="not_own_duplicate"),
        Index("ix_documents_content_hash", "content_hash"),
        Index("ix_documents_duplicate_of", "duplicate_of"),
        Index("ix_documents_canonical_url_id", "canonical_url_id"),
        Index(
            "ix_documents_unindexed",
            "updated_at",
            postgresql_where=text("indexed_version < version"),
        ),
        Index(
            "ix_documents_unexamined",
            "updated_at",
            postgresql_where=text("deduped_version < version"),
        ),
        # Finds documents that share a MinHash band. With fastupdate, every search would scan the
        # list of postponed entries, which made duplicate detection three times slower.
        Index(
            "ix_documents_minhash",
            "minhash",
            postgresql_using="gin",
            postgresql_with={"fastupdate": "off"},
        ),
    )

    url_id: Mapped[int] = mapped_column(
        ForeignKey("urls.id", ondelete="CASCADE"), primary_key=True, autoincrement=False
    )
    canonical_url_id: Mapped[int | None] = mapped_column(ForeignKey("urls.id", ondelete="SET NULL"))
    duplicate_of: Mapped[int | None] = mapped_column(
        ForeignKey("documents.url_id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(server_default=text("''"))
    description: Mapped[str] = mapped_column(server_default=text("''"))
    content: Mapped[str]
    language: Mapped[str | None]
    published_at: Mapped[datetime | None]
    content_hash: Mapped[bytes]
    minhash: Mapped[list[int]] = mapped_column(ARRAY(BigInteger), server_default=text("'{}'"))
    # Images that the page describes: [{"url", "text", "width", "height"}], the size is optional.
    images: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default=text("'[]'"))
    quality: Mapped[float] = mapped_column(server_default=text("0"))
    pagerank: Mapped[float] = mapped_column(server_default=text("0"))
    version: Mapped[int] = mapped_column(server_default=text("1"))
    indexed_version: Mapped[int] = mapped_column(server_default=text("0"))
    deduped_version: Mapped[int] = mapped_column(server_default=text("0"))
    removed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Link(Base):
    """A followed hyperlink or redirect: the input to PageRank and anchor-text signals."""

    __tablename__ = "links"
    __table_args__ = (
        CheckConstraint("source_url_id <> target_url_id", name="not_self"),
        Index("ix_links_target_url_id", "target_url_id"),
    )

    source_url_id: Mapped[int] = mapped_column(
        ForeignKey("urls.id", ondelete="CASCADE"), primary_key=True
    )
    target_url_id: Mapped[int] = mapped_column(
        ForeignKey("urls.id", ondelete="CASCADE"), primary_key=True
    )
    anchor_text: Mapped[str] = mapped_column(server_default=text("''"))


class Quote(Base):
    """A price in Turkish lira, or in dollars for the instruments that are quoted so."""

    __tablename__ = "quotes"
    __table_args__ = (
        CheckConstraint("buying > 0 AND selling > 0", name="positive"),
        CheckConstraint("source IN ('market', 'official')", name="source"),
    )

    symbol: Mapped[str] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(primary_key=True)
    buying: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    selling: Mapped[Decimal] = mapped_column(Numeric(18, 6))
    change_percent: Mapped[Decimal | None] = mapped_column(Numeric(9, 3))
