"""add double entry ledger

Revision ID: b9d4c6f71a20
Revises: e4b7f2a91c03
Create Date: 2026-07-16 16:00:00.000000
"""

from alembic import op
import sqlalchemy as sa


revision = "b9d4c6f71a20"
down_revision = "e4b7f2a91c03"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assets",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("code", sa.String(80), nullable=False, unique=True),
        sa.Column("asset_type", sa.String(40), nullable=False),
        sa.Column("decimals", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("solana_mint_address", sa.String(128), unique=True),
        sa.Column("token_program", sa.String(20)),
        sa.Column("status", sa.String(40), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("decimals BETWEEN 0 AND 18", name="ck_asset_decimals"),
    )
    with op.batch_alter_table("organizations") as batch:
        batch.add_column(sa.Column("document_hash", sa.String(64)))
        batch.create_unique_constraint("uq_organization_document_hash", ["document_hash"])
        batch.create_index("ix_organizations_document_hash", ["document_hash"])
    with op.batch_alter_table("loyalty_programs") as batch:
        batch.drop_constraint("uq_loyalty_program_organization", type_="unique")
        batch.add_column(sa.Column("asset_id", sa.String(36), nullable=True))
        batch.add_column(sa.Column("vault_token_account_address", sa.String(128), nullable=True))
        batch.add_column(sa.Column("config_version", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("settlement_mode", sa.String(20), nullable=False, server_default="aggregated"))
        batch.add_column(sa.Column("settlement_paused", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.create_foreign_key("fk_loyalty_program_asset", "assets", ["asset_id"], ["id"])
        batch.create_unique_constraint("uq_program_vault_token_account", ["vault_token_account_address"])

    op.create_table(
        "ledger_accounts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("scope_key", sa.String(260), nullable=False, unique=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), index=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), index=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), index=True),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False, index=True),
        sa.Column("account_type", sa.String(60), nullable=False, index=True),
        sa.Column("allow_negative", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("status", sa.String(40), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "business_operations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("operation_type", sa.String(60), nullable=False, index=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), index=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), index=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), index=True),
        sa.Column("external_reference", sa.String(200)),
        sa.Column("idempotency_key", sa.String(200), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="pending", index=True),
        sa.Column("metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("organization_id", "idempotency_key", name="uq_business_operation_idempotency"),
    )
    op.create_table(
        "solana_transaction_intents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("operation_id", sa.String(36), sa.ForeignKey("business_operations.id"), index=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), index=True),
        sa.Column("intent_type", sa.String(60), nullable=False, index=True),
        sa.Column("idempotency_key", sa.String(200), nullable=False, unique=True),
        sa.Column("status", sa.String(40), nullable=False, server_default="created", index=True),
        sa.Column("payload", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("expected_asset_id", sa.String(36), sa.ForeignKey("assets.id")),
        sa.Column("expected_amount", sa.Numeric(38, 0)),
        sa.Column("signature", sa.String(128), unique=True),
        sa.Column("slot", sa.BigInteger()),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text()),
        sa.Column("fee_lamports", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("confirmed_at", sa.DateTime(timezone=True)),
        sa.Column("finalized_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "settlement_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), nullable=False, index=True),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("first_sequence", sa.BigInteger(), nullable=False),
        sa.Column("last_sequence", sa.BigInteger(), nullable=False),
        sa.Column("gross_issued", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("gross_redeemed", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("gross_expired", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("gross_refunded", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("net_supply_delta", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("ledger_closing_balance", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("status", sa.String(40), nullable=False, server_default="created", index=True),
        sa.Column("solana_intent_id", sa.String(36), sa.ForeignKey("solana_transaction_intents.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("settled_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("loyalty_program_id", "asset_id", "period_start", "period_end", name="uq_settlement_period"),
    )
    op.create_table(
        "journal_entries",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("sequence", sa.BigInteger(), nullable=False, unique=True, index=True),
        sa.Column("operation_id", sa.String(36), sa.ForeignKey("business_operations.id"), nullable=False, index=True),
        sa.Column("entry_type", sa.String(60), nullable=False, index=True),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("description", sa.String(500)),
        sa.Column("reversal_of_entry_id", sa.String(36), sa.ForeignKey("journal_entries.id"), unique=True),
        sa.Column("settlement_batch_id", sa.String(36), sa.ForeignKey("settlement_batches.id"), index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "journal_lines",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("journal_entry_id", sa.String(36), sa.ForeignKey("journal_entries.id"), nullable=False, index=True),
        sa.Column("account_id", sa.String(36), sa.ForeignKey("ledger_accounts.id"), nullable=False, index=True),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False, index=True),
        sa.Column("amount", sa.Numeric(38, 0), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount <> 0", name="ck_journal_line_nonzero"),
    )
    op.create_table(
        "account_balances",
        sa.Column("account_id", sa.String(36), sa.ForeignKey("ledger_accounts.id"), primary_key=True),
        sa.Column("balance", sa.Numeric(38, 0), nullable=False, server_default="0"),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "credit_lots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("operation_id", sa.String(36), sa.ForeignKey("business_operations.id"), nullable=False, index=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), nullable=False, index=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False, index=True),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("lot_type", sa.String(40), nullable=False, index=True),
        sa.Column("original_amount", sa.Numeric(38, 0), nullable=False),
        sa.Column("remaining_amount", sa.Numeric(38, 0), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), index=True),
        sa.Column("refund_policy", sa.String(40), nullable=False, server_default="non_refundable"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("status", sa.String(40), nullable=False, server_default="active", index=True),
        sa.Column("metadata_json", sa.Text(), nullable=False, server_default="{}"),
        sa.CheckConstraint("original_amount > 0", name="ck_credit_lot_positive"),
        sa.CheckConstraint("remaining_amount >= 0 AND remaining_amount <= original_amount", name="ck_credit_lot_remaining"),
    )
    op.create_table(
        "lot_consumptions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("redemption_operation_id", sa.String(36), sa.ForeignKey("business_operations.id"), nullable=False, index=True),
        sa.Column("credit_lot_id", sa.String(36), sa.ForeignKey("credit_lots.id"), nullable=False, index=True),
        sa.Column("amount", sa.Numeric(38, 0), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("redemption_operation_id", "credit_lot_id", name="uq_lot_consumption"),
        sa.CheckConstraint("amount > 0", name="ck_lot_consumption_positive"),
    )
    op.create_table(
        "conversion_rules",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("source_asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("destination_asset_id", sa.String(36), sa.ForeignKey("assets.id"), nullable=False),
        sa.Column("numerator", sa.Numeric(38, 0), nullable=False),
        sa.Column("denominator", sa.Numeric(38, 0), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True)),
        sa.Column("max_total_amount", sa.Numeric(38, 0)),
        sa.Column("max_amount_per_user", sa.Numeric(38, 0)),
        sa.Column("status", sa.String(40), nullable=False, server_default="active"),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("numerator > 0 AND denominator > 0", name="ck_conversion_ratio_positive"),
    )
    op.create_table(
        "solana_webhook_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("signature", sa.String(128), nullable=False),
        sa.Column("instruction_index", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("event_type", sa.String(80), nullable=False, server_default="transaction"),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(40), nullable=False, server_default="pending"),
        sa.UniqueConstraint("signature", "instruction_index", "event_type", name="uq_solana_webhook_instruction"),
    )
    op.create_table(
        "settlement_cursors",
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), primary_key=True),
        sa.Column("asset_id", sa.String(36), sa.ForeignKey("assets.id"), primary_key=True),
        sa.Column("last_entry_sequence", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "audit_batches",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), index=True),
        sa.Column("first_sequence", sa.BigInteger(), nullable=False),
        sa.Column("last_sequence", sa.BigInteger(), nullable=False),
        sa.Column("entry_count", sa.Integer(), nullable=False),
        sa.Column("hash_algorithm", sa.String(20), nullable=False, server_default="sha256"),
        sa.Column("canonicalization_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("merkle_root", sa.String(64), nullable=False),
        sa.Column("leaves_json", sa.Text(), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="ready", index=True),
        sa.Column("solana_signature", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("first_sequence", "last_sequence", "canonicalization_version", name="uq_audit_range"),
    )
    op.create_table(
        "reconciliation_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("reconciliation_type", sa.String(60), nullable=False, index=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), index=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("status", sa.String(40), nullable=False, server_default="running"),
        sa.Column("expected_value", sa.Numeric(38, 0)),
        sa.Column("actual_value", sa.Numeric(38, 0)),
        sa.Column("difference", sa.Numeric(38, 0)),
        sa.Column("details_json", sa.Text(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "recovery_cases",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("organization_id", sa.String(36), sa.ForeignKey("organizations.id"), nullable=False, index=True),
        sa.Column("loyalty_program_id", sa.String(36), sa.ForeignKey("loyalty_programs.id"), nullable=False, index=True),
        sa.Column("customer_id", sa.String(36), sa.ForeignKey("customers.id"), nullable=False, index=True),
        sa.Column("original_operation_id", sa.String(36), sa.ForeignKey("business_operations.id"), nullable=False),
        sa.Column("amount", sa.Numeric(38, 0), nullable=False),
        sa.Column("status", sa.String(40), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    with op.batch_alter_table("cashback_transactions") as batch:
        batch.add_column(sa.Column("operation_id", sa.String(36)))
        batch.add_column(sa.Column("credit_lot_id", sa.String(36)))
        batch.create_foreign_key("fk_cashback_operation", "business_operations", ["operation_id"], ["id"])
        batch.create_foreign_key("fk_cashback_credit_lot", "credit_lots", ["credit_lot_id"], ["id"])
        batch.create_unique_constraint("uq_cashback_operation", ["operation_id"])
        batch.create_unique_constraint("uq_cashback_credit_lot", ["credit_lot_id"])
    with op.batch_alter_table("token_redemptions") as batch:
        batch.add_column(sa.Column("operation_id", sa.String(36)))
        batch.create_foreign_key("fk_token_redemption_operation", "business_operations", ["operation_id"], ["id"])
        batch.create_unique_constraint("uq_token_redemption_operation", ["operation_id"])
    with op.batch_alter_table("purchases") as batch:
        batch.add_column(sa.Column("loyalty_program_id", sa.String(36)))
        batch.create_foreign_key("fk_purchase_loyalty_program", "loyalty_programs", ["loyalty_program_id"], ["id"])
        batch.create_index("ix_purchases_loyalty_program_id", ["loyalty_program_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            """
            CREATE FUNCTION enforce_balanced_journal_entry() RETURNS trigger AS $$
            DECLARE target_id varchar(36);
            BEGIN
              target_id := COALESCE(NEW.journal_entry_id, OLD.journal_entry_id);
              IF (SELECT count(*) FROM journal_lines WHERE journal_entry_id = target_id) < 2
                 OR EXISTS (
                   SELECT 1 FROM journal_lines WHERE journal_entry_id = target_id
                   GROUP BY asset_id HAVING SUM(amount) <> 0
                 ) THEN
                RAISE EXCEPTION 'unbalanced journal entry %', target_id;
              END IF;
              RETURN NULL;
            END;
            $$ LANGUAGE plpgsql;
            CREATE CONSTRAINT TRIGGER journal_entry_must_balance
            AFTER INSERT OR UPDATE OR DELETE ON journal_lines
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
            EXECUTE FUNCTION enforce_balanced_journal_entry();
            CREATE FUNCTION enforce_nonnegative_user_balance() RETURNS trigger AS $$
            BEGIN
              IF NEW.balance < 0 AND EXISTS (
                SELECT 1 FROM ledger_accounts
                WHERE id = NEW.account_id AND allow_negative = false
              ) THEN
                RAISE EXCEPTION 'negative protected account %', NEW.account_id;
              END IF;
              RETURN NULL;
            END;
            $$ LANGUAGE plpgsql;
            CREATE CONSTRAINT TRIGGER protected_account_nonnegative
            AFTER INSERT OR UPDATE ON account_balances
            DEFERRABLE INITIALLY DEFERRED FOR EACH ROW
            EXECUTE FUNCTION enforce_nonnegative_user_balance();
            """
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS protected_account_nonnegative ON account_balances")
        op.execute("DROP FUNCTION IF EXISTS enforce_nonnegative_user_balance()")
        op.execute("DROP TRIGGER IF EXISTS journal_entry_must_balance ON journal_lines")
        op.execute("DROP FUNCTION IF EXISTS enforce_balanced_journal_entry()")
    with op.batch_alter_table("organizations") as batch:
        batch.drop_index("ix_organizations_document_hash")
        batch.drop_constraint("uq_organization_document_hash", type_="unique")
        batch.drop_column("document_hash")
    with op.batch_alter_table("purchases") as batch:
        batch.drop_index("ix_purchases_loyalty_program_id")
        batch.drop_constraint("fk_purchase_loyalty_program", type_="foreignkey")
        batch.drop_column("loyalty_program_id")
    with op.batch_alter_table("token_redemptions") as batch:
        batch.drop_constraint("uq_token_redemption_operation", type_="unique")
        batch.drop_constraint("fk_token_redemption_operation", type_="foreignkey")
        batch.drop_column("operation_id")
    with op.batch_alter_table("cashback_transactions") as batch:
        batch.drop_constraint("uq_cashback_credit_lot", type_="unique")
        batch.drop_constraint("uq_cashback_operation", type_="unique")
        batch.drop_constraint("fk_cashback_credit_lot", type_="foreignkey")
        batch.drop_constraint("fk_cashback_operation", type_="foreignkey")
        batch.drop_column("credit_lot_id")
        batch.drop_column("operation_id")
    for table in (
        "recovery_cases",
        "reconciliation_runs",
        "audit_batches",
        "settlement_cursors",
        "solana_webhook_events",
        "conversion_rules",
        "lot_consumptions",
        "credit_lots",
        "account_balances",
        "journal_lines",
        "journal_entries",
        "settlement_batches",
        "solana_transaction_intents",
        "business_operations",
        "ledger_accounts",
    ):
        op.drop_table(table)
    with op.batch_alter_table("loyalty_programs") as batch:
        batch.drop_constraint("fk_loyalty_program_asset", type_="foreignkey")
        batch.drop_constraint("uq_program_vault_token_account", type_="unique")
        batch.drop_column("settlement_paused")
        batch.drop_column("settlement_mode")
        batch.drop_column("config_version")
        batch.drop_column("asset_id")
        batch.drop_column("vault_token_account_address")
        batch.create_unique_constraint("uq_loyalty_program_organization", ["organization_id"])
    op.drop_table("assets")
