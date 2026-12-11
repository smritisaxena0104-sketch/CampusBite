"""Add order states for the delivery lifecycle.

Revision ID: 20261211_0002
Revises: 20261211_0001
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261211_0002"
down_revision: Union[str, None] = "20261211_0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LEGACY_ORDER_STATUSES = (
    "pending",
    "accepted",
    "rejected",
    "preparing",
    "ready",
    "out_for_delivery",
    "completed",
    "cancelled",
)
_ADDED_ORDER_STATUSES = ("new", "assigned", "delivered")


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for value in _ADDED_ORDER_STATUSES:
            op.execute(f"ALTER TYPE order_status ADD VALUE IF NOT EXISTS '{value}'")

    op.alter_column(
        "orders",
        "status",
        existing_type=postgresql.ENUM(
            *_LEGACY_ORDER_STATUSES,
            *_ADDED_ORDER_STATUSES,
            name="order_status",
            create_type=False,
        ),
        existing_nullable=False,
        existing_server_default=sa.text("'pending'"),
        server_default=sa.text("'new'"),
    )


def downgrade() -> None:
    op.alter_column(
        "orders",
        "status",
        existing_type=postgresql.ENUM(
            *_LEGACY_ORDER_STATUSES,
            *_ADDED_ORDER_STATUSES,
            name="order_status",
            create_type=False,
        ),
        existing_nullable=False,
        existing_server_default=sa.text("'new'"),
        server_default=None,
    )
    op.execute(
        "CREATE TYPE order_status_legacy AS ENUM "
        "('pending', 'accepted', 'rejected', 'preparing', 'ready', "
        "'out_for_delivery', 'completed', 'cancelled')"
    )
    op.execute(
        "ALTER TABLE orders ALTER COLUMN status TYPE order_status_legacy USING "
        "(CASE status::text "
        "WHEN 'new' THEN 'pending' "
        "WHEN 'assigned' THEN 'accepted' "
        "WHEN 'delivered' THEN 'completed' "
        "ELSE status::text END)::order_status_legacy"
    )
    op.execute("DROP TYPE order_status")
    op.execute("ALTER TYPE order_status_legacy RENAME TO order_status")
    op.alter_column(
        "orders",
        "status",
        existing_type=postgresql.ENUM(
            *_LEGACY_ORDER_STATUSES,
            name="order_status",
            create_type=False,
        ),
        existing_nullable=False,
        server_default=sa.text("'pending'"),
    )
