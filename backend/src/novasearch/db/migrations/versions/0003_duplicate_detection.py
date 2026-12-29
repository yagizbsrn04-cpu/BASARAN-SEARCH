"""duplicate detection"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("documents", "simhash")
    op.add_column(
        "documents",
        sa.Column("minhash", sa.ARRAY(sa.BigInteger()), server_default="{}", nullable=False),
    )
    op.create_index(
        "ix_documents_minhash",
        "documents",
        ["minhash"],
        postgresql_using="gin",
        postgresql_with={"fastupdate": "off"},
    )
    # Fetch stored pages in full on their next visit, which also computes their fingerprint.
    op.execute("UPDATE urls SET etag = NULL, last_modified = NULL")
    op.add_column(
        "documents",
        sa.Column("deduped_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_documents_deduped_version"),
        "documents",
        "deduped_version BETWEEN 0 AND version",
    )
    op.create_index(
        "ix_documents_unexamined",
        "documents",
        ["updated_at"],
        unique=False,
        postgresql_where=sa.text("deduped_version < version"),
    )


def downgrade() -> None:
    op.drop_index("ix_documents_minhash", table_name="documents")
    op.drop_column("documents", "minhash")
    op.add_column(
        "documents", sa.Column("simhash", sa.BigInteger(), server_default="0", nullable=False)
    )
    op.alter_column("documents", "simhash", server_default=None)
    op.drop_index(
        "ix_documents_unexamined",
        table_name="documents",
        postgresql_where=sa.text("deduped_version < version"),
    )
    op.drop_constraint(op.f("ck_documents_deduped_version"), "documents")
    op.drop_column("documents", "deduped_version")
