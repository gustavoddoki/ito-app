"""add antifraud fields to ledger

Revision ID: 7a6e1f0c2b44
Revises: 1d3c9b4f8a21
Create Date: 2026-07-09 21:30:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "7a6e1f0c2b44"
down_revision = "1d3c9b4f8a21"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("points_ledger") as batch_op:
        batch_op.add_column(sa.Column("source_ip", sa.String(length=80), nullable=True))
        batch_op.add_column(sa.Column("device_fingerprint", sa.String(length=160), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("points_ledger") as batch_op:
        batch_op.drop_column("device_fingerprint")
        batch_op.drop_column("source_ip")
