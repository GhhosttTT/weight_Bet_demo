"""add secure invitation tokens

Revision ID: 025_add_invitation_tokens
Revises: 024_add_achievement_share_display_mode
"""
from alembic import op
import sqlalchemy as sa
import secrets
from datetime import datetime, timedelta, timezone


revision = "025_add_invitation_tokens"
down_revision = "024_add_achievement_share_display_mode"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("invitations", sa.Column("invite_token", sa.String(length=64), nullable=True))
    op.add_column("invitations", sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True))
    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, sent_at FROM invitations WHERE invite_token IS NULL")).fetchall()
    for row in rows:
        sent_at = row[1] or datetime.now(timezone.utc)
        bind.execute(
            sa.text("UPDATE invitations SET invite_token=:token, expires_at=:expires_at WHERE id=:id"),
            {"id": row[0], "token": secrets.token_urlsafe(32), "expires_at": sent_at + timedelta(days=7)},
        )
    op.alter_column("invitations", "invite_token", nullable=False)
    op.alter_column("invitations", "expires_at", nullable=False)
    op.create_index("ix_invitations_invite_token", "invitations", ["invite_token"], unique=True)
    op.create_index("ix_invitations_expires_at", "invitations", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_invitations_expires_at", table_name="invitations")
    op.drop_index("ix_invitations_invite_token", table_name="invitations")
    op.drop_column("invitations", "expires_at")
    op.drop_column("invitations", "invite_token")
