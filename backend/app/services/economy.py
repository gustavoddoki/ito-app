import json
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AccountBalance,
    Asset,
    BusinessOperation,
    ConversionRule,
    CreditLot,
    Customer,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    LoyaltyProgram,
    OutboxEvent,
    ReconciliationRun,
    SettlementBatch,
    SettlementCursor,
    SolanaTransactionIntent,
)
from app.services.ledger import LedgerService, ledger_fail
from app.core.config import get_settings


class EconomyService:
    def __init__(self, db: Session):
        self.db = db
        self.ledger = LedgerService(db)

    def issue_credit(
        self,
        *,
        program: LoyaltyProgram,
        customer: Customer,
        amount: int,
        lot_type: str,
        external_reference: str,
        idempotency_key: str,
        expires_at: datetime | None = None,
    ) -> BusinessOperation:
        if amount <= 0 or lot_type not in {"cashback", "promotional", "season_reward", "adjustment"}:
            ledger_fail("ISSUANCE_INVALID", "Concessão inválida.", 422)
        operation, created = self.ledger.operation(
            operation_type="cashback_issuance" if lot_type == "cashback" else "promotional_bonus",
            idempotency_key=idempotency_key,
            request={"amount": amount, "lot_type": lot_type, "external_reference": external_reference},
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            external_reference=external_reference,
        )
        if not created:
            return operation
        asset = self.ledger.ensure_program(program)
        pool = self.ledger.account(
            asset,
            "program_promotional_pool",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        user = self.ledger.user_account(program, customer.id)
        self.ledger.post(operation, operation.operation_type, [(pool, -amount), (user, amount)])
        self.ledger.issue_lot(
            operation,
            program,
            customer.id,
            amount,
            lot_type,
            expires_at=expires_at,
            priority=10 if lot_type == "promotional" else 20,
        )
        self.ledger.sync_wallet_cache(program, customer.id)
        self.db.add(
            OutboxEvent(
                event_type="ledger.entry.created",
                aggregate_type="business_operation",
                aggregate_id=operation.id,
                payload=json.dumps({"operation_id": operation.id}),
            )
        )
        return operation

    def issue_ito(self, customer: Customer, amount: int, idempotency_key: str) -> BusinessOperation:
        if amount <= 0:
            ledger_fail("ITO_AMOUNT_INVALID", "Valor ITO inválido.", 422)
        operation, created = self.ledger.operation(
            operation_type="ito_issuance",
            idempotency_key=idempotency_key,
            request={"customer_id": customer.id, "amount": amount},
            customer_id=customer.id,
        )
        if not created:
            return operation
        ito = self.ledger.ensure_asset("ITO", "ito_token", decimals=0, token_program="token_2022")
        issuance = self.ledger.account(ito, "ito_issuance_pool", allow_negative=True)
        user = self.ledger.account(ito, "user_available", customer_id=customer.id)
        self.ledger.post(operation, "ito_issuance", [(issuance, -amount), (user, amount)])
        return operation

    def prepaid_purchase(
        self,
        *,
        program: LoyaltyProgram,
        customer: Customer,
        payment_reference: str,
        paid_amount_cents: int,
        bonus_tokens: int,
        idempotency_key: str,
    ) -> BusinessOperation:
        if paid_amount_cents <= 0 or bonus_tokens < 0:
            ledger_fail("PREPAID_AMOUNT_INVALID", "Valores de crédito antecipado inválidos.", 422)
        paid_tokens = paid_amount_cents * program.tokens_per_real // 100
        request = {
            "payment_reference": payment_reference,
            "paid_amount_cents": paid_amount_cents,
            "paid_tokens": paid_tokens,
            "bonus_tokens": bonus_tokens,
        }
        operation, created = self.ledger.operation(
            operation_type="prepaid_credit_purchase",
            idempotency_key=idempotency_key,
            request=request,
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            external_reference=payment_reference,
        )
        if not created:
            return operation
        asset = self.ledger.ensure_program(program)
        brl = self.ledger.ensure_asset("BRL_CENT", "brl", decimals=0)
        user = self.ledger.user_account(program, customer.id)
        paid_liability = self.ledger.account(
            asset,
            "program_paid_credit_liability",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        cash_reserve = self.ledger.account(
            brl,
            "program_cash_reserve_control",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        outstanding = self.ledger.account(
            brl,
            "program_prepaid_outstanding",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
        )
        lines = [
            (paid_liability, -paid_tokens),
            (user, paid_tokens + bonus_tokens),
            (cash_reserve, -paid_amount_cents),
            (outstanding, paid_amount_cents),
        ]
        if bonus_tokens:
            promotional = self.ledger.account(
                asset,
                "program_promotional_pool",
                organization_id=program.organization_id,
                loyalty_program_id=program.id,
                allow_negative=True,
            )
            lines.append((promotional, -bonus_tokens))
        self.ledger.post(operation, "prepaid_credit_purchase", lines)
        self.ledger.issue_lot(
            operation,
            program,
            customer.id,
            paid_tokens,
            "paid",
            refund_policy="refundable",
            priority=40,
        )
        if bonus_tokens:
            self.ledger.issue_lot(operation, program, customer.id, bonus_tokens, "promotional", priority=10)
        self.ledger.sync_wallet_cache(program, customer.id)
        self.db.add(
            OutboxEvent(
                event_type="ledger.entry.created",
                aggregate_type="business_operation",
                aggregate_id=operation.id,
                payload=json.dumps({"operation_id": operation.id}),
            )
        )
        return operation

    def refund_prepaid(
        self,
        *,
        program: LoyaltyProgram,
        customer: Customer,
        refund_reference: str,
        amount_cents: int,
        idempotency_key: str,
    ) -> BusinessOperation:
        if amount_cents <= 0:
            ledger_fail("REFUND_AMOUNT_INVALID", "Valor de reembolso inválido.", 422)
        tokens = amount_cents * program.tokens_per_real // 100
        operation, created = self.ledger.operation(
            operation_type="refund",
            idempotency_key=idempotency_key,
            request={"refund_reference": refund_reference, "amount_cents": amount_cents, "tokens": tokens},
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            external_reference=refund_reference,
        )
        if not created:
            return operation
        self.ledger.consume_lots(operation, program, customer.id, tokens, refundable_only=True)
        asset = self.ledger.ensure_program(program)
        brl = self.ledger.ensure_asset("BRL_CENT", "brl", decimals=0)
        user = self.ledger.user_account(program, customer.id)
        refund_clearing = self.ledger.account(
            asset,
            "program_refund_clearing",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
        )
        reserve = self.ledger.account(
            brl,
            "program_cash_reserve_control",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        outstanding = self.ledger.account(
            brl,
            "program_prepaid_outstanding",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
        )
        self.ledger.post(
            operation,
            "refund",
            [(user, -tokens), (refund_clearing, tokens), (outstanding, -amount_cents), (reserve, amount_cents)],
        )
        self.ledger.sync_wallet_cache(program, customer.id)
        self.db.add(
            OutboxEvent(
                event_type="refund.requested",
                aggregate_type="business_operation",
                aggregate_id=operation.id,
                payload=json.dumps({"operation_id": operation.id, "refund_reference": refund_reference}),
            )
        )
        return operation

    def create_conversion_rule(
        self,
        *,
        program: LoyaltyProgram,
        numerator: int,
        denominator: int,
        starts_at: datetime,
        ends_at: datetime | None = None,
        max_total_amount: int | None = None,
        max_amount_per_user: int | None = None,
    ) -> ConversionRule:
        if numerator <= 0 or denominator <= 0:
            ledger_fail("CONVERSION_RATIO_INVALID", "A razão de conversão deve ser positiva.", 422)
        ito = self.ledger.ensure_asset("ITO", "ito_token", decimals=0, token_program="token_2022")
        destination = self.ledger.ensure_program(program)
        current_version = int(
            self.db.scalar(
                select(func.coalesce(func.max(ConversionRule.version), 0)).where(
                    ConversionRule.organization_id == program.organization_id,
                    ConversionRule.destination_asset_id == destination.id,
                )
            )
            or 0
        )
        rule = ConversionRule(
            organization_id=program.organization_id,
            source_asset_id=ito.id,
            destination_asset_id=destination.id,
            numerator=numerator,
            denominator=denominator,
            starts_at=starts_at,
            ends_at=ends_at,
            max_total_amount=max_total_amount,
            max_amount_per_user=max_amount_per_user,
            version=current_version + 1,
        )
        self.db.add(rule)
        self.db.flush()
        return rule

    def conversion_quote(self, rule: ConversionRule, customer_id: str, source_amount: int) -> dict:
        now = datetime.now(timezone.utc)
        starts_at = rule.starts_at if rule.starts_at.tzinfo else rule.starts_at.replace(tzinfo=timezone.utc)
        ends_at = rule.ends_at if not rule.ends_at or rule.ends_at.tzinfo else rule.ends_at.replace(tzinfo=timezone.utc)
        if rule.status != "active" or starts_at > now or (ends_at and ends_at <= now) or source_amount <= 0:
            ledger_fail("CONVERSION_RULE_INACTIVE", "Regra de conversão indisponível.")
        destination_amount = source_amount * int(rule.numerator) // int(rule.denominator)
        if destination_amount <= 0:
            ledger_fail("CONVERSION_AMOUNT_TOO_SMALL", "O valor não produz unidades de destino.", 422)
        if rule.max_amount_per_user is not None:
            used = self._converted_source(rule, customer_id)
            if used + source_amount > int(rule.max_amount_per_user):
                ledger_fail("CONVERSION_USER_LIMIT", "Limite individual de conversão excedido.")
        if rule.max_total_amount is not None:
            used = self._converted_source(rule)
            if used + source_amount > int(rule.max_total_amount):
                ledger_fail("CONVERSION_TOTAL_LIMIT", "Limite total de conversão excedido.")
        return {
            "rule_id": rule.id,
            "rule_version": rule.version,
            "source_amount": source_amount,
            "destination_amount": destination_amount,
            "expires_at": (now + timedelta(minutes=5)).replace(microsecond=0),
        }

    def _converted_source(self, rule: ConversionRule, customer_id: str | None = None) -> int:
        query = (
            select(func.coalesce(func.sum(-JournalLine.amount), 0))
            .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
            .join(BusinessOperation, BusinessOperation.id == JournalEntry.operation_id)
            .join(LedgerAccount, LedgerAccount.id == JournalLine.account_id)
            .where(
                BusinessOperation.operation_type == "ito_conversion",
                BusinessOperation.organization_id == rule.organization_id,
                LedgerAccount.asset_id == rule.source_asset_id,
                LedgerAccount.account_type == "user_available",
                JournalLine.amount < 0,
            )
        )
        if customer_id:
            query = query.where(BusinessOperation.customer_id == customer_id)
        return int(self.db.scalar(query) or 0)

    def convert(
        self,
        *,
        rule: ConversionRule,
        program: LoyaltyProgram,
        customer: Customer,
        source_amount: int,
        idempotency_key: str,
    ) -> BusinessOperation:
        rule = self.db.scalar(
            select(ConversionRule).where(ConversionRule.id == rule.id).with_for_update()
        )
        if rule is None:
            ledger_fail("CONVERSION_RULE_NOT_FOUND", "Regra de conversÃ£o nÃ£o encontrada.", 404)
        quote = self.conversion_quote(rule, customer.id, source_amount)
        operation, created = self.ledger.operation(
            operation_type="ito_conversion",
            idempotency_key=idempotency_key,
            request=quote,
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            external_reference=rule.id,
        )
        if not created:
            return operation
        ito = self.db.get(Asset, rule.source_asset_id)
        destination = self.db.get(Asset, rule.destination_asset_id)
        if ito is None or destination is None or destination.id != program.asset_id:
            ledger_fail("CONVERSION_RULE_INVALID", "Ativos da regra não correspondem ao programa.")
        user_ito = self.ledger.account(ito, "user_available", customer_id=customer.id)
        ito_reserve = self.ledger.account(ito, "ito_conversion_reserve", allow_negative=False)
        destination_pool = self.ledger.account(
            destination,
            "program_conversion_pool",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        user_destination = self.ledger.user_account(program, customer.id)
        destination_amount = int(quote["destination_amount"])
        self.ledger.post(
            operation,
            "ito_conversion",
            [
                (user_ito, -source_amount),
                (ito_reserve, source_amount),
                (destination_pool, -destination_amount),
                (user_destination, destination_amount),
            ],
        )
        self.ledger.issue_lot(
            operation,
            program,
            customer.id,
            destination_amount,
            "ito_conversion",
            priority=30,
            metadata={"rule_id": rule.id, "rule_version": rule.version},
        )
        self.ledger.sync_wallet_cache(program, customer.id)
        self.db.add(
            OutboxEvent(
                event_type="ledger.entry.created",
                aggregate_type="business_operation",
                aggregate_id=operation.id,
                payload=json.dumps({"operation_id": operation.id}),
            )
        )
        return operation

    def expire_lots(self, limit: int = 100) -> int:
        now = datetime.now(timezone.utc)
        lot_ids = self.db.scalars(
            select(CreditLot.id)
            .where(
                CreditLot.status == "active",
                CreditLot.expires_at.is_not(None),
                CreditLot.expires_at <= now,
                CreditLot.remaining_amount > 0,
                CreditLot.lot_type != "paid",
            )
            .order_by(CreditLot.expires_at, CreditLot.id)
            .limit(limit)
        ).all()
        expired_count = 0
        for lot_id in lot_ids:
            candidate = self.db.get(CreditLot, lot_id)
            if candidate is None:
                continue
            program = self.db.scalar(
                select(LoyaltyProgram)
                .where(LoyaltyProgram.id == candidate.loyalty_program_id)
                .with_for_update()
            )
            if program is None:
                continue
            lot = self.db.scalar(select(CreditLot).where(CreditLot.id == lot_id).with_for_update())
            expires_at = None if lot is None else lot.expires_at
            if (
                lot is None
                or lot.status != "active"
                or lot.lot_type == "paid"
                or int(lot.remaining_amount) <= 0
                or expires_at is None
                or (expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)) > now
            ):
                continue
            amount = int(lot.remaining_amount)
            user = self.ledger.user_account(program, lot.customer_id)
            if self.ledger.balance(user) < amount:
                # A reserva de resgate mantÃ©m o lote ativo atÃ© confirmar ou expirar.
                continue
            operation, created = self.ledger.operation(
                operation_type="expiration",
                idempotency_key=f"expiration:{lot.id}",
                request={"lot_id": lot.id, "amount": amount},
                organization_id=program.organization_id,
                loyalty_program_id=program.id,
                customer_id=lot.customer_id,
            )
            if not created:
                continue
            expired = self.ledger.account(
                self.ledger.ensure_program(program),
                "program_expired",
                organization_id=program.organization_id,
                loyalty_program_id=program.id,
            )
            self.ledger.post(operation, "expiration", [(user, -amount), (expired, amount)])
            lot.remaining_amount = 0
            lot.status = "expired"
            self.ledger.sync_wallet_cache(program, lot.customer_id)
            expired_count += 1
        return expired_count

    def create_settlement(self, program: LoyaltyProgram) -> SettlementBatch | None:
        if program.settlement_paused:
            ledger_fail("SETTLEMENT_PAUSED", "Liquidação pausada por divergência de conciliação.")
        latest = self.db.scalar(
            select(SettlementBatch)
            .where(SettlementBatch.loyalty_program_id == program.id)
            .order_by(SettlementBatch.created_at.desc())
        )
        if latest:
            created_at = latest.created_at if latest.created_at.tzinfo else latest.created_at.replace(tzinfo=timezone.utc)
            if (datetime.now(timezone.utc) - created_at).total_seconds() < get_settings().settlement_interval_seconds:
                return None
        asset = self.ledger.ensure_program(program)
        cursor = self.db.get(SettlementCursor, (program.id, asset.id))
        if cursor is None:
            cursor = SettlementCursor(loyalty_program_id=program.id, asset_id=asset.id, last_entry_sequence=0)
            self.db.add(cursor)
            self.db.flush()
        entries = self.db.scalars(
            select(JournalEntry)
            .join(BusinessOperation, BusinessOperation.id == JournalEntry.operation_id)
            .where(
                BusinessOperation.loyalty_program_id == program.id,
                JournalEntry.sequence > cursor.last_entry_sequence,
                JournalEntry.settlement_batch_id.is_(None),
            )
            .order_by(JournalEntry.sequence)
            .with_for_update(skip_locked=True)
        ).all()
        if not entries:
            return None
        entry_ids = [entry.id for entry in entries]
        user_delta = int(
            self.db.scalar(
                select(func.coalesce(func.sum(JournalLine.amount), 0))
                .join(LedgerAccount, LedgerAccount.id == JournalLine.account_id)
                .where(
                    JournalLine.journal_entry_id.in_(entry_ids),
                    JournalLine.asset_id == asset.id,
                    LedgerAccount.account_type.in_(
                        ["user_available", "user_pending", "user_onchain_pending", "user_onchain"]
                    ),
                )
            )
            or 0
        )
        gross_issued = int(
            self.db.scalar(
                select(func.coalesce(func.sum(JournalLine.amount), 0))
                .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
                .join(LedgerAccount, LedgerAccount.id == JournalLine.account_id)
                .where(
                    JournalEntry.id.in_(entry_ids),
                    JournalLine.asset_id == asset.id,
                    LedgerAccount.account_type == "user_available",
                    JournalLine.amount > 0,
                    JournalEntry.entry_type.in_(
                        [
                            "cashback_issuance",
                            "promotional_bonus",
                            "ito_conversion",
                            "prepaid_credit_purchase",
                            "manual_adjustment",
                        ]
                    ),
                )
            )
            or 0
        )
        totals = dict(
            self.db.execute(
                select(JournalEntry.entry_type, func.coalesce(func.sum(JournalLine.amount), 0))
                .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
                .join(LedgerAccount, LedgerAccount.id == JournalLine.account_id)
                .where(
                    JournalEntry.id.in_(entry_ids),
                    JournalLine.asset_id == asset.id,
                    LedgerAccount.account_type.in_(
                        ["program_redemption_clearing", "program_expired", "program_refund_clearing"]
                    ),
                    JournalLine.amount > 0,
                )
                .group_by(JournalEntry.entry_type)
            ).all()
        )
        closing = int(
            self.db.scalar(
                select(func.coalesce(func.sum(AccountBalance.balance), 0))
                .join(LedgerAccount, LedgerAccount.id == AccountBalance.account_id)
                .where(
                    LedgerAccount.loyalty_program_id == program.id,
                    LedgerAccount.asset_id == asset.id,
                    LedgerAccount.account_type.in_(
                        ["user_available", "user_pending", "user_onchain_pending", "user_onchain"]
                    ),
                )
            )
            or 0
        )
        now = datetime.now(timezone.utc)
        batch = SettlementBatch(
            loyalty_program_id=program.id,
            asset_id=asset.id,
            period_start=entries[0].effective_at,
            period_end=now,
            first_sequence=entries[0].sequence,
            last_sequence=entries[-1].sequence,
            gross_issued=gross_issued,
            gross_redeemed=int(totals.get("redemption", 0)),
            gross_expired=int(totals.get("expiration", 0)),
            gross_refunded=int(totals.get("refund", 0)),
            net_supply_delta=user_delta,
            ledger_closing_balance=closing,
        )
        self.db.add(batch)
        self.db.flush()
        for entry in entries:
            entry.settlement_batch_id = batch.id
        cursor.last_entry_sequence = entries[-1].sequence
        intent_type = "mint_to_vault" if user_delta >= 0 else "burn_from_vault"
        intent = SolanaTransactionIntent(
            loyalty_program_id=program.id,
            intent_type=intent_type,
            idempotency_key=f"settlement:{batch.id}",
            expected_asset_id=asset.id,
            expected_amount=abs(user_delta),
            payload=json.dumps({"batch_id": batch.id, "net_supply_delta": user_delta}),
        )
        self.db.add(intent)
        self.db.flush()
        batch.solana_intent_id = intent.id
        self.db.add(
            OutboxEvent(
                event_type="settlement.execute",
                aggregate_type="settlement_batch",
                aggregate_id=batch.id,
                payload=json.dumps({"batch_id": batch.id}),
            )
        )
        return batch

    def reconcile_settlements(self, program: LoyaltyProgram) -> ReconciliationRun:
        expected = int(
            self.db.scalar(
                select(func.coalesce(func.sum(AccountBalance.balance), 0))
                .join(LedgerAccount, LedgerAccount.id == AccountBalance.account_id)
                .where(
                    LedgerAccount.loyalty_program_id == program.id,
                    LedgerAccount.account_type.in_(
                        ["user_available", "user_pending", "user_onchain_pending", "user_onchain"]
                    ),
                )
            )
            or 0
        )
        actual = int(
            self.db.scalar(
                select(func.coalesce(func.sum(SettlementBatch.net_supply_delta), 0)).where(
                    SettlementBatch.loyalty_program_id == program.id,
                    SettlementBatch.status.in_(["created", "submitted", "settled"]),
                )
            )
            or 0
        )
        difference = actual - expected
        run = ReconciliationRun(
            reconciliation_type="ledger_vault",
            loyalty_program_id=program.id,
            completed_at=datetime.now(timezone.utc),
            status="matched" if difference == 0 else "mismatch",
            expected_value=expected,
            actual_value=actual,
            difference=difference,
            details_json=json.dumps({"source": "confirmed_settlement_receipts"}),
        )
        self.db.add(run)
        if difference:
            program.settlement_paused = True
        return run
