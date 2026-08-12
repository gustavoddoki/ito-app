"""add fiscal claims

Revision ID: c82f6d4a910e
Revises: 7a6e1f0c2b44
Create Date: 2026-07-10 10:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "c82f6d4a910e"
down_revision = "7a6e1f0c2b44"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customers") as batch_op:
        batch_op.add_column(sa.Column("cpf_hash", sa.String(length=64), nullable=True))
        batch_op.add_column(sa.Column("cpf_last4", sa.String(length=4), nullable=True))
        batch_op.create_index("ix_customers_cpf_hash", ["cpf_hash"], unique=False)

    with op.batch_alter_table("reward_rules") as batch_op:
        batch_op.add_column(sa.Column("min_spend_amount_cents", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("max_points_per_invoice", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("submission_window_days", sa.Integer(), nullable=False, server_default="7"))
        batch_op.add_column(sa.Column("requires_cpf", sa.Boolean(), nullable=False, server_default=sa.false()))

    op.create_table(
        "organization_fiscal_identities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("loyalty_program_id", sa.String(length=36), nullable=False),
        sa.Column("cnpj", sa.String(length=14), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=False),
        sa.Column("uf", sa.String(length=2), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["loyalty_program_id"], ["loyalty_programs.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("cnpj", name="uq_fiscal_identity_cnpj"),
    )
    op.create_table(
        "fiscal_claims",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("access_key", sa.String(length=44), nullable=False),
        sa.Column("access_key_hash", sa.String(length=64), nullable=False),
        sa.Column("encrypted_qr_payload", sa.Text(), nullable=True),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=True),
        sa.Column("loyalty_program_id", sa.String(length=36), nullable=True),
        sa.Column("issuer_cnpj", sa.String(length=14), nullable=False),
        sa.Column("uf", sa.String(length=2), nullable=False),
        sa.Column("document_model", sa.String(length=2), nullable=False),
        sa.Column("environment", sa.String(length=20), nullable=False),
        sa.Column("source_url_host", sa.String(length=255), nullable=False),
        sa.Column("total_amount_cents", sa.Integer(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fiscal_status", sa.String(length=40), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("rejection_code", sa.String(length=80), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("points_amount", sa.Integer(), nullable=True),
        sa.Column("ledger_id", sa.String(length=36), nullable=True),
        sa.Column("onchain_transaction_id", sa.String(length=36), nullable=True),
        sa.Column("device_fingerprint", sa.String(length=160), nullable=True),
        sa.Column("source_ip", sa.String(length=80), nullable=True),
        sa.Column("validation_attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["ledger_id"], ["points_ledger.id"]),
        sa.ForeignKeyConstraint(["loyalty_program_id"], ["loyalty_programs.id"]),
        sa.ForeignKeyConstraint(["onchain_transaction_id"], ["onchain_transactions.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("access_key", name="uq_fiscal_claim_access_key"),
        sa.UniqueConstraint("ledger_id", name="uq_fiscal_claim_ledger"),
        sa.UniqueConstraint("onchain_transaction_id", name="uq_fiscal_claim_onchain_tx"),
    )
    op.create_index("ix_fiscal_claims_access_key_hash", "fiscal_claims", ["access_key_hash"], unique=False)
    op.create_index("ix_fiscal_claims_device_fingerprint", "fiscal_claims", ["device_fingerprint"], unique=False)
    op.create_index("ix_fiscal_claims_issuer_cnpj", "fiscal_claims", ["issuer_cnpj"], unique=False)
    op.create_index("ix_fiscal_claims_status", "fiscal_claims", ["status"], unique=False)
    op.create_index("ix_fiscal_claims_uf", "fiscal_claims", ["uf"], unique=False)
    op.create_table(
        "fiscal_validation_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("fiscal_claim_id", sa.String(length=36), nullable=False),
        sa.Column("adapter", sa.String(length=120), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("result", sa.String(length=40), nullable=False),
        sa.Column("http_status", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.String(length=80), nullable=True),
        sa.Column("evidence_hash", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["fiscal_claim_id"], ["fiscal_claims.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fiscal_claim_id", "attempt_number", name="uq_fiscal_attempt_number"),
    )


def downgrade() -> None:
    op.drop_table("fiscal_validation_attempts")
    op.drop_index("ix_fiscal_claims_uf", table_name="fiscal_claims")
    op.drop_index("ix_fiscal_claims_status", table_name="fiscal_claims")
    op.drop_index("ix_fiscal_claims_issuer_cnpj", table_name="fiscal_claims")
    op.drop_index("ix_fiscal_claims_device_fingerprint", table_name="fiscal_claims")
    op.drop_index("ix_fiscal_claims_access_key_hash", table_name="fiscal_claims")
    op.drop_table("fiscal_claims")
    op.drop_table("organization_fiscal_identities")
    with op.batch_alter_table("reward_rules") as batch_op:
        batch_op.drop_column("requires_cpf")
        batch_op.drop_column("submission_window_days")
        batch_op.drop_column("max_points_per_invoice")
        batch_op.drop_column("min_spend_amount_cents")
    with op.batch_alter_table("customers") as batch_op:
        batch_op.drop_index("ix_customers_cpf_hash")
        batch_op.drop_column("cpf_last4")
        batch_op.drop_column("cpf_hash")
