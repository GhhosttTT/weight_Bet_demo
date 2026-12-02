"""add invitation delivery status

Revision ID: 026_add_invitation_delivery_status
Revises: 025_add_invitation_tokens
"""
from alembic import op
import sqlalchemy as sa


revision = "026_add_invitation_delivery_status"
down_revision = "025_add_invitation_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "invitations",
        sa.Column("delivery_status", sa.String(length=30), nullable=False, server_default="link_generated"),
    )
    op.add_column("invitations", sa.Column("delivery_attempted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("invitations", sa.Column("delivery_error", sa.String(length=500), nullable=True))
    op.alter_column("invitations", "delivery_status", server_default=None)


def downgrade() -> None:
    op.drop_column("invitations", "delivery_error")
    op.drop_column("invitations", "delivery_attempted_at")
    op.drop_column("invitations", "delivery_status")
