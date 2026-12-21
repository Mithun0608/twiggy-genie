"""Add user dietary, allergen, and budget preferences.

Revision ID: 0002_user_profile_preferences
Revises: 0001_catalog_schema
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_user_profile_preferences"
down_revision = "0001_catalog_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("diet", sa.String(length=16), server_default="veg", nullable=False),
    )
    op.add_column(
        "user_profiles",
        sa.Column(
            "allergens",
            sa.JSON(),
            server_default=sa.text("'[]'"),
            nullable=False,
        ),
    )
    op.add_column(
        "user_profiles",
        sa.Column(
            "default_food_budget",
            sa.Numeric(precision=10, scale=2),
            server_default="0",
            nullable=False,
        ),
    )
    op.create_check_constraint(
        "ck_user_profile_diet",
        "user_profiles",
        "diet IN ('veg', 'nonveg', 'jain', 'eggetarian')",
    )
    op.create_check_constraint(
        "ck_user_profile_budget",
        "user_profiles",
        "default_food_budget >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_user_profile_budget", "user_profiles", type_="check")
    op.drop_constraint("ck_user_profile_diet", "user_profiles", type_="check")
    op.drop_column("user_profiles", "default_food_budget")
    op.drop_column("user_profiles", "allergens")
    op.drop_column("user_profiles", "diet")
