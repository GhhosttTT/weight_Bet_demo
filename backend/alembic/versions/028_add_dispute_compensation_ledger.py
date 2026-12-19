"""add dispute compensation ledger entries

Revision ID: 028_add_dispute_compensation_ledger
Revises: 027_add_dispute_refund_fields
"""
from alembic import op
import sqlalchemy as sa

revision = "028_add_dispute_compensation_ledger"
down_revision = "027_add_dispute_refund_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # batch mode keeps SQLite and PostgreSQL migration behavior aligned while
    # making historical settlement fee rows compatible with compensation rows.
    with op.batch_alter_table("platform_ledger_entries", recreate="always") as batch:
        batch.alter_column("settlement_id", existing_type=sa.String(length=36), nullable=True)
        batch.add_column(sa.Column("dispute_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_platform_ledger_entries_dispute_id", "disputes", ["dispute_id"], ["id"]
        )
    op.create_index(
        "ix_platform_ledger_entries_dispute_id",
        "platform_ledger_entries",
        ["dispute_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_platform_ledger_entries_dispute_id", table_name="platform_ledger_entries")
    with op.batch_alter_table("platform_ledger_entries", recreate="always") as batch:
        batch.drop_constraint("fk_platform_ledger_entries_dispute_id", type_="foreignkey")
        batch.drop_column("dispute_id")
        batch.alter_column("settlement_id", existing_type=sa.String(length=36), nullable=False)
