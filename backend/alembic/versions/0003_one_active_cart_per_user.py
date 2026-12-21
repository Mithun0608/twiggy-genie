"""Ensure each user has at most one active cart.

Revision ID: 0003_one_active_cart_per_user
Revises: 0002_user_profile_preferences
"""
import sqlalchemy as sa
from alembic import op

revision = "0003_one_active_cart_per_user"
down_revision = "0002_user_profile_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_carts_one_active_per_user",
        "carts",
        ["user_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("uq_carts_one_active_per_user", table_name="carts")
