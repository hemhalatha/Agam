"""Create the per-user property wishlist table."""

from alembic import op
import sqlalchemy as sa

revision = "20261129_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "wishlist_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("canonical_url", sa.String(length=2048), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "saved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "canonical_url", name="uq_wishlist_user_url"
        ),
    )
    op.create_index(
        "ix_wishlist_user_saved_at",
        "wishlist_items",
        ["user_id", "saved_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_wishlist_user_saved_at", table_name="wishlist_items")
    op.drop_table("wishlist_items")
