"""add one-time web to app auth handoffs"""
from alembic import op
import sqlalchemy as sa


revision = "022"
down_revision = "021"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "auth_handoffs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_auth_handoffs_user_id", "auth_handoffs", ["user_id"])
    op.create_index("ix_auth_handoffs_code_hash", "auth_handoffs", ["code_hash"], unique=True)
    op.create_index("ix_auth_handoffs_expires_at", "auth_handoffs", ["expires_at"])
    op.create_index("ix_auth_handoffs_consumed_at", "auth_handoffs", ["consumed_at"])


def downgrade():
    op.drop_index("ix_auth_handoffs_consumed_at", table_name="auth_handoffs")
    op.drop_index("ix_auth_handoffs_expires_at", table_name="auth_handoffs")
    op.drop_index("ix_auth_handoffs_code_hash", table_name="auth_handoffs")
    op.drop_index("ix_auth_handoffs_user_id", table_name="auth_handoffs")
    op.drop_table("auth_handoffs")
