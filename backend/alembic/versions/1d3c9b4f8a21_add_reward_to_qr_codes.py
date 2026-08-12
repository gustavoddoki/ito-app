"""add reward link to qr codes

Revision ID: 1d3c9b4f8a21
Revises: 9af2dfd66de6
Create Date: 2026-07-09 20:10:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "1d3c9b4f8a21"
down_revision = "9af2dfd66de6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("qr_codes") as batch_op:
        batch_op.add_column(sa.Column("reward_id", sa.String(length=36), nullable=True))
        batch_op.create_foreign_key("fk_qr_codes_reward_id_rewards", "rewards", ["reward_id"], ["id"])


def downgrade() -> None:
    with op.batch_alter_table("qr_codes") as batch_op:
        batch_op.drop_constraint("fk_qr_codes_reward_id_rewards", type_="foreignkey")
        batch_op.drop_column("reward_id")
