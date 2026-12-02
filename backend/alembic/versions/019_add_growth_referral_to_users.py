"""persist a referral token from achievement landing to early user actions"""
from alembic import op
import sqlalchemy as sa

revision = "019"
down_revision = "018"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("growth_referral_code", sa.String(100), nullable=True))
    op.create_index("ix_users_growth_referral_code", "users", ["growth_referral_code"])


def downgrade():
    op.drop_index("ix_users_growth_referral_code", table_name="users")
    op.drop_column("users", "growth_referral_code")
