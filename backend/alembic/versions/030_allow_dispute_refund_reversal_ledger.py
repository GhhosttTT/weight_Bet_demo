"""allow reversal entries for failed dispute refunds

Revision ID: 030_dispute_refund_reversal
Revises: 029_add_dispute_refund_method
"""
from alembic import op
import sqlalchemy as sa

revision = "030_dispute_refund_reversal"
down_revision = "029_add_dispute_refund_method"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 028 created this index as unique, but a failed asynchronous refund needs
    # a separate positive reversal entry for the same dispute.
    op.drop_index("ix_platform_ledger_entries_dispute_id", table_name="platform_ledger_entries")
    op.create_index(
        "ix_platform_ledger_entries_dispute_id",
        "platform_ledger_entries",
        ["dispute_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_platform_ledger_entries_dispute_id", table_name="platform_ledger_entries")
    op.create_index(
        "ix_platform_ledger_entries_dispute_id",
        "platform_ledger_entries",
        ["dispute_id"],
        unique=True,
    )
