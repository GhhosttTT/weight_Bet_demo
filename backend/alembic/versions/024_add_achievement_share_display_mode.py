"""add privacy mode to achievement shares

Revision ID: 024_add_achievement_share_display_mode
Revises: 023_add_notification_deliveries
"""
from alembic import op
import sqlalchemy as sa


revision = "024_add_achievement_share_display_mode"
down_revision = "023_add_notification_deliveries"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "achievement_shares",
        sa.Column("display_mode", sa.String(length=20), nullable=False, server_default="metric"),
    )


def downgrade() -> None:
    op.drop_column("achievement_shares", "display_mode")
