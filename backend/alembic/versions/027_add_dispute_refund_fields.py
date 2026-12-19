"""add dispute refund audit fields

Revision ID: 027_add_dispute_refund_fields
Revises: 026_add_invitation_delivery_status
"""
from alembic import op
import sqlalchemy as sa

revision = "027_add_dispute_refund_fields"
down_revision = "026_add_invitation_delivery_status"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("disputes", sa.Column("refund_amount", sa.Numeric(12, 2), nullable=True))
    op.add_column("disputes", sa.Column("refund_transaction_id", sa.String(length=36), nullable=True))
    op.create_index("ix_disputes_refund_transaction_id", "disputes", ["refund_transaction_id"], unique=True)
    op.add_column("disputes", sa.Column("refund_reason", sa.Text(), nullable=True))
    op.add_column("disputes", sa.Column("refunded_by", sa.String(length=36), nullable=True))
    op.add_column("disputes", sa.Column("refunded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("disputes", "refunded_at")
    op.drop_column("disputes", "refunded_by")
    op.drop_column("disputes", "refund_reason")
    op.drop_index("ix_disputes_refund_transaction_id", table_name="disputes")
    op.drop_column("disputes", "refund_transaction_id")
    op.drop_column("disputes", "refund_amount")
