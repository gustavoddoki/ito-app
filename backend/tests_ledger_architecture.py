import json
import os
import random
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

os.environ["DATABASE_URL"] = "sqlite:///./test_ledger_architecture.db"
os.environ["ENVIRONMENT"] = "test"
os.environ["BLOCKCHAIN_MODE"] = "simulated"
os.environ["SETTLEMENT_INTERVAL_SECONDS"] = "0"

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import (
    AccountBalance,
    AuditBatch,
    BusinessOperation,
    CreditLot,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    LoyaltyProgram,
    OutboxEvent,
    RecoveryCase,
    SettlementBatch,
    SolanaTransactionIntent,
    SolanaWebhookEvent,
    WalletBalance,
)
from app.services.ledger import LedgerService
from app.worker import ReconciliationWorker


ACTOR = "ledger-owner@ito.test"
ADMIN = {"X-Admin-Key": "local-admin"}


def fresh_client() -> TestClient:
    engine.dispose()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestClient(app)


def auth(client: TestClient, email: str = "ledger-user@ito.test") -> tuple[dict, str]:
    challenge = client.post("/v1/auth/register", json={"email": email, "name": "Ledger User"}).json()
    verified = client.post(
        "/v1/auth/verify",
        json={"challenge_id": challenge["challenge_id"], "code": challenge["dev_code"]},
    )
    headers = {"Authorization": f"Bearer {verified.json()['access_token']}"}
    return headers, client.get("/v1/me", headers=headers).json()["id"]


def company(client: TestClient) -> str:
    created = client.post(
        "/v1/companies",
        headers={"X-Actor-Email": ACTOR},
        json={
            "legal_name": "Ledger Comércio Ltda",
            "trade_name": "Ledger Café",
            "document_number": "98765432000199",
            "slug": "ledger-cafe",
        },
    )
    assert created.status_code == 201, created.text
    company_id = created.json()["id"]
    assert created.json()["document_number"] is None
    assert client.post(f"/v1/admin/merchants/{company_id}/approve", headers=ADMIN).status_code == 200
    return company_id


def program(client: TestClient, company_id: str, suffix: str = "A") -> str:
    created = client.post(
        f"/v1/companies/{company_id}/programs",
        headers={"X-Actor-Email": ACTOR},
        json={
            "name": f"Programa {suffix}",
            "token_symbol": f"TOK{suffix}",
            "cashback_rate_bps": 500,
            "tokens_per_real": 100,
            "max_redemption_bps": 10000,
            "expiration_days": 30,
        },
    )
    assert created.status_code == 201, created.text
    program_id = created.json()["id"]
    activation = client.post(
        f"/v1/programs/{program_id}/activate",
        headers={"X-Actor-Email": ACTOR},
    )
    assert activation.status_code == 200
    ReconciliationWorker().run_once()
    status = client.get(f"/v1/programs/{program_id}/token-status").json()
    assert status["status"] == "active" and status["mint_address"] and status["vault_token_account_address"]
    return program_id


def assert_balanced() -> None:
    with SessionLocal() as db:
        totals = db.execute(
            select(JournalLine.journal_entry_id, JournalLine.asset_id, func.sum(JournalLine.amount))
            .group_by(JournalLine.journal_entry_id, JournalLine.asset_id)
        ).all()
        assert totals and all(int(total) == 0 for _, _, total in totals)
        negatives = db.execute(
            select(AccountBalance.balance)
            .join(LedgerAccount, LedgerAccount.id == AccountBalance.account_id)
            .where(LedgerAccount.account_type == "user_available", AccountBalance.balance < 0)
        ).all()
        assert negatives == []


def test_prepaid_bonus_refund_conversion_and_lot_separation():
    client = fresh_client()
    company_id = company(client)
    program_a = program(client, company_id, "A")
    program_b = program(client, company_id, "B")
    assert program_a != program_b
    headers, user_id = auth(client)

    prepaid = client.post(
        f"/v1/programs/{program_a}/prepaid/purchase",
        headers={"X-Actor-Email": ACTOR, "Idempotency-Key": "payment:pix:1"},
        json={
            "customer_id": user_id,
            "payment_reference": "pix-1-confirmed",
            "paid_amount": "100.00",
            "bonus_tokens": 2000,
        },
    )
    assert prepaid.status_code == 201, prepaid.text
    duplicate = client.post(
        f"/v1/programs/{program_a}/prepaid/purchase",
        headers={"X-Actor-Email": ACTOR, "Idempotency-Key": "payment:pix:1"},
        json={
            "customer_id": user_id,
            "payment_reference": "pix-1-confirmed",
            "paid_amount": "100.00",
            "bonus_tokens": 2000,
        },
    )
    assert duplicate.json()["id"] == prepaid.json()["id"]
    lots = client.get(f"/v1/users/{user_id}/programs/{program_a}/lots", headers=headers).json()
    assert {(lot["type"], lot["remaining_amount"]) for lot in lots} == {("paid", 10000), ("promotional", 2000)}

    refunded = client.post(
        f"/v1/programs/{program_a}/prepaid/refund",
        headers={"X-Actor-Email": ACTOR, "Idempotency-Key": "refund:pix:1"},
        json={"customer_id": user_id, "refund_reference": "refund-1", "amount": "30.00"},
    )
    assert refunded.status_code == 200, refunded.text
    lots = client.get(f"/v1/users/{user_id}/programs/{program_a}/lots", headers=headers).json()
    by_type = {lot["type"]: lot["remaining_amount"] for lot in lots}
    assert by_type == {"paid": 7000, "promotional": 2000}
    reserve = client.get(
        f"/v1/programs/{program_a}/prepaid/reserve-status",
        headers={"X-Actor-Email": ACTOR},
    ).json()
    assert reserve == {
        "program_id": program_a,
        "outstanding_amount": "70.00",
        "reserve_control_amount": "70.00",
        "covered": True,
    }

    assert client.post(
        "/v1/admin/ito/issue",
        headers={**ADMIN, "Idempotency-Key": "ito:airdrop:1"},
        json={"customer_id": user_id, "amount": 100},
    ).status_code == 201
    rule = client.post(
        f"/v1/programs/{program_b}/conversion-rules",
        headers={"X-Actor-Email": ACTOR},
        json={
            "numerator": 120,
            "denominator": 100,
            "starts_at": (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat(),
            "max_amount_per_user": 100,
        },
    ).json()
    quote = client.post(
        "/v1/conversions/quote",
        headers=headers,
        json={"rule_id": rule["id"], "source_amount": 100},
    )
    assert quote.status_code == 200 and quote.json()["destination_amount"] == 120
    converted = client.post(
        "/v1/conversions/confirm",
        headers={**headers, "Idempotency-Key": "conversion:user:1"},
        json={"rule_id": rule["id"], "source_amount": 100},
    )
    assert converted.status_code == 200, converted.text
    balances = {row["program_id"]: row["available_balance"] for row in client.get("/v1/me/balances", headers=headers).json()}
    assert balances == {program_a: 9000, program_b: 120}
    with SessionLocal() as db:
        promotional = db.scalar(
            select(CreditLot).where(
                CreditLot.loyalty_program_id == program_a,
                CreditLot.customer_id == user_id,
                CreditLot.lot_type == "promotional",
            )
        )
        promotional.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    ReconciliationWorker().run_once()
    balances = {row["program_id"]: row["available_balance"] for row in client.get("/v1/me/balances", headers=headers).json()}
    assert balances[program_a] == 7000
    with SessionLocal() as db:
        lots = db.scalars(select(CreditLot).where(CreditLot.loyalty_program_id == program_a)).all()
        assert {lot.lot_type: lot.status for lot in lots} == {"paid": "active", "promotional": "expired"}
    assert_balanced()


def test_ledger_rebuild_randomized_invariants_and_idempotency():
    client = fresh_client()
    company_id = company(client)
    program_id = program(client, company_id)
    headers, user_id = auth(client, "property-user@ito.test")
    rng = random.Random(20260716)
    expected = 0
    for index in range(30):
        purchase_cents = rng.randint(100, 50_000)
        response = client.post(
            f"/v1/programs/{program_id}/cashback/issue",
            headers={"X-Actor-Email": ACTOR, "Idempotency-Key": f"invoice:property:{index}"},
            json={
                "customer_id": user_id,
                "invoice_id": f"invoice-{index}",
                "purchase_amount": f"{purchase_cents / 100:.2f}",
            },
        )
        assert response.status_code == 201, response.text
        expected += purchase_cents * 500 * 100 // 1_000_000
        replay = client.post(
            f"/v1/programs/{program_id}/cashback/issue",
            headers={"X-Actor-Email": ACTOR, "Idempotency-Key": f"invoice:property:{index}"},
            json={
                "customer_id": user_id,
                "invoice_id": f"invoice-{index}",
                "purchase_amount": f"{purchase_cents / 100:.2f}",
            },
        )
        assert replay.json()["id"] == response.json()["id"]
    assert client.get("/v1/me/balances", headers=headers).json()[0]["available_balance"] == expected
    assert_balanced()

    with SessionLocal() as db:
        before = {
            row.account_id: int(row.balance)
            for row in db.scalars(select(AccountBalance)).all()
        }
        db.execute(delete(AccountBalance))
        db.commit()
        rebuilt = LedgerService(db).rebuild_balances()
        db.commit()
        after = {row.account_id: int(row.balance) for row in db.scalars(select(AccountBalance)).all()}
        assert rebuilt == before == after


def test_concurrent_redemption_and_consumed_cashback_recovery():
    client = fresh_client()
    company_id = company(client)
    program_id = program(client, company_id)
    headers, user_id = auth(client, "concurrent-ledger@ito.test")
    issued = client.post(
        f"/v1/programs/{program_id}/cashback/issue",
        headers={"X-Actor-Email": ACTOR, "Idempotency-Key": "invoice:concurrency"},
        json={"customer_id": user_id, "invoice_id": "invoice-concurrency", "purchase_amount": "100.00"},
    )
    assert issued.status_code == 201

    def reserve(index: int):
        with TestClient(app) as concurrent_client:
            return concurrent_client.post(
                "/v1/redemptions",
                headers={**headers, "Idempotency-Key": f"concurrent-redemption:{index}"},
                json={"merchant_id": company_id, "purchase_amount": "10.00", "requested_token_amount": 500},
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(reserve, range(2)))
    approved = sum(response.json().get("approved_token_amount", 0) for response in responses if response.status_code == 201)
    assert approved <= 500
    balance = client.get("/v1/me/balances", headers=headers).json()[0]
    assert balance["available_balance"] + balance["reserved_balance"] == 500
    assert_balanced()


def test_settlement_outbox_webhook_lazy_ata_and_merkle_proof():
    client = fresh_client()
    company_id = company(client)
    program_id = program(client, company_id)
    headers, user_id = auth(client, "audit-user@ito.test")
    client.post(
        f"/v1/programs/{program_id}/cashback/issue",
        headers={"X-Actor-Email": ACTOR, "Idempotency-Key": "invoice:audit"},
        json={"customer_id": user_id, "invoice_id": "invoice-audit", "purchase_amount": "100.00"},
    )
    with SessionLocal() as db:
        legacy = db.scalar(
            select(WalletBalance).where(
                WalletBalance.customer_id == user_id,
                WalletBalance.loyalty_program_id == program_id,
            )
        )
        assert legacy is not None and legacy.token_account_address is None

    result = ReconciliationWorker().run_once()
    assert result["settlements_created"] >= 1 and result["reconciliation_mismatches"] == 0
    with SessionLocal() as db:
        batch = db.scalar(select(SettlementBatch).where(SettlementBatch.loyalty_program_id == program_id))
        intent = db.get(SolanaTransactionIntent, batch.solana_intent_id)
        assert batch.status == "settled" and intent.status == "confirmed" and intent.signature
        assert int(batch.gross_issued) == 500 and intent.fee_lamports == 5000
        first = db.scalar(select(func.min(JournalEntry.sequence)))
        last = db.scalar(select(func.max(JournalEntry.sequence)))

    audit = client.post(
        "/v1/admin/audit-batches",
        headers=ADMIN,
        json={"first_sequence": first, "last_sequence": last, "program_id": program_id},
    )
    assert audit.status_code == 201, audit.text
    ReconciliationWorker().run_once()
    with SessionLocal() as db:
        audit_batch = db.get(AuditBatch, audit.json()["id"])
        entry = db.scalar(
            select(JournalEntry)
            .join(BusinessOperation, BusinessOperation.id == JournalEntry.operation_id)
            .where(BusinessOperation.loyalty_program_id == program_id)
            .order_by(JournalEntry.sequence)
        )
        assert audit_batch.status == "published" and audit_batch.solana_signature
        assert audit_batch.canonicalization_version == 1
    proof = client.get(
        f"/v1/admin/audit-batches/{audit.json()['id']}/proof/{entry.id}",
        headers=ADMIN,
    )
    assert proof.status_code == 200 and proof.json()["verified"] is True

    event = {"signature": "solana-signature-1", "instructionIndex": 0, "type": "MINT"}
    first_delivery = client.post(
        "/v1/webhooks/helius/solana",
        headers={"X-Helius-Auth": "local-helius-secret"},
        json=[event],
    )
    duplicate = client.post(
        "/v1/webhooks/helius/solana",
        headers={"X-Helius-Auth": "local-helius-secret"},
        json=[event],
    )
    assert first_delivery.json()["accepted"] == 1 and duplicate.json()["accepted"] == 0
    with SessionLocal() as db:
        assert len(db.scalars(select(SolanaWebhookEvent)).all()) == 1

    finalized_delivery = client.post(
        "/v1/webhooks/helius/solana",
        headers={"X-Helius-Auth": "local-helius-secret"},
        json={"signature": intent.signature, "slot": 42, "type": "transaction"},
    )
    assert finalized_delivery.json()["accepted"] == 1
    ReconciliationWorker().run_once()
    with SessionLocal() as db:
        finalized = db.get(SolanaTransactionIntent, intent.id)
        assert finalized.status == "finalized" and finalized.slot == 42

    activated = client.post(
        f"/v1/users/{user_id}/programs/{program_id}/activate-onchain",
        headers=headers,
    )
    assert activated.status_code == 200 and activated.json()["token_account_address"]


def test_unavailable_solana_keeps_ledger_and_retries_outbox(monkeypatch):
    client = fresh_client()
    company_id = company(client)
    program_id = program(client, company_id)
    headers, user_id = auth(client, "offline-user@ito.test")
    client.post(
        f"/v1/programs/{program_id}/cashback/issue",
        headers={"X-Actor-Email": ACTOR, "Idempotency-Key": "invoice:offline"},
        json={"customer_id": user_id, "invoice_id": "offline", "purchase_amount": "100.00"},
    )

    from app.services.blockchain import BlockchainService

    original = BlockchainService.settle_program
    monkeypatch.setattr(BlockchainService, "settle_program", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("rpc down")))
    result = ReconciliationWorker().run_once()
    assert result["reconciliation_mismatches"] == 0
    assert client.get("/v1/me/balances", headers=headers).json()[0]["available_balance"] == 500
    with SessionLocal() as db:
        event = db.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "settlement.execute"))
        intent = db.scalar(select(SolanaTransactionIntent).where(SolanaTransactionIntent.intent_type == "mint_to_vault"))
        assert event.status == "failed" and intent.status == "failed_retryable"
        event.next_attempt_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()

    monkeypatch.setattr(BlockchainService, "settle_program", original)
    ReconciliationWorker().run_once()
    with SessionLocal() as db:
        batch = db.scalar(select(SettlementBatch).where(SettlementBatch.loyalty_program_id == program_id))
        assert batch.status == "settled"
