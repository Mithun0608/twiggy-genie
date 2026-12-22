"""Add image URLs to restaurants and dishes."""

from alembic import op
import sqlalchemy as sa

revision = "0010_catalog_image_urls"
down_revision = "0009_user_live_location"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("restaurants", sa.Column("image_url", sa.String(length=1000), nullable=True))
    op.add_column("dishes", sa.Column("image_url", sa.String(length=1000), nullable=True))


def downgrade() -> None:
    op.drop_column("dishes", "image_url")
    op.drop_column("restaurants", "image_url")
