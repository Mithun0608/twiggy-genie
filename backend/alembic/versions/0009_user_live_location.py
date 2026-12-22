"""Store a user's explicitly shared delivery location."""

from alembic import op
import sqlalchemy as sa

revision = "0009_user_live_location"
down_revision = "0008_user_llm_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("current_latitude", sa.Numeric(9, 6), nullable=True))
    op.add_column("user_profiles", sa.Column("current_longitude", sa.Numeric(9, 6), nullable=True))
    op.add_column("user_profiles", sa.Column("location_accuracy_m", sa.Numeric(10, 2), nullable=True))
    op.add_column("user_profiles", sa.Column("location_detected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("user_profiles", sa.Column("location_address", sa.String(length=500), nullable=True))
    op.add_column("user_profiles", sa.Column("location_city", sa.String(length=100), nullable=True))
    op.add_column("user_profiles", sa.Column("location_state", sa.String(length=100), nullable=True))
    op.add_column("user_profiles", sa.Column("location_postal_code", sa.String(length=24), nullable=True))


def downgrade() -> None:
    for column in ("location_postal_code", "location_state", "location_city", "location_address",
                   "location_detected_at", "location_accuracy_m", "current_longitude", "current_latitude"):
        op.drop_column("user_profiles", column)
