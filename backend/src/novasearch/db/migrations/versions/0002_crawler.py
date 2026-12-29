"""crawler"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "hosts", sa.Column("failures", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.add_column(
        "hosts", sa.Column("url_count", sa.Integer(), server_default=sa.text("0"), nullable=False)
    )
    op.drop_column("links", "nofollow")
    op.add_column(
        "urls",
        sa.Column(
            "kind",
            sa.Enum(
                "page", "sitemap", name="kind", native_enum=False, create_constraint=True, length=16
            ),
            server_default=sa.text("'page'"),
            nullable=False,
        ),
    )
    op.add_column(
        "urls",
        sa.Column(
            "crawl_interval_seconds", sa.Integer(), server_default=sa.text("604800"), nullable=False
        ),
    )
    op.drop_index(
        op.f("ix_urls_frontier"),
        table_name="urls",
        postgresql_where="((state)::text = 'queued'::text)",
    )
    op.create_index(
        "ix_urls_frontier",
        "urls",
        ["host_id", "next_crawl_at"],
        unique=False,
        postgresql_where=sa.text("state = 'queued'"),
    )
    op.create_index(
        "ix_urls_excluded",
        "urls",
        ["host_id"],
        unique=False,
        postgresql_where=sa.text("state = 'excluded'"),
    )
    op.drop_column("urls", "priority")


def downgrade() -> None:
    op.add_column(
        "urls",
        sa.Column(
            "priority",
            sa.DOUBLE_PRECISION(precision=53),
            server_default=sa.text("0"),
            autoincrement=False,
            nullable=False,
        ),
    )
    op.drop_index(
        "ix_urls_excluded", table_name="urls", postgresql_where=sa.text("state = 'excluded'")
    )
    op.drop_index(
        "ix_urls_frontier", table_name="urls", postgresql_where=sa.text("state = 'queued'")
    )
    op.create_index(
        op.f("ix_urls_frontier"),
        "urls",
        ["host_id", sa.literal_column("priority DESC"), "next_crawl_at"],
        unique=False,
        postgresql_where="((state)::text = 'queued'::text)",
    )
    op.drop_column("urls", "crawl_interval_seconds")
    op.drop_column("urls", "kind")
    op.add_column(
        "links",
        sa.Column(
            "nofollow",
            sa.BOOLEAN(),
            server_default=sa.text("false"),
            autoincrement=False,
            nullable=False,
        ),
    )
    op.drop_column("hosts", "url_count")
    op.drop_column("hosts", "failures")
