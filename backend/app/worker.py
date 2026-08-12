import argparse
import json
import time
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.models import (
    AuditBatch,
    FiscalClaim,
    LoyaltyProgram,
    OnchainTransaction,
    SettlementBatch,
    SolanaTransactionIntent,
    SolanaWebhookEvent,
    WalletBalance,
    WebhookEvent,
)
from app.services.fiscal import FiscalClaimService
from app.services.solana_bridge import SolanaBridge, SolanaBridgeError
from app.services.webhooks import WebhookService
from app.services.transactions import OutboxService
from app.services.economy import EconomyService
from app.services.ledger import LedgerService


FINAL_STATUSES = {"confirmed", "finalized"}


class ReconciliationWorker:
    def __init__(self, bridge: SolanaBridge | None = None) -> None:
        self.settings = get_settings()
        self.bridge = bridge

    def run_once(self) -> dict:
        with SessionLocal() as db:
            now = datetime.now(timezone.utc)
            fiscal_claims = db.scalars(
                select(FiscalClaim)
                .where(
                    (FiscalClaim.status.in_(["received", "approved"]))
                    | ((FiscalClaim.status == "validation_error") & (FiscalClaim.next_attempt_at <= now))
                )
                .order_by(FiscalClaim.submitted_at)
                .limit(50)
                .with_for_update(skip_locked=True)
            ).all()
            fiscal_count = 0
            for claim in fiscal_claims:
                try:
                    FiscalClaimService(db).process(claim)
                except Exception as exc:
                    claim.status = "pending_review"
                    claim.rejection_code = "processing_error"
                    claim.rejection_reason = str(exc)[:500]
                fiscal_count += 1

            webhook_count = 0
            for event in db.scalars(select(WebhookEvent).where(WebhookEvent.processed.is_(False))).all():
                WebhookService(db).process_event(event)
                webhook_count += 1
            solana_webhook_count = self.process_solana_webhooks(db)

            outbox = OutboxService(db)
            outbox_count = outbox.process_pending()
            expired_redemptions = outbox.expire_redemptions()
            economy = EconomyService(db)
            expired_lots = economy.expire_lots()
            settlements_created = 0
            for program in db.scalars(select(LoyaltyProgram).where(LoyaltyProgram.status == "active")).all():
                if not program.settlement_paused and economy.create_settlement(program):
                    settlements_created += 1
            db.flush()
            outbox_count += outbox.process_pending()
            db.flush()

            tx_count = 0
            onchain_balance_count = 0
            bridge = None
            if self.settings.blockchain_mode.lower() == "solana":
                bridge = self.bridge or SolanaBridge()
                pending = db.scalars(select(OnchainTransaction).where(OnchainTransaction.status == "pending")).all()
                for tx in pending:
                    if ":" in tx.signature:
                        continue
                    try:
                        status = bridge.call("get_signature_status", {"signature": tx.signature})
                    except SolanaBridgeError as exc:
                        tx.error_message = str(exc)
                        continue
                    tx.raw_payload = self._merge_payload(tx.raw_payload, {"signature_status": status})
                    if status.get("confirmationStatus") in FINAL_STATUSES and not status.get("err"):
                        tx.status = "confirmed"
                        tx.confirmed_at = datetime.now(timezone.utc)
                    elif status.get("err"):
                        tx.status = "failed"
                        tx.error_message = json.dumps(status["err"])
                    tx_count += 1
                tx_count += self.reconcile_solana_intents(db, bridge)

            fiscal_mints_synced = 0
            for claim in db.scalars(select(FiscalClaim).where(FiscalClaim.status == "mint_pending")).all():
                FiscalClaimService(db).sync_mint(claim)
                fiscal_mints_synced += 1

            balance_count = self.reconcile_balances(db)
            reconciliation_mismatches = 0
            for program in db.scalars(select(LoyaltyProgram).where(LoyaltyProgram.status == "active")).all():
                cache_run = LedgerService(db).reconcile_cache(program.id)
                vault_run = economy.reconcile_settlements(program)
                reconciliation_mismatches += int(cache_run.status != "matched") + int(vault_run.status != "matched")
            if bridge is not None:
                onchain_balance_count = self.reconcile_onchain_balances(db, bridge)

            db.commit()
            return {
                "webhooks_processed": webhook_count,
                "solana_webhooks_processed": solana_webhook_count,
                "outbox_events_processed": outbox_count,
                "redemptions_expired": expired_redemptions,
                "credit_lots_expired": expired_lots,
                "settlements_created": settlements_created,
                "reconciliation_mismatches": reconciliation_mismatches,
                "fiscal_claims_processed": fiscal_count,
                "fiscal_mints_synced": fiscal_mints_synced,
                "transactions_checked": tx_count,
                "balances_reconciled": balance_count,
                "onchain_balances_checked": onchain_balance_count,
            }

    @staticmethod
    def process_solana_webhooks(db) -> int:
        events = db.scalars(
            select(SolanaWebhookEvent)
            .where(SolanaWebhookEvent.status == "pending")
            .order_by(SolanaWebhookEvent.received_at)
            .limit(100)
            .with_for_update(skip_locked=True)
        ).all()
        now = datetime.now(timezone.utc)
        for event in events:
            intent = db.scalar(
                select(SolanaTransactionIntent).where(SolanaTransactionIntent.signature == event.signature)
            )
            if intent is None:
                event.status = "ignored"
                event.processed_at = now
                continue
            payload = json.loads(event.payload)
            error = payload.get("transactionError") or (payload.get("meta") or {}).get("err")
            intent.slot = payload.get("slot") or intent.slot
            intent.status = "failed_final" if error else "finalized"
            intent.last_error = json.dumps(error) if error else None
            intent.finalized_at = None if error else now
            event.status = "processed"
            event.processed_at = now
            ReconciliationWorker._sync_intent_target(db, intent)
        return len(events)

    @staticmethod
    def reconcile_solana_intents(db, bridge: SolanaBridge) -> int:
        intents = db.scalars(
            select(SolanaTransactionIntent).where(
                SolanaTransactionIntent.status.in_(["submitted", "confirmed"]),
                SolanaTransactionIntent.signature.is_not(None),
            )
        ).all()
        checked = 0
        for intent in intents:
            if intent.signature.startswith("noop:"):
                intent.status = "finalized"
                intent.finalized_at = datetime.now(timezone.utc)
                ReconciliationWorker._sync_intent_target(db, intent)
                continue
            try:
                status = bridge.call("get_signature_status", {"signature": intent.signature})
            except SolanaBridgeError as exc:
                intent.last_error = str(exc)[:1000]
                continue
            checked += 1
            if status.get("err"):
                intent.status = "failed_final"
                intent.last_error = json.dumps(status["err"])
            elif status.get("confirmationStatus") in FINAL_STATUSES:
                intent.status = "finalized" if status.get("confirmationStatus") == "finalized" else "confirmed"
                intent.confirmed_at = intent.confirmed_at or datetime.now(timezone.utc)
                if intent.status == "finalized":
                    intent.finalized_at = datetime.now(timezone.utc)
            intent.slot = status.get("slot") or intent.slot
            ReconciliationWorker._sync_intent_target(db, intent)
        return checked

    @staticmethod
    def _sync_intent_target(db, intent: SolanaTransactionIntent) -> None:
        batch = db.scalar(select(SettlementBatch).where(SettlementBatch.solana_intent_id == intent.id))
        if batch is not None:
            batch.status = "failed_final" if intent.status == "failed_final" else "settled"
            if intent.status in {"confirmed", "finalized"}:
                batch.settled_at = intent.confirmed_at or intent.finalized_at
        audit = db.scalar(select(AuditBatch).where(AuditBatch.solana_signature == intent.signature))
        if audit is not None:
            audit.status = "failed_final" if intent.status == "failed_final" else "published"

    @staticmethod
    def reconcile_onchain_balances(db, bridge: SolanaBridge) -> int:
        checked = 0
        balances = db.scalars(
            select(WalletBalance).where(WalletBalance.token_account_address.is_not(None), WalletBalance.balance >= 0)
        ).all()
        for balance in balances:
            try:
                result = bridge.call("get_token_balance", {"tokenAccountAddress": balance.token_account_address})
            except SolanaBridgeError:
                continue
            token_balance = int(result.get("tokenBalance") or 0)
            checked += 1
            # Individual ATAs are mirrors only; a mismatch must not overwrite the ledger.
            if token_balance != balance.balance + balance.reserved_balance:
                balance.last_synced_at = datetime.now(timezone.utc)
        return checked

    @staticmethod
    def reconcile_balances(db) -> int:
        changed = 0
        ledger = LedgerService(db)
        for legacy in db.scalars(select(WalletBalance)).all():
            program = db.get(LoyaltyProgram, legacy.loyalty_program_id)
            if program is None:
                continue
            available = ledger.user_balance(program, legacy.customer_id)
            reserved = ledger.user_balance(program, legacy.customer_id, "user_pending")
            if legacy.balance != available or legacy.reserved_balance != reserved:
                legacy.balance = available
                legacy.reserved_balance = reserved
                legacy.last_synced_at = datetime.now(timezone.utc)
                changed += 1
        return changed

    @staticmethod
    def _merge_payload(raw_payload: str | None, data: dict) -> str:
        try:
            payload = json.loads(raw_payload or "{}")
        except json.JSONDecodeError:
            payload = {"raw_payload": raw_payload}
        payload.update(data)
        return json.dumps(payload)

    def run_forever(self, interval_seconds: int) -> None:
        while True:
            result = self.run_once()
            print(json.dumps(result), flush=True)
            time.sleep(interval_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Worker de webhooks e reconciliacao on-chain.")
    parser.add_argument("--once", action="store_true", help="Executa uma rodada e encerra.")
    parser.add_argument("--interval", type=int, default=15, help="Intervalo em segundos no modo continuo.")
    args = parser.parse_args()

    worker = ReconciliationWorker()
    if args.once:
        print(json.dumps(worker.run_once()))
        return
    worker.run_forever(args.interval)


if __name__ == "__main__":
    main()
