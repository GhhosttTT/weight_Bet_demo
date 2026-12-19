"""record dispute refund method and external provider status

Revision ID: 029_add_dispute_refund_method
Revises: 028_add_dispute_compensation_ledger
"""
from alembic import op
import sqlalchemy as sa

revision = "029_add_dispute_refund_method"
down_revision = "028_add_dispute_compensation_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("disputes", sa.Column("refund_method", sa.String(length=30), nullable=True))
    op.add_column("disputes", sa.Column("refund_source_transaction_id", sa.String(length=36), nullable=True))
    op.add_column("disputes", sa.Column("external_refund_id", sa.String(length=255), nullable=True))
    op.add_column("disputes", sa.Column("refund_status", sa.String(length=30), nullable=True))
    op.create_index("ix_disputes_refund_source_transaction_id", "disputes", ["refund_source_transaction_id"])
    op.create_index("ix_disputes_external_refund_id", "disputes", ["external_refund_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_disputes_external_refund_id", table_name="disputes")
    op.drop_index("ix_disputes_refund_source_transaction_id", table_name="disputes")
    op.drop_column("disputes", "refund_status")
    op.drop_column("disputes", "external_refund_id")
    op.drop_column("disputes", "refund_source_transaction_id")
    op.drop_column("disputes", "refund_method")
