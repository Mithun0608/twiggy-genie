"""Add per-user recommendation feedback."""

from alembic import op
import sqlalchemy as sa

revision = "0016_recommendation_feedback"
down_revision = "0015_user_favorites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_recommendation_feedback",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("dish_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint(
            "action IN ('like', 'dislike', 'dismiss')",
            name="ck_user_recommendation_feedback_action",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dish_id"], ["dishes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "dish_id", name="uq_user_recommendation_feedback"),
    )
    op.create_index("ix_user_recommendation_feedback_user_id", "user_recommendation_feedback", ["user_id"])
    op.create_index("ix_user_recommendation_feedback_dish_id", "user_recommendation_feedback", ["dish_id"])


def downgrade() -> None:
    op.drop_index("ix_user_recommendation_feedback_dish_id", table_name="user_recommendation_feedback")
    op.drop_index("ix_user_recommendation_feedback_user_id", table_name="user_recommendation_feedback")
    op.drop_table("user_recommendation_feedback")
