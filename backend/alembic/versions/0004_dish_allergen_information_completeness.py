"""Track whether a dish has supplied allergen information.

Revision ID: 0004_dish_allergen_information_completeness
Revises: 0003_one_active_cart_per_user
"""
import sqlalchemy as sa
from alembic import op

revision = "0004_dish_allergen_information_completeness"
down_revision = "0003_one_active_cart_per_user"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "dishes",
        sa.Column(
            "allergen_information_complete",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("dishes", "allergen_information_complete")
