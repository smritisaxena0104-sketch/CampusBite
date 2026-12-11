"""Prevent duplicate owner reminders for an order.

Revision ID: 20261211_0004
Revises: 20261211_0003
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0004"
down_revision: Union[str, None] = "20261211_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_admin_reminders_order_once",
        "admin_reminders",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("order_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_admin_reminders_order_once",
        table_name="admin_reminders",
    )
