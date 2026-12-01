"""add growth events and explicit plan sharing consent"""
from alembic import op
import sqlalchemy as sa

revision = "017"
down_revision = "016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("betting_plans", sa.Column("share_enabled", sa.Boolean(), server_default=sa.text("0"), nullable=False))
    op.create_table(
        "growth_events",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=True),
        sa.Column("event_name", sa.String(50), nullable=False),
        sa.Column("source", sa.String(50), nullable=True),
        sa.Column("campaign", sa.String(100), nullable=True),
        sa.Column("referral_code", sa.String(100), nullable=True),
        sa.Column("anonymous_id", sa.String(100), nullable=True),
        sa.Column("metadata", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    for name, columns in {
        "ix_growth_events_user_id": ["user_id"], "ix_growth_events_event_name": ["event_name"],
        "ix_growth_events_source": ["source"], "ix_growth_events_campaign": ["campaign"],
        "ix_growth_events_referral_code": ["referral_code"], "ix_growth_events_anonymous_id": ["anonymous_id"],
        "ix_growth_events_created_at": ["created_at"],
    }.items():
        op.create_index(name, "growth_events", columns)


def downgrade():
    op.drop_table("growth_events")
    op.drop_column("betting_plans", "share_enabled")
