"""PostgreSQL concurrency checks required by the ledger architecture."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.models import ConversionRule, CreditLot, Customer, JournalLine, LoyaltyProgram, Organization, TokenRedemption
from app.services.economy import EconomyService
from app.services.ledger import LedgerService
from app.services.transactions import TransactionService
from app.services.wallet import WalletService


suffix = uuid4().hex[:10]
with SessionLocal() as db:
    organization = Organization(name="Concurrency", slug=f"concurrency-{suffix}", status="approved")
    conversion_user = Customer(email=f"conversion-{suffix}@ito.test", status="active")
    refund_user = Customer(email=f"refund-{suffix}@ito.test", status="active")
    expiration_user = Customer(email=f"expiration-{suffix}@ito.test", status="active")
    db.add_all([organization, conversion_user, refund_user, expiration_user])
    db.flush()
    program = LoyaltyProgram(
        organization_id=organization.id,
        name="Concurrency Token",
        token_symbol=f"CC{suffix[:4].upper()}",
        cashback_rate_bps=500,
        tokens_per_real=100,
        max_redemption_bps=10000,
        status="active",
        mint_address=f"mint-{suffix}",
        vault_token_account_address=f"vault-{suffix}",
    )
    db.add(program)
    db.flush()
    economy = EconomyService(db)
    for customer in (conversion_user, refund_user, expiration_user):
        WalletService(db).join_program(customer, program)
    economy.issue_ito(conversion_user, 100, f"ito:{suffix}")
    rule = economy.create_conversion_rule(
        program=program,
        numerator=1,
        denominator=1,
        starts_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        max_amount_per_user=60,
    )
    economy.prepaid_purchase(
        program=program,
        customer=refund_user,
        payment_reference=f"pix-{suffix}",
        paid_amount_cents=1000,
        bonus_tokens=0,
        idempotency_key=f"prepaid:{suffix}",
    )
    economy.issue_credit(
        program=program,
        customer=expiration_user,
        amount=500,
        lot_type="cashback",
        external_reference=f"expired-{suffix}",
        idempotency_key=f"expired:{suffix}",
        expires_at=datetime.now(timezone.utc) - timedelta(seconds=1),
    )
    ids = {
        "organization": organization.id,
        "program": program.id,
        "rule": rule.id,
        "conversion_user": conversion_user.id,
        "refund_user": refund_user.id,
        "expiration_user": expiration_user.id,
    }
    db.commit()


def outcome(work):
    try:
        return work()
    except HTTPException as exc:
        return {"status": exc.detail.get("code"), "amount": 0}
    except Exception as exc:
        return {"status": type(exc).__name__, "amount": 0}


conversion_barrier = Barrier(2)


def convert(index: int) -> dict:
    def work():
        with SessionLocal() as db:
            conversion_barrier.wait()
            operation = EconomyService(db).convert(
                rule=db.get(ConversionRule, ids["rule"]),
                program=db.get(LoyaltyProgram, ids["program"]),
                customer=db.get(Customer, ids["conversion_user"]),
                source_amount=60,
                idempotency_key=f"conversion:{suffix}:{index}",
            )
            db.commit()
            return {"status": operation.status, "amount": 60}

    return outcome(work)


with ThreadPoolExecutor(max_workers=2) as executor:
    conversions = list(executor.map(convert, range(2)))

with SessionLocal() as db:
    program = db.get(LoyaltyProgram, ids["program"])
    ledger = LedgerService(db)
    ito = ledger.ensure_asset("ITO", "ito_token", decimals=0, token_program="token_2022")
    ito_account = ledger.account(ito, "user_available", customer_id=ids["conversion_user"])
    assert sum(item["amount"] for item in conversions) == 60
    assert ledger.balance(ito_account) == 40
    assert ledger.user_balance(program, ids["conversion_user"]) == 60


refund_barrier = Barrier(2)


def refund() -> dict:
    def work():
        with SessionLocal() as db:
            refund_barrier.wait()
            operation = EconomyService(db).refund_prepaid(
                program=db.get(LoyaltyProgram, ids["program"]),
                customer=db.get(Customer, ids["refund_user"]),
                refund_reference=f"refund-{suffix}",
                amount_cents=800,
                idempotency_key=f"refund:{suffix}",
            )
            db.commit()
            return {"status": operation.status, "amount": 800}

    return outcome(work)


def reserve_refund_user() -> dict:
    def work():
        with SessionLocal() as db:
            refund_barrier.wait()
            redemption = TransactionService(db).create_redemption(
                customer=db.get(Customer, ids["refund_user"]),
                organization_id=ids["organization"],
                purchase_amount_cents=100_000,
                requested_tokens=800,
                idempotency_key=f"refund-race:{suffix}",
            )
            db.commit()
            return {"status": redemption.status, "amount": redemption.approved_token_amount}

    return outcome(work)


with ThreadPoolExecutor(max_workers=2) as executor:
    refund_race = [executor.submit(refund), executor.submit(reserve_refund_user)]
    refund_race = [future.result() for future in refund_race]

with SessionLocal() as db:
    program = db.get(LoyaltyProgram, ids["program"])
    ledger = LedgerService(db)
    available = ledger.user_balance(program, ids["refund_user"])
    pending = ledger.user_balance(program, ids["refund_user"], "user_pending")
    paid_lot = db.scalar(
        select(CreditLot).where(CreditLot.customer_id == ids["refund_user"], CreditLot.lot_type == "paid")
    )
    assert available >= 0 and pending >= 0
    assert int(paid_lot.remaining_amount) == available + pending


expiration_barrier = Barrier(2)


def expire() -> dict:
    def work():
        with SessionLocal() as db:
            expiration_barrier.wait()
            count = EconomyService(db).expire_lots()
            db.commit()
            return {"status": "expired", "amount": count}

    return outcome(work)


def reserve_expiration_user() -> dict:
    def work():
        with SessionLocal() as db:
            expiration_barrier.wait()
            redemption = TransactionService(db).create_redemption(
                customer=db.get(Customer, ids["expiration_user"]),
                organization_id=ids["organization"],
                purchase_amount_cents=100_000,
                requested_tokens=500,
                idempotency_key=f"expiration-race:{suffix}",
            )
            db.commit()
            return {"status": redemption.status, "amount": redemption.approved_token_amount}

    return outcome(work)


with ThreadPoolExecutor(max_workers=2) as executor:
    expiration_race = [executor.submit(expire), executor.submit(reserve_expiration_user)]
    expiration_race = [future.result() for future in expiration_race]

with SessionLocal() as db:
    program = db.get(LoyaltyProgram, ids["program"])
    redemption = db.scalar(select(TokenRedemption).where(TokenRedemption.customer_id == ids["expiration_user"]))
    if redemption is not None and redemption.status == "reserved":
        TransactionService(db).cancel_redemption(redemption, expired=True)
        db.flush()
    EconomyService(db).expire_lots()
    db.commit()
    assert LedgerService(db).user_balance(program, ids["expiration_user"]) == 0
    assert LedgerService(db).user_balance(program, ids["expiration_user"], "user_pending") == 0
    lot = db.scalar(select(CreditLot).where(CreditLot.customer_id == ids["expiration_user"]))
    assert lot.status == "expired"
    totals = db.execute(
        select(JournalLine.journal_entry_id, JournalLine.asset_id, func.sum(JournalLine.amount))
        .group_by(JournalLine.journal_entry_id, JournalLine.asset_id)
    ).all()
    assert all(int(total) == 0 for _, _, total in totals)

print(json.dumps({"conversions": conversions, "refund_race": refund_race, "expiration_race": expiration_race}))
