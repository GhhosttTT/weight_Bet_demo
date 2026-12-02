"""replace public plan sharing with per-user settled achievement shares"""
from alembic import op
import sqlalchemy as sa

revision = "018"
down_revision = "017"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_column("betting_plans", "share_enabled")
    op.create_table(
        "achievement_shares",
        sa.Column("id", sa.String(36), nullable=False),
        sa.Column("plan_id", sa.String(36), nullable=False),
        sa.Column("user_id", sa.String(36), nullable=False),
        sa.Column("share_token", sa.String(64), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["plan_id"], ["betting_plans.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("plan_id", "user_id", name="uq_achievement_share_plan_user"),
        sa.UniqueConstraint("share_token"),
    )
    op.create_index("ix_achievement_shares_share_token", "achievement_shares", ["share_token"], unique=True)
    op.create_index("ix_achievement_shares_plan_user", "achievement_shares", ["plan_id", "user_id"])


def downgrade():
    op.drop_table("achievement_shares")
    op.add_column("betting_plans", sa.Column("share_enabled", sa.Boolean(), server_default=sa.text("0"), nullable=False))
