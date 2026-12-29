"""core schema"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:

    op.create_table(
        "hosts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("scheme", sa.Text(), nullable=False),
        sa.Column("hostname", sa.Text(), nullable=False),
        sa.Column("port", sa.Integer(), nullable=False),
        sa.Column("blocked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("robots_txt", sa.Text(), nullable=True),
        sa.Column("robots_status", sa.SmallInteger(), nullable=True),
        sa.Column("robots_fetched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("crawl_delay_ms", sa.Integer(), nullable=True),
        sa.Column(
            "next_fetch_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("authority", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("scheme IN ('http', 'https')", name=op.f("ck_hosts_scheme")),
        sa.CheckConstraint("hostname = lower(hostname)", name=op.f("ck_hosts_hostname_lowercase")),
        sa.CheckConstraint("port BETWEEN 1 AND 65535", name=op.f("ck_hosts_port")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hosts")),
        sa.UniqueConstraint(
            "scheme", "hostname", "port", name=op.f("uq_hosts_scheme_hostname_port")
        ),
    )
    op.create_index(
        "ix_hosts_ready",
        "hosts",
        ["next_fetch_at"],
        unique=False,
        postgresql_where=sa.text("NOT blocked"),
    )
    op.create_table(
        "urls",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("host_id", sa.BigInteger(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column(
            "state",
            sa.Enum(
                "queued",
                "leased",
                "failed",
                "excluded",
                name="state",
                native_enum=False,
                create_constraint=True,
                length=16,
            ),
            server_default=sa.text("'queued'"),
            nullable=False,
        ),
        sa.Column("depth", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("priority", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "next_crawl_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.SmallInteger(), server_default=sa.text("0"), nullable=False),
        sa.Column("last_status", sa.SmallInteger(), nullable=True),
        sa.Column("last_crawled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("etag", sa.Text(), nullable=True),
        sa.Column("last_modified", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(state = 'leased') = (lease_expires_at IS NOT NULL)",
            name=op.f("ck_urls_lease_matches_state"),
        ),
        sa.CheckConstraint("octet_length(url) <= 2048", name=op.f("ck_urls_url_length")),
        sa.ForeignKeyConstraint(
            ["host_id"], ["hosts.id"], name=op.f("fk_urls_host_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_urls")),
        sa.UniqueConstraint("url", name=op.f("uq_urls_url")),
    )
    op.create_index(
        "ix_urls_frontier",
        "urls",
        ["host_id", sa.literal_column("priority DESC"), "next_crawl_at"],
        unique=False,
        postgresql_where=sa.text("state = 'queued'"),
    )
    op.create_index(
        "ix_urls_leases",
        "urls",
        ["lease_expires_at"],
        unique=False,
        postgresql_where=sa.text("state = 'leased'"),
    )
    op.create_table(
        "documents",
        sa.Column("url_id", sa.BigInteger(), autoincrement=False, nullable=False),
        sa.Column("canonical_url_id", sa.BigInteger(), nullable=True),
        sa.Column("duplicate_of", sa.BigInteger(), nullable=True),
        sa.Column("title", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("description", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("language", sa.Text(), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("content_hash", sa.LargeBinary(), nullable=False),
        sa.Column("simhash", sa.BigInteger(), nullable=False),
        sa.Column("quality", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column("pagerank", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("indexed_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("duplicate_of <> url_id", name=op.f("ck_documents_not_own_duplicate")),
        sa.CheckConstraint(
            "indexed_version BETWEEN 0 AND version", name=op.f("ck_documents_indexed_version")
        ),
        sa.CheckConstraint(
            "octet_length(content_hash) = 32", name=op.f("ck_documents_content_hash_length")
        ),
        sa.ForeignKeyConstraint(
            ["canonical_url_id"],
            ["urls.id"],
            name=op.f("fk_documents_canonical_url_id"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["duplicate_of"],
            ["documents.url_id"],
            name=op.f("fk_documents_duplicate_of"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["url_id"], ["urls.id"], name=op.f("fk_documents_url_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("url_id", name=op.f("pk_documents")),
    )
    op.create_index(
        "ix_documents_canonical_url_id", "documents", ["canonical_url_id"], unique=False
    )
    op.create_index("ix_documents_content_hash", "documents", ["content_hash"], unique=False)
    op.create_index("ix_documents_duplicate_of", "documents", ["duplicate_of"], unique=False)
    op.create_index(
        "ix_documents_unindexed",
        "documents",
        ["updated_at"],
        unique=False,
        postgresql_where=sa.text("indexed_version < version"),
    )
    op.create_table(
        "links",
        sa.Column("source_url_id", sa.BigInteger(), nullable=False),
        sa.Column("target_url_id", sa.BigInteger(), nullable=False),
        sa.Column("anchor_text", sa.Text(), server_default=sa.text("''"), nullable=False),
        sa.Column("nofollow", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.CheckConstraint("source_url_id <> target_url_id", name=op.f("ck_links_not_self")),
        sa.ForeignKeyConstraint(
            ["source_url_id"], ["urls.id"], name=op.f("fk_links_source_url_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["target_url_id"], ["urls.id"], name=op.f("fk_links_target_url_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("source_url_id", "target_url_id", name=op.f("pk_links")),
    )
    op.create_index("ix_links_target_url_id", "links", ["target_url_id"], unique=False)


def downgrade() -> None:

    op.drop_index("ix_links_target_url_id", table_name="links")
    op.drop_table("links")
    op.drop_index(
        "ix_documents_unindexed",
        table_name="documents",
        postgresql_where=sa.text("indexed_version < version"),
    )
    op.drop_index("ix_documents_duplicate_of", table_name="documents")
    op.drop_index("ix_documents_content_hash", table_name="documents")
    op.drop_index("ix_documents_canonical_url_id", table_name="documents")
    op.drop_table("documents")
    op.drop_index("ix_urls_leases", table_name="urls", postgresql_where=sa.text("state = 'leased'"))
    op.drop_index(
        "ix_urls_frontier", table_name="urls", postgresql_where=sa.text("state = 'queued'")
    )
    op.drop_table("urls")
    op.drop_index("ix_hosts_ready", table_name="hosts", postgresql_where=sa.text("NOT blocked"))
    op.drop_table("hosts")
