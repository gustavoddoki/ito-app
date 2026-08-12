"""PostgreSQL-only ledger smoke; exits non-zero on any invariant failure."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import (
    AccountBalance,
    BusinessOperation,
    Customer,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    LoyaltyProgram,
    Organization,
    SettlementBatch,
    User,
)
from app.services.economy import EconomyService
from app.services.ledger import LedgerService
from app.services.transactions import OutboxService, TransactionService
from app.services.wallet import WalletService


suffix = uuid4().hex[:10]
with SessionLocal() as db:
    owner = User(email=f"postgres-{suffix}@ito.test", role="owner")
    organization = Organization(name="Postgres Ledger", slug=f"postgres-ledger-{suffix}", status="approved")
    customer = Customer(email=f"customer-{suffix}@ito.test", status="active")
    db.add_all([owner, organization, customer])
    db.flush()
    program = LoyaltyProgram(
        organization_id=organization.id,
        name="Postgres Token",
        token_symbol=f"PG{suffix[:4].upper()}",
        cashback_rate_bps=500,
        tokens_per_real=100,
        max_redemption_bps=10000,
        status="active",
        mint_address=f"mint-{suffix}",
        vault_token_account_address=f"vault-{suffix}",
    )
    db.add(program)
    db.flush()
    WalletService(db).join_program(customer, program)
    issued = EconomyService(db).issue_credit(
        program=program,
        customer=customer,
        amount=1000,
        lot_type="cashback",
        external_reference=f"invoice-{suffix}",
        idempotency_key=f"invoice:{suffix}",
    )
    ids = {"program": program.id, "customer": customer.id, "organization": organization.id, "issued": issued.id}
    db.commit()


def reserve(index: int) -> dict:
    with SessionLocal() as db:
        try:
            customer = db.get(Customer, ids["customer"])
            redemption = TransactionService(db).create_redemption(
                customer=customer,
                organization_id=ids["organization"],
                purchase_amount_cents=100_000,
                requested_tokens=800,
                idempotency_key=f"postgres-concurrent:{suffix}:{index}",
            )
            db.commit()
            return {"status": "reserved", "amount": redemption.approved_token_amount}
        except HTTPException as exc:
            db.rollback()
            return {"status": exc.detail.get("code"), "amount": 0}


with ThreadPoolExecutor(max_workers=2) as executor:
    reservations = list(executor.map(reserve, range(2)))

with SessionLocal() as db:
    program = db.get(LoyaltyProgram, ids["program"])
    ledger = LedgerService(db)
    available = ledger.user_balance(program, ids["customer"])
    pending = ledger.user_balance(program, ids["customer"], "user_pending")
    assert available >= 0 and available + pending == 1000
    assert sum(item["amount"] for item in reservations) <= 1000

    totals = db.execute(
        select(JournalLine.journal_entry_id, JournalLine.asset_id, func.sum(JournalLine.amount))
        .group_by(JournalLine.journal_entry_id, JournalLine.asset_id)
    ).all()
    assert totals and all(int(total) == 0 for _, _, total in totals)
    assert not db.execute(
        select(AccountBalance.account_id)
        .join(LedgerAccount, LedgerAccount.id == AccountBalance.account_id)
        .where(LedgerAccount.allow_negative.is_(False), AccountBalance.balance < 0)
    ).all()

    before = {row.account_id: int(row.balance) for row in db.scalars(select(AccountBalance)).all()}
    rebuilt = ledger.rebuild_balances()
    assert rebuilt == before

    batch = EconomyService(db).create_settlement(program)
    assert batch is not None
    db.flush()
    OutboxService(db).process_pending()
    db.flush()
    assert batch.status == "settled"

    first = int(db.scalar(select(func.min(JournalEntry.sequence))))
    last = int(db.scalar(select(func.max(JournalEntry.sequence))))
    audit = ledger.build_audit_batch(first, last, program.id)
    leaves = json.loads(audit.leaves_json)
    proof = ledger.merkle_proof(leaves, 0)
    assert ledger.verify_merkle_proof(leaves[0], proof, audit.merkle_root)
    db.commit()

print(
    json.dumps(
        {
            "database": "postgresql",
            "reservations": reservations,
            "available": available,
            "pending": pending,
            "journal_asset_groups": len(totals),
            "settlement_status": "settled",
            "merkle_verified": True,
        }
    )
)
