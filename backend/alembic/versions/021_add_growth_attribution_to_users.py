"""persist source and campaign through downstream user activation events"""
from alembic import op
import sqlalchemy as sa


revision = "021"
down_revision = "020"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("growth_source", sa.String(50), nullable=True))
    op.add_column("users", sa.Column("growth_campaign", sa.String(100), nullable=True))
    op.create_index("ix_users_growth_source", "users", ["growth_source"])
    op.create_index("ix_users_growth_campaign", "users", ["growth_campaign"])


def downgrade():
    op.drop_index("ix_users_growth_campaign", table_name="users")
    op.drop_index("ix_users_growth_source", table_name="users")
    op.drop_column("users", "growth_campaign")
    op.drop_column("users", "growth_source")
