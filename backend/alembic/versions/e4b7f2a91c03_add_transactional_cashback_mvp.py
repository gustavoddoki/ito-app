"""add transactional cashback mvp

Revision ID: e4b7f2a91c03
Revises: c82f6d4a910e
Create Date: 2026-07-16 12:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "e4b7f2a91c03"
down_revision = "c82f6d4a910e"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("customers") as batch_op:
        batch_op.add_column(sa.Column("status", sa.String(length=40), nullable=False, server_default="active"))

    with op.batch_alter_table("organizations") as batch_op:
        batch_op.add_column(sa.Column("status", sa.String(length=40), nullable=False, server_default="approved"))
        batch_op.add_column(sa.Column("timezone", sa.String(length=80), nullable=False, server_default="America/Sao_Paulo"))
        batch_op.create_index("ix_organizations_status", ["status"], unique=False)

    with op.batch_alter_table("loyalty_programs") as batch_op:
        batch_op.add_column(sa.Column("cashback_rate_bps", sa.Integer(), nullable=False, server_default="500"))
        batch_op.add_column(sa.Column("tokens_per_real", sa.Integer(), nullable=False, server_default="100"))
        batch_op.add_column(sa.Column("max_redemption_bps", sa.Integer(), nullable=False, server_default="3000"))
        batch_op.add_column(sa.Column("minimum_purchase_cents", sa.Integer(), nullable=False, server_default="0"))
        batch_op.create_unique_constraint("uq_loyalty_program_organization", ["organization_id"])

    with op.batch_alter_table("wallet_balances") as batch_op:
        batch_op.add_column(sa.Column("reserved_balance", sa.Integer(), nullable=False, server_default="0"))
        batch_op.add_column(sa.Column("version", sa.Integer(), nullable=False, server_default="0"))

    with op.batch_alter_table("points_ledger") as batch_op:
        batch_op.add_column(sa.Column("transaction_type", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("reference_type", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("reference_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("direction", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("balance_before", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("balance_after", sa.Integer(), nullable=True))

    with op.batch_alter_table("onchain_transactions") as batch_op:
        batch_op.add_column(sa.Column("operation_key", sa.String(length=160), nullable=True))
        batch_op.create_unique_constraint("uq_onchain_operation_key", ["operation_key"])

    op.create_table(
        "auth_challenges",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("refresh_token_hash", sa.String(length=64), nullable=False),
        sa.Column("device_id", sa.String(length=160), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("refresh_token_hash"),
    )
    op.create_table(
        "purchases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("location_id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=True),
        sa.Column("external_reference", sa.String(length=160), nullable=False),
        sa.Column("gross_amount_cents", sa.Integer(), nullable=False),
        sa.Column("token_discount_cents", sa.Integer(), nullable=False),
        sa.Column("ineligible_amount_cents", sa.Integer(), nullable=False),
        sa.Column("cash_amount_cents", sa.Integer(), nullable=False),
        sa.Column("eligible_cashback_cents", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("purchased_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["location_id"], ["organization_locations.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("organization_id", "external_reference", name="uq_purchase_external_reference"),
    )
    op.create_index("ix_purchases_organization_id", "purchases", ["organization_id"], unique=False)
    op.create_index("ix_purchases_status", "purchases", ["status"], unique=False)
    op.create_table(
        "purchase_qr_codes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("purchase_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("nonce", sa.String(length=80), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("signature", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("nonce", name="uq_purchase_qr_nonce"),
        sa.UniqueConstraint("purchase_id", name="uq_purchase_qr_purchase"),
    )
    op.create_index("ix_purchase_qr_codes_status", "purchase_qr_codes", ["status"], unique=False)
    op.create_table(
        "cashback_transactions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("purchase_id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("loyalty_program_id", sa.String(length=36), nullable=False),
        sa.Column("cashback_rate_bps", sa.Integer(), nullable=False),
        sa.Column("eligible_amount_cents", sa.Integer(), nullable=False),
        sa.Column("token_amount", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("onchain_transaction_id", sa.String(length=36), nullable=True),
        sa.Column("ledger_id", sa.String(length=36), nullable=False),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("failure_code", sa.String(length=80), nullable=True),
        sa.Column("risk_score", sa.Integer(), nullable=False),
        sa.Column("risk_level", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["ledger_id"], ["points_ledger.id"]),
        sa.ForeignKeyConstraint(["loyalty_program_id"], ["loyalty_programs.id"]),
        sa.ForeignKeyConstraint(["onchain_transaction_id"], ["onchain_transactions.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_cashback_idempotency"),
        sa.UniqueConstraint("ledger_id"),
        sa.UniqueConstraint("purchase_id", name="uq_cashback_purchase"),
    )
    op.create_index("ix_cashback_transactions_customer_id", "cashback_transactions", ["customer_id"], unique=False)
    op.create_index("ix_cashback_transactions_status", "cashback_transactions", ["status"], unique=False)
    op.create_table(
        "token_redemptions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("organization_id", sa.String(length=36), nullable=False),
        sa.Column("loyalty_program_id", sa.String(length=36), nullable=False),
        sa.Column("purchase_id", sa.String(length=36), nullable=True),
        sa.Column("requested_token_amount", sa.Integer(), nullable=False),
        sa.Column("approved_token_amount", sa.Integer(), nullable=False),
        sa.Column("benefit_amount_cents", sa.Integer(), nullable=False),
        sa.Column("purchase_amount_cents", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("qr_nonce", sa.String(length=80), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("onchain_transaction_id", sa.String(length=36), nullable=True),
        sa.Column("ledger_id", sa.String(length=36), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["ledger_id"], ["points_ledger.id"]),
        sa.ForeignKeyConstraint(["loyalty_program_id"], ["loyalty_programs.id"]),
        sa.ForeignKeyConstraint(["onchain_transaction_id"], ["onchain_transactions.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["purchase_id"], ["purchases.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_token_redemption_idempotency"),
        sa.UniqueConstraint("ledger_id"),
        sa.UniqueConstraint("qr_nonce"),
    )
    op.create_index("ix_token_redemptions_customer_id", "token_redemptions", ["customer_id"], unique=False)
    op.create_index("ix_token_redemptions_status", "token_redemptions", ["status"], unique=False)
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("aggregate_type", sa.String(length=80), nullable=False),
        sa.Column("aggregate_id", sa.String(length=36), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_type", "aggregate_id", name="uq_outbox_operation"),
    )
    op.create_index("ix_outbox_events_event_type", "outbox_events", ["event_type"], unique=False)
    op.create_index("ix_outbox_events_status", "outbox_events", ["status"], unique=False)
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("actor_type", sa.String(length=40), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("action", sa.String(length=120), nullable=False),
        sa.Column("entity_type", sa.String(length=80), nullable=False),
        sa.Column("entity_id", sa.String(length=36), nullable=False),
        sa.Column("before_data", sa.Text(), nullable=True),
        sa.Column("after_data", sa.Text(), nullable=True),
        sa.Column("ip_address", sa.String(length=80), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_logs_action", "audit_logs", ["action"], unique=False)
    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("body", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_notifications_customer_id", "notifications", ["customer_id"], unique=False)
    op.create_index("ix_notifications_event_type", "notifications", ["event_type"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_notifications_event_type", table_name="notifications")
    op.drop_index("ix_notifications_customer_id", table_name="notifications")
    op.drop_table("notifications")
    op.drop_index("ix_audit_logs_action", table_name="audit_logs")
    op.drop_table("audit_logs")
    op.drop_index("ix_outbox_events_status", table_name="outbox_events")
    op.drop_index("ix_outbox_events_event_type", table_name="outbox_events")
    op.drop_table("outbox_events")
    op.drop_index("ix_token_redemptions_status", table_name="token_redemptions")
    op.drop_index("ix_token_redemptions_customer_id", table_name="token_redemptions")
    op.drop_table("token_redemptions")
    op.drop_index("ix_cashback_transactions_status", table_name="cashback_transactions")
    op.drop_index("ix_cashback_transactions_customer_id", table_name="cashback_transactions")
    op.drop_table("cashback_transactions")
    op.drop_index("ix_purchase_qr_codes_status", table_name="purchase_qr_codes")
    op.drop_table("purchase_qr_codes")
    op.drop_index("ix_purchases_status", table_name="purchases")
    op.drop_index("ix_purchases_organization_id", table_name="purchases")
    op.drop_table("purchases")
    op.drop_table("auth_sessions")
    op.drop_table("auth_challenges")
    with op.batch_alter_table("points_ledger") as batch_op:
        for column in ("balance_after", "balance_before", "direction", "reference_id", "reference_type", "transaction_type"):
            batch_op.drop_column(column)
    with op.batch_alter_table("onchain_transactions") as batch_op:
        batch_op.drop_constraint("uq_onchain_operation_key", type_="unique")
        batch_op.drop_column("operation_key")
    with op.batch_alter_table("wallet_balances") as batch_op:
        batch_op.drop_column("version")
        batch_op.drop_column("reserved_balance")
    with op.batch_alter_table("loyalty_programs") as batch_op:
        batch_op.drop_constraint("uq_loyalty_program_organization", type_="unique")
        batch_op.drop_column("minimum_purchase_cents")
        batch_op.drop_column("max_redemption_bps")
        batch_op.drop_column("tokens_per_real")
        batch_op.drop_column("cashback_rate_bps")
    with op.batch_alter_table("organizations") as batch_op:
        batch_op.drop_index("ix_organizations_status")
        batch_op.drop_column("timezone")
        batch_op.drop_column("status")
    with op.batch_alter_table("customers") as batch_op:
        batch_op.drop_column("status")
