"""images"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "documents",
        sa.Column(
            "images",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    # Otherwise servers answer "not modified", and pages that we know would never show an image.
    op.execute("UPDATE urls SET etag = NULL, last_modified = NULL WHERE kind = 'page'")


def downgrade() -> None:
    op.drop_column("documents", "images")
