"""Add per-user LLM selection preferences."""

from alembic import op
import sqlalchemy as sa

revision = "0008_user_llm_preferences"
down_revision = "0007_eggetarian_diet"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("llm_provider", sa.String(length=24), nullable=True))
    op.add_column("user_profiles", sa.Column("llm_mode", sa.String(length=12), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "llm_mode")
    op.drop_column("user_profiles", "llm_provider")
