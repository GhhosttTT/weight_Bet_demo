"""add dispute review SLA deadline

Revision ID: 031_add_dispute_sla
Revises: 030_dispute_refund_reversal
"""
from alembic import op
import sqlalchemy as sa

revision = "031_add_dispute_sla"
down_revision = "030_dispute_refund_reversal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("disputes", sa.Column("review_due_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_disputes_review_due_at", "disputes", ["review_due_at"])


def downgrade() -> None:
    op.drop_index("ix_disputes_review_due_at", table_name="disputes")
    op.drop_column("disputes", "review_due_at")
