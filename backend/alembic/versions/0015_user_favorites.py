"""Add user-scoped dish and restaurant favourites."""

from alembic import op
import sqlalchemy as sa

revision = "0015_user_favorites"
down_revision = "0014_dish_full_text_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_favorite_dishes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "dish_id", name="uq_user_favorite_dish"),
    )
    op.create_index("ix_user_favorite_dishes_user_id", "user_favorite_dishes", ["user_id"])
    op.create_index("ix_user_favorite_dishes_dish_id", "user_favorite_dishes", ["dish_id"])

    op.create_table(
        "user_favorite_restaurants",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "restaurant_id", name="uq_user_favorite_restaurant"),
    )
    op.create_index("ix_user_favorite_restaurants_user_id", "user_favorite_restaurants", ["user_id"])
    op.create_index("ix_user_favorite_restaurants_restaurant_id", "user_favorite_restaurants", ["restaurant_id"])


def downgrade() -> None:
    op.drop_index("ix_user_favorite_restaurants_restaurant_id", table_name="user_favorite_restaurants")
    op.drop_index("ix_user_favorite_restaurants_user_id", table_name="user_favorite_restaurants")
    op.drop_table("user_favorite_restaurants")
    op.drop_index("ix_user_favorite_dishes_dish_id", table_name="user_favorite_dishes")
    op.drop_index("ix_user_favorite_dishes_user_id", table_name="user_favorite_dishes")
    op.drop_table("user_favorite_dishes")
