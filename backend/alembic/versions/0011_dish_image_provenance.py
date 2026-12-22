"""Track dataset provenance for dish images."""

from alembic import op
import sqlalchemy as sa

revision = "0011_dish_image_provenance"
down_revision = "0010_catalog_image_urls"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("dishes", sa.Column("image_source", sa.String(length=200), nullable=True))
    op.add_column("dishes", sa.Column("image_category", sa.String(length=120), nullable=True))
    op.add_column("dishes", sa.Column("image_license", sa.String(length=80), nullable=True))
    op.add_column("dishes", sa.Column("image_verified", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column("dishes", sa.Column("image_dataset_id", sa.String(length=300), nullable=True))
    op.create_index("ix_dishes_image_dataset_id", "dishes", ["image_dataset_id"])


def downgrade() -> None:
    op.drop_index("ix_dishes_image_dataset_id", table_name="dishes")
    op.drop_column("dishes", "image_dataset_id")
    op.drop_column("dishes", "image_verified")
    op.drop_column("dishes", "image_license")
    op.drop_column("dishes", "image_category")
    op.drop_column("dishes", "image_source")
