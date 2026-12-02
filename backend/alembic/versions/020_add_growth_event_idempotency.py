"""add database idempotency keys for one-time growth events"""
from alembic import op
import sqlalchemy as sa


revision = "020"
down_revision = "019"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("growth_events", sa.Column("idempotency_key", sa.String(255), nullable=True))
    op.create_index("ix_growth_events_idempotency_key", "growth_events", ["idempotency_key"], unique=True)


def downgrade():
    op.drop_index("ix_growth_events_idempotency_key", table_name="growth_events")
    op.drop_column("growth_events", "idempotency_key")
