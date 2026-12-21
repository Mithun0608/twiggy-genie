"""Add an explicit egg-only dish classification for eggetarian users.

Revision ID: 0007_eggetarian_diet
Revises: 0006_order_lifecycle
"""
from alembic import op


revision = "0007_eggetarian_diet"
down_revision = "0006_order_lifecycle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("dishes") as batch_op:
        batch_op.drop_constraint("ck_dish_dietary_classification", type_="check")
        batch_op.create_check_constraint(
            "ck_dish_dietary_classification",
            "dietary_classification IN ('vegetarian', 'eggetarian', 'non_vegetarian')",
        )
        batch_op.create_check_constraint(
            "ck_eggetarian_dish_contains_egg",
            "dietary_classification != 'eggetarian' OR egg_classification = 'contains_egg'",
        )


def downgrade() -> None:
    op.execute("UPDATE dishes SET dietary_classification = 'non_vegetarian' WHERE dietary_classification = 'eggetarian'")
    with op.batch_alter_table("dishes") as batch_op:
        batch_op.drop_constraint("ck_eggetarian_dish_contains_egg", type_="check")
        batch_op.drop_constraint("ck_dish_dietary_classification", type_="check")
        batch_op.create_check_constraint(
            "ck_dish_dietary_classification",
            "dietary_classification IN ('vegetarian', 'non_vegetarian')",
        )
