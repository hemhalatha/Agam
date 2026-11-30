"""Store extracted property facts with saved homes."""

from alembic import op
import sqlalchemy as sa

revision = "20261130_03"
down_revision = "20261130_02"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("wishlist_items", sa.Column("details", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("wishlist_items", "details")
