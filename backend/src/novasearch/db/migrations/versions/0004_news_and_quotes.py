"""news and quotes"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(op.f("ck_urls_kind"), "urls")
    op.create_check_constraint(op.f("ck_urls_kind"), "urls", "kind IN ('page', 'sitemap', 'feed')")
    op.create_table(
        "quotes",
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("buying", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("selling", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("change_percent", sa.Numeric(precision=9, scale=3), nullable=True),
        sa.CheckConstraint("source IN ('market', 'official')", name=op.f("ck_quotes_source")),
        sa.CheckConstraint("buying > 0 AND selling > 0", name=op.f("ck_quotes_positive")),
        sa.PrimaryKeyConstraint("symbol", "source", "at", name=op.f("pk_quotes")),
    )
    op.add_column(
        "hosts",
        sa.Column("feed_only", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.add_column(
        "urls", sa.Column("urgent", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )
    op.add_column("urls", sa.Column("news_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("urls", sa.Column("country", sa.Text(), nullable=True))
    op.add_column("urls", sa.Column("section", sa.Text(), nullable=True))
    op.add_column("urls", sa.Column("sport", sa.Text(), nullable=True))
    op.create_index(
        "ix_urls_urgent",
        "urls",
        ["host_id", "next_crawl_at"],
        unique=False,
        postgresql_where=sa.text("state = 'queued' AND urgent"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM urls WHERE kind = 'feed'")
    op.drop_constraint(op.f("ck_urls_kind"), "urls")
    op.create_check_constraint(op.f("ck_urls_kind"), "urls", "kind IN ('page', 'sitemap')")
    op.drop_index(
        "ix_urls_urgent", table_name="urls", postgresql_where=sa.text("state = 'queued' AND urgent")
    )
    op.drop_column("urls", "sport")
    op.drop_column("urls", "section")
    op.drop_column("urls", "country")
    op.drop_column("urls", "news_at")
    op.drop_column("urls", "urgent")
    op.drop_column("hosts", "feed_only")
    op.drop_table("quotes")
