"""Add payment and refund metadata and uniqueness guards.

Revision ID: 20261211_0003
Revises: 20261211_0002
Create Date: 2026-12-11
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20261211_0003"
down_revision: Union[str, None] = "20261211_0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "payment_ledger",
        sa.Column("reason", sa.Text(), nullable=True),
    )
    op.add_column(
        "payment_ledger",
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "uq_payment_ledger_single_charge_per_order",
        "payment_ledger",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'charge'"),
    )
    op.create_index(
        "uq_payment_ledger_single_pending_refund_per_order",
        "payment_ledger",
        ["order_id"],
        unique=True,
        postgresql_where=sa.text("entry_type = 'refund' AND status = 'pending'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_payment_ledger_single_pending_refund_per_order",
        table_name="payment_ledger",
    )
    op.drop_index(
        "uq_payment_ledger_single_charge_per_order",
        table_name="payment_ledger",
    )
    op.drop_column("payment_ledger", "updated_at")
    op.drop_column("payment_ledger", "reason")
