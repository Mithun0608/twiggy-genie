"""Add order lifecycle states and backfill the current status event.

Revision ID: 0006_order_lifecycle
Revises: 0005_secure_order_confirmations
"""
import sqlalchemy as sa
from alembic import op

revision = "0006_order_lifecycle"
down_revision = "0005_secure_order_confirmations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_order_status", "orders", type_="check")
    op.execute(
        sa.text(
            """
            UPDATE orders
            SET status = CASE status
                WHEN 'pending' THEN 'placed'
                WHEN 'confirmed' THEN 'accepted'
                ELSE status
            END
            """
        )
    )
    op.create_check_constraint(
        "ck_order_status",
        "orders",
        "status IN ('placed', 'accepted', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')",
    )

    op.execute(
        sa.text(
            """
            INSERT INTO order_events
                (id, order_id, event_type, details, actor_user_id, created_at)
            SELECT
                (md5(orders.id::text || '\\:lifecycle-baseline'))::uuid,
                orders.id,
                'status_transition',
                json_build_object(
                    'from_status', NULL,
                    'to_status', orders.status,
                    'source', 'migration'
                ),
                NULL,
                CASE WHEN orders.status = 'placed'
                    THEN orders.created_at
                    ELSE orders.updated_at
                END
            FROM orders
            WHERE NOT EXISTS (
                SELECT 1 FROM order_events
                WHERE order_events.order_id = orders.id
                  AND order_events.event_type = 'status_transition'
            )
            """
        )
    )
    op.execute(
        sa.text(
            """
            INSERT INTO audit_logs
                (id, actor_user_id, action, entity_type, entity_id, details, created_at)
            SELECT
                (md5(orders.id::text || '\\:lifecycle-audit'))::uuid,
                NULL,
                'order.status_transition',
                'order',
                orders.id::text,
                json_build_object(
                    'from_status', NULL,
                    'to_status', orders.status,
                    'source', 'migration'
                ),
                CASE WHEN orders.status = 'placed'
                    THEN orders.created_at
                    ELSE orders.updated_at
                END
            FROM orders
            WHERE NOT EXISTS (
                SELECT 1 FROM audit_logs
                WHERE audit_logs.entity_type = 'order'
                  AND audit_logs.entity_id = orders.id::text
                  AND audit_logs.action = 'order.status_transition'
            )
            """
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            """
            DELETE FROM order_events
            WHERE event_type = 'status_transition'
              AND details->>'source' = 'migration'
            """
        )
    )
    op.execute(
        sa.text(
            """
            DELETE FROM audit_logs
            WHERE action = 'order.status_transition'
              AND details->>'source' = 'migration'
            """
        )
    )
    op.drop_constraint("ck_order_status", "orders", type_="check")
    op.execute(
        sa.text(
            """
            UPDATE orders
            SET status = CASE status
                WHEN 'placed' THEN 'pending'
                WHEN 'accepted' THEN 'confirmed'
                ELSE status
            END
            """
        )
    )
    op.create_check_constraint(
        "ck_order_status",
        "orders",
        "status IN ('pending', 'confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')",
    )
