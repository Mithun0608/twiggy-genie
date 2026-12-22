"""Add restaurant image provenance fields."""

from alembic import op
import sqlalchemy as sa

revision = "0012_restaurant_image_provenance"
down_revision = "0011_dish_image_provenance"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("image_source", sa.String(200), nullable=True))
    op.add_column("restaurants", sa.Column("image_category", sa.String(120), nullable=True))
    op.add_column("restaurants", sa.Column("image_license", sa.String(80), nullable=True))
    op.add_column("restaurants", sa.Column("image_verified", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("restaurants", sa.Column("image_dataset_id", sa.String(300), nullable=True))
    op.create_index("ix_restaurants_image_dataset_id", "restaurants", ["image_dataset_id"])


def downgrade() -> None:
    op.drop_index("ix_restaurants_image_dataset_id", table_name="restaurants")
    op.drop_column("restaurants", "image_dataset_id")
    op.drop_column("restaurants", "image_verified")
    op.drop_column("restaurants", "image_license")
    op.drop_column("restaurants", "image_category")
    op.drop_column("restaurants", "image_source")
