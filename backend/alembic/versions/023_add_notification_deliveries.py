"""add scheduled notification delivery state

Revision ID: 023_add_notification_deliveries
Revises: 022
"""
from alembic import op
import sqlalchemy as sa


revision = "023_add_notification_deliveries"
down_revision = "022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("plan_id", sa.String(), nullable=False),
        sa.Column("notification_type", sa.String(), nullable=False),
        sa.Column("delivery_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(["plan_id"], ["betting_plans.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "user_id", "plan_id", "notification_type", "delivery_date",
            name="uq_notification_delivery_day",
        ),
    )
    op.create_index("ix_notification_deliveries_user_id", "notification_deliveries", ["user_id"])
    op.create_index("ix_notification_deliveries_plan_id", "notification_deliveries", ["plan_id"])
    op.create_index("ix_notification_deliveries_delivery_date", "notification_deliveries", ["delivery_date"])


def downgrade() -> None:
    op.drop_index("ix_notification_deliveries_delivery_date", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_plan_id", table_name="notification_deliveries")
    op.drop_index("ix_notification_deliveries_user_id", table_name="notification_deliveries")
    op.drop_table("notification_deliveries")
