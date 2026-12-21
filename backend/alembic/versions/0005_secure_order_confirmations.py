"""Add cart versions and single-use order confirmations.

Revision ID: 0005_secure_order_confirmations
Revises: 0004_dish_allergen_information_completeness
"""
import sqlalchemy as sa
from alembic import op

revision = "0005_secure_order_confirmations"
down_revision = "0004_dish_allergen_information_completeness"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "carts",
        sa.Column("version", sa.Integer(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        "ck_cart_version_nonnegative", "carts", "version >= 0"
    )

    op.alter_column(
        "confirmations",
        "order_id",
        existing_type=sa.Uuid(as_uuid=True),
        nullable=True,
    )
    op.add_column("confirmations", sa.Column("user_id", sa.Uuid(as_uuid=True)))
    op.add_column("confirmations", sa.Column("cart_id", sa.Uuid(as_uuid=True)))
    op.add_column("confirmations", sa.Column("cart_version", sa.Integer()))
    op.add_column("confirmations", sa.Column("cart_snapshot", sa.JSON()))
    op.add_column(
        "confirmations",
        sa.Column("confirmed_total", sa.Numeric(10, 2)),
    )
    op.add_column(
        "confirmations",
        sa.Column("expires_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "confirmations",
        sa.Column("used_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "confirmations",
        sa.Column("budget_approved_at", sa.DateTime(timezone=True)),
    )
    op.execute(
        sa.text(
            """
            UPDATE confirmations AS confirmation
            SET user_id = orders.user_id,
                cart_id = orders.cart_id,
                cart_version = 0,
                cart_snapshot = '{}'::json,
                confirmed_total = orders.total,
                expires_at = confirmation.requested_at,
                used_at = COALESCE(confirmation.responded_at, confirmation.requested_at),
                status = CASE
                    WHEN confirmation.status = 'pending' THEN 'confirmed'
                    ELSE confirmation.status
                END
            FROM orders
            WHERE confirmation.order_id = orders.id
            """
        )
    )
    op.alter_column("confirmations", "user_id", nullable=False)
    op.alter_column(
        "confirmations",
        "cart_version",
        server_default="0",
        nullable=False,
    )
    op.alter_column("confirmations", "cart_snapshot", nullable=False)
    op.alter_column("confirmations", "confirmed_total", nullable=False)
    op.alter_column("confirmations", "expires_at", nullable=False)
    op.create_foreign_key(
        "fk_confirmations_user_id_users",
        "confirmations",
        "users",
        ["user_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_confirmations_cart_id_carts",
        "confirmations",
        "carts",
        ["cart_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_confirmations_user_id", "confirmations", ["user_id"])
    op.create_index("ix_confirmations_cart_id", "confirmations", ["cart_id"])
    op.create_index("ix_confirmations_expires_at", "confirmations", ["expires_at"])
    op.create_index(
        "ix_confirmations_user_status_expiry",
        "confirmations",
        ["user_id", "status", "expires_at"],
    )


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM confirmations WHERE order_id IS NULL"))
    op.drop_index("ix_confirmations_user_status_expiry", table_name="confirmations")
    op.drop_index("ix_confirmations_expires_at", table_name="confirmations")
    op.drop_index("ix_confirmations_cart_id", table_name="confirmations")
    op.drop_index("ix_confirmations_user_id", table_name="confirmations")
    op.drop_constraint(
        "fk_confirmations_cart_id_carts", "confirmations", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_confirmations_user_id_users", "confirmations", type_="foreignkey"
    )
    op.drop_column("confirmations", "budget_approved_at")
    op.drop_column("confirmations", "used_at")
    op.drop_column("confirmations", "expires_at")
    op.drop_column("confirmations", "confirmed_total")
    op.drop_column("confirmations", "cart_snapshot")
    op.drop_column("confirmations", "cart_version")
    op.drop_column("confirmations", "cart_id")
    op.drop_column("confirmations", "user_id")
    op.alter_column(
        "confirmations",
        "order_id",
        existing_type=sa.Uuid(as_uuid=True),
        nullable=False,
    )
    op.drop_constraint("ck_cart_version_nonnegative", "carts", type_="check")
    op.drop_column("carts", "version")
