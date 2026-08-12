import hashlib
import hmac
import json
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1 import (
    actor_user,
    bearer_customer,
    merchant_identity_email,
    money,
    program_json,
    to_cents,
)
from app.core.config import get_settings
from app.db.session import get_db
from app.models import (
    AuditBatch,
    BusinessOperation,
    ConversionRule,
    CreditLot,
    Customer,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    LoyaltyProgram,
    Organization,
    OutboxEvent,
    ReconciliationRun,
    SettlementBatch,
    SolanaTransactionIntent,
    SolanaWebhookEvent,
)
from app.services.economy import EconomyService
from app.services.ledger import LedgerService, ledger_fail
from app.services.transactions import TransactionService, fail
from app.services.wallet import WalletService


router = APIRouter(prefix="/v1", tags=["ledger-v1"])


class ProgramCreate(BaseModel):
    name: str
    token_symbol: str = Field(min_length=2, max_length=16, pattern=r"^[A-Z0-9]+$")
    cashback_rate_bps: int = Field(default=500, ge=1, le=5000)
    tokens_per_real: int = Field(default=100, ge=1, le=1_000_000)
    max_redemption_bps: int = Field(default=3000, ge=1, le=10_000)
    minimum_purchase_amount: Decimal = Field(default=Decimal("0"), ge=0)
    expiration_days: int | None = Field(default=None, ge=1, le=3650)
    settlement_mode: str = Field(default="aggregated", pattern=r"^(aggregated|individual)$")


class ProgramPatch(BaseModel):
    name: str | None = None
    cashback_rate_bps: int | None = Field(default=None, ge=1, le=5000)
    tokens_per_real: int | None = Field(default=None, ge=1, le=1_000_000)
    max_redemption_bps: int | None = Field(default=None, ge=1, le=10_000)
    minimum_purchase_amount: Decimal | None = Field(default=None, ge=0)
    expiration_days: int | None = Field(default=None, ge=1, le=3650)


class PoolFund(BaseModel):
    amount: int = Field(gt=0)
    reference: str = Field(min_length=1, max_length=200)


class CashbackIssue(BaseModel):
    customer_id: str
    invoice_id: str = Field(min_length=1, max_length=200)
    purchase_amount: Decimal = Field(gt=0)
    expires_at: datetime | None = None


class PrepaidPurchase(BaseModel):
    customer_id: str
    payment_reference: str = Field(min_length=1, max_length=200)
    paid_amount: Decimal = Field(gt=0)
    bonus_tokens: int = Field(default=0, ge=0)


class PrepaidRefund(BaseModel):
    customer_id: str
    refund_reference: str = Field(min_length=1, max_length=200)
    amount: Decimal = Field(gt=0)


class ConversionRuleCreate(BaseModel):
    numerator: int = Field(gt=0)
    denominator: int = Field(gt=0)
    starts_at: datetime
    ends_at: datetime | None = None
    max_total_amount: int | None = Field(default=None, gt=0)
    max_amount_per_user: int | None = Field(default=None, gt=0)


class ConversionRequest(BaseModel):
    rule_id: str
    source_amount: int = Field(gt=0)


class ItoIssue(BaseModel):
    customer_id: str
    amount: int = Field(gt=0)


class AuditBatchCreate(BaseModel):
    first_sequence: int = Field(gt=0)
    last_sequence: int = Field(gt=0)
    program_id: str | None = None


def require_admin(key: str | None) -> None:
    if key != get_settings().admin_api_key:
        fail(403, "ADMIN_FORBIDDEN", "Credencial administrativa inválida.")


def operation_json(operation: BusinessOperation) -> dict:
    return {
        "id": operation.id,
        "type": operation.operation_type,
        "company_id": operation.organization_id,
        "program_id": operation.loyalty_program_id,
        "user_id": operation.customer_id,
        "external_reference": operation.external_reference,
        "status": operation.status,
        "created_at": operation.created_at,
        "completed_at": operation.completed_at,
    }


@router.post("/companies/{company_id}/programs", status_code=201)
def create_company_program(
    company_id: str,
    payload: ProgramCreate,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    actor_user(db, company_id, actor_email, {"OWNER", "ADMIN"})
    company = db.get(Organization, company_id)
    if company is None or company.status != "approved":
        fail(409, "COMPANY_INACTIVE", "Empresa não aprovada.")
    program = LoyaltyProgram(
        organization_id=company_id,
        name=payload.name,
        points_name=payload.name,
        token_symbol=payload.token_symbol,
        cashback_rate_bps=payload.cashback_rate_bps,
        tokens_per_real=payload.tokens_per_real,
        max_redemption_bps=payload.max_redemption_bps,
        minimum_purchase_cents=to_cents(payload.minimum_purchase_amount),
        points_expire_days=payload.expiration_days,
        settlement_mode=payload.settlement_mode,
        status="draft",
    )
    db.add(program)
    db.flush()
    LedgerService(db).ensure_program(program)
    TransactionService(db).audit(
        action="program.created",
        entity_type="program",
        entity_id=program.id,
        actor_type="merchant_user",
        actor_id=None,
        after={"config_version": program.config_version},
    )
    db.commit()
    return program_json(program)


@router.get("/programs/{program_id}")
def get_program(program_id: str, db: Session = Depends(get_db)) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    return program_json(program)


@router.patch("/programs/{program_id}")
def patch_program(
    program_id: str,
    payload: ProgramPatch,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN"})
    before = program.config_version
    for field in ("name", "cashback_rate_bps", "tokens_per_real", "max_redemption_bps"):
        value = getattr(payload, field)
        if value is not None:
            setattr(program, field, value)
    if payload.minimum_purchase_amount is not None:
        program.minimum_purchase_cents = to_cents(payload.minimum_purchase_amount)
    if payload.expiration_days is not None:
        program.points_expire_days = payload.expiration_days
    program.config_version += 1
    TransactionService(db).audit(
        action="program.updated",
        entity_type="program",
        entity_id=program.id,
        actor_type="merchant_user",
        actor_id=None,
        before={"config_version": before},
        after={"config_version": program.config_version},
    )
    db.commit()
    return program_json(program)


@router.post("/programs/{program_id}/activate")
@router.post("/programs/{program_id}/token")
def activate_program(
    program_id: str,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN"})
    if program.status != "active":
        event = db.scalar(
            select(OutboxEvent).where(OutboxEvent.event_type == "program.activate", OutboxEvent.aggregate_id == program.id)
        )
        if event is None:
            db.add(OutboxEvent(event_type="program.activate", aggregate_type="program", aggregate_id=program.id, payload="{}"))
        program.status = "pending_blockchain"
        TransactionService(db).audit(
            action="program.activation_requested",
            entity_type="program",
            entity_id=program.id,
            actor_type="merchant_user",
            actor_id=None,
        )
    db.commit()
    return program_json(program)


@router.post("/programs/{program_id}/pause")
def pause_program(
    program_id: str,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN"})
    program.status = "paused"
    program.settlement_paused = True
    TransactionService(db).audit(
        action="program.paused",
        entity_type="program",
        entity_id=program.id,
        actor_type="merchant_user",
        actor_id=None,
    )
    db.commit()
    return program_json(program)


@router.get("/programs/{program_id}/token-status")
def token_status(program_id: str, db: Session = Depends(get_db)) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    return {
        "program_id": program.id,
        "status": program.status,
        "mint_address": program.mint_address,
        "vault_token_account_address": program.vault_token_account_address,
        "settlement_mode": program.settlement_mode,
        "settlement_paused": program.settlement_paused,
    }


@router.post("/programs/{program_id}/pools/promotional/fund")
def fund_promotional_pool(
    program_id: str,
    payload: PoolFund,
    actor_email: str = Depends(merchant_identity_email),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN"})
    ledger = LedgerService(db)
    operation, created = ledger.operation(
        operation_type="promotional_pool_funding",
        idempotency_key=idempotency_key,
        request=payload.model_dump(),
        organization_id=program.organization_id,
        loyalty_program_id=program.id,
        external_reference=payload.reference,
    )
    if created:
        asset = ledger.ensure_program(program)
        authorized = ledger.account(
            asset,
            "program_authorized_issuance",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        pool = ledger.account(
            asset,
            "program_promotional_pool",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        ledger.post(operation, "promotional_pool_funding", [(authorized, -payload.amount), (pool, payload.amount)])
        TransactionService(db).audit(
            action="program.promotional_pool_funded",
            entity_type="business_operation",
            entity_id=operation.id,
            actor_type="merchant_user",
            actor_id=None,
            after={"amount": payload.amount, "program_id": program.id},
        )
    db.commit()
    return operation_json(operation)


@router.post("/programs/{program_id}/cashback/issue", status_code=201)
def issue_cashback(
    program_id: str,
    payload: CashbackIssue,
    actor_email: str = Depends(merchant_identity_email),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    program = db.get(LoyaltyProgram, program_id)
    customer = db.get(Customer, payload.customer_id)
    if program is None or customer is None:
        fail(404, "RESOURCE_NOT_FOUND", "Programa ou usuário não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "CASHIER"})
    cents = to_cents(payload.purchase_amount)
    amount = cents * program.cashback_rate_bps * program.tokens_per_real // 1_000_000
    WalletService(db).join_program(customer, program)
    operation = EconomyService(db).issue_credit(
        program=program,
        customer=customer,
        amount=amount,
        lot_type="cashback",
        external_reference=payload.invoice_id,
        idempotency_key=idempotency_key,
        expires_at=payload.expires_at,
    )
    db.commit()
    return operation_json(operation)


@router.post("/operations/{operation_id}/reverse")
def reverse_operation(
    operation_id: str,
    actor_email: str = Depends(merchant_identity_email),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    operation = db.get(BusinessOperation, operation_id)
    if operation is None or operation.organization_id is None:
        fail(404, "OPERATION_NOT_FOUND", "Operação não encontrada.")
    actor_user(db, operation.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER"})
    lots = db.scalars(select(CreditLot).where(CreditLot.operation_id == operation.id).with_for_update()).all()
    if any(int(lot.remaining_amount) != int(lot.original_amount) for lot in lots):
        ledger_fail("OPERATION_ALREADY_CONSUMED", "A operação possui lote já consumido e exige recuperação.")
    reversal = LedgerService(db).reverse_operation(operation, idempotency_key=idempotency_key)
    for lot in lots:
        lot.remaining_amount = 0
        lot.status = "reversed"
    if operation.loyalty_program_id and operation.customer_id:
        program = db.get(LoyaltyProgram, operation.loyalty_program_id)
        if program:
            LedgerService(db).sync_wallet_cache(program, operation.customer_id)
    TransactionService(db).audit(
        action="ledger.operation_reversed",
        entity_type="business_operation",
        entity_id=operation.id,
        actor_type="merchant_user",
        actor_id=None,
        after={"reversal_operation_id": reversal.id},
    )
    db.commit()
    return operation_json(reversal)


@router.post("/programs/{program_id}/prepaid/purchase", status_code=201)
def prepaid_purchase(
    program_id: str,
    payload: PrepaidPurchase,
    actor_email: str = Depends(merchant_identity_email),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    program = db.get(LoyaltyProgram, program_id)
    customer = db.get(Customer, payload.customer_id)
    if program is None or customer is None:
        fail(404, "RESOURCE_NOT_FOUND", "Programa ou usuário não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER"})
    WalletService(db).join_program(customer, program)
    operation = EconomyService(db).prepaid_purchase(
        program=program,
        customer=customer,
        payment_reference=payload.payment_reference,
        paid_amount_cents=to_cents(payload.paid_amount),
        bonus_tokens=payload.bonus_tokens,
        idempotency_key=idempotency_key,
    )
    db.commit()
    return operation_json(operation)


@router.post("/programs/{program_id}/prepaid/refund")
def prepaid_refund(
    program_id: str,
    payload: PrepaidRefund,
    actor_email: str = Depends(merchant_identity_email),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    program = db.get(LoyaltyProgram, program_id)
    customer = db.get(Customer, payload.customer_id)
    if program is None or customer is None:
        fail(404, "RESOURCE_NOT_FOUND", "Programa ou usuário não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER"})
    operation = EconomyService(db).refund_prepaid(
        program=program,
        customer=customer,
        refund_reference=payload.refund_reference,
        amount_cents=to_cents(payload.amount),
        idempotency_key=idempotency_key,
    )
    db.commit()
    return operation_json(operation)


@router.get("/programs/{program_id}/prepaid/reserve-status")
def prepaid_reserve_status(
    program_id: str,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "ANALYST"})
    ledger = LedgerService(db)
    brl = ledger.ensure_asset("BRL_CENT", "brl", decimals=0)
    outstanding = ledger.account(
        brl,
        "program_prepaid_outstanding",
        organization_id=program.organization_id,
        loyalty_program_id=program.id,
    )
    reserve = ledger.account(
        brl,
        "program_cash_reserve_control",
        organization_id=program.organization_id,
        loyalty_program_id=program.id,
        allow_negative=True,
    )
    return {
        "program_id": program.id,
        "outstanding_amount": money(ledger.balance(outstanding)),
        "reserve_control_amount": money(abs(ledger.balance(reserve))),
        "covered": abs(ledger.balance(reserve)) >= ledger.balance(outstanding),
    }


@router.post("/programs/{program_id}/conversion-rules", status_code=201)
def create_conversion_rule(
    program_id: str,
    payload: ConversionRuleCreate,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    actor_user(db, program.organization_id, actor_email, {"OWNER", "ADMIN"})
    rule = EconomyService(db).create_conversion_rule(program=program, **payload.model_dump())
    db.commit()
    return {"id": rule.id, "program_id": program.id, "version": rule.version, "status": rule.status}


@router.get("/conversion-rules")
def list_conversion_rules(db: Session = Depends(get_db)) -> list[dict]:
    rules = db.scalars(select(ConversionRule).where(ConversionRule.status == "active")).all()
    return [
        {
            "id": rule.id,
            "source_asset_id": rule.source_asset_id,
            "destination_asset_id": rule.destination_asset_id,
            "numerator": int(rule.numerator),
            "denominator": int(rule.denominator),
            "version": rule.version,
            "starts_at": rule.starts_at,
            "ends_at": rule.ends_at,
        }
        for rule in rules
    ]


@router.post("/conversions/quote")
def conversion_quote(
    payload: ConversionRequest,
    customer: Customer = Depends(bearer_customer),
    db: Session = Depends(get_db),
) -> dict:
    rule = db.get(ConversionRule, payload.rule_id)
    if rule is None:
        fail(404, "CONVERSION_RULE_NOT_FOUND", "Regra não encontrada.")
    return EconomyService(db).conversion_quote(rule, customer.id, payload.source_amount)


@router.post("/conversions/confirm")
def conversion_confirm(
    payload: ConversionRequest,
    customer: Customer = Depends(bearer_customer),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    rule = db.get(ConversionRule, payload.rule_id)
    if rule is None:
        fail(404, "CONVERSION_RULE_NOT_FOUND", "Regra não encontrada.")
    program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.asset_id == rule.destination_asset_id))
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa de destino não encontrado.")
    WalletService(db).join_program(customer, program)
    operation = EconomyService(db).convert(
        rule=rule,
        program=program,
        customer=customer,
        source_amount=payload.source_amount,
        idempotency_key=idempotency_key,
    )
    db.commit()
    return operation_json(operation)


@router.post("/admin/ito/issue", status_code=201)
def issue_ito(
    payload: ItoIssue,
    x_admin_key: str | None = Header(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    require_admin(x_admin_key)
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe Idempotency-Key.")
    customer = db.get(Customer, payload.customer_id)
    if customer is None:
        fail(404, "USER_NOT_FOUND", "Usuário não encontrado.")
    operation = EconomyService(db).issue_ito(customer, payload.amount, idempotency_key)
    TransactionService(db).audit(
        action="ito.issued",
        entity_type="business_operation",
        entity_id=operation.id,
        actor_type="admin",
        actor_id="admin_api",
        after={"amount": payload.amount, "customer_id": customer.id},
    )
    db.commit()
    return operation_json(operation)


@router.get("/users/{user_id}/programs/{program_id}/lots")
def user_lots(
    user_id: str,
    program_id: str,
    customer: Customer = Depends(bearer_customer),
    db: Session = Depends(get_db),
) -> list[dict]:
    if customer.id != user_id:
        fail(403, "USER_FORBIDDEN", "Acesso apenas aos próprios lotes.")
    lots = db.scalars(
        select(CreditLot)
        .where(CreditLot.customer_id == user_id, CreditLot.loyalty_program_id == program_id)
        .order_by(CreditLot.issued_at.desc())
    ).all()
    return [
        {
            "id": lot.id,
            "type": lot.lot_type,
            "original_amount": int(lot.original_amount),
            "remaining_amount": int(lot.remaining_amount),
            "refund_policy": lot.refund_policy,
            "expires_at": lot.expires_at,
            "status": lot.status,
        }
        for lot in lots
    ]


@router.post("/users/{user_id}/wallet")
def provision_wallet(
    user_id: str,
    customer: Customer = Depends(bearer_customer),
    db: Session = Depends(get_db),
) -> dict:
    if customer.id != user_id:
        fail(403, "USER_FORBIDDEN", "Acesso apenas à própria carteira.")
    wallet = WalletService(db).get_or_create_wallet(customer)
    db.commit()
    return {"wallet_address": wallet.wallet_address, "custody_status": wallet.custody_status}


@router.post("/users/{user_id}/programs/{program_id}/activate-onchain")
def activate_user_onchain(
    user_id: str,
    program_id: str,
    customer: Customer = Depends(bearer_customer),
    db: Session = Depends(get_db),
) -> dict:
    if customer.id != user_id:
        fail(403, "USER_FORBIDDEN", "Acesso apenas à própria carteira.")
    program = db.get(LoyaltyProgram, program_id)
    if program is None or program.status != "active":
        fail(409, "PROGRAM_INACTIVE", "Programa inativo.")
    balance = WalletService(db).activate_onchain(customer, program)
    db.commit()
    return {"program_id": program.id, "token_account_address": balance.token_account_address, "status": "active"}


@router.get("/solana/transactions/{intent_id}")
def solana_intent(
    intent_id: str,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    require_admin(x_admin_key)
    intent = db.get(SolanaTransactionIntent, intent_id)
    if intent is None:
        fail(404, "SOLANA_INTENT_NOT_FOUND", "Intent não encontrada.")
    return {
        "id": intent.id,
        "type": intent.intent_type,
        "status": intent.status,
        "signature": intent.signature,
        "attempt_count": intent.attempt_count,
        "last_error": intent.last_error,
    }


@router.post("/webhooks/helius/solana", status_code=202)
async def helius_webhook(
    request: Request,
    x_helius_auth: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if not hmac.compare_digest(x_helius_auth or "", get_settings().helius_webhook_secret):
        fail(401, "WEBHOOK_UNAUTHORIZED", "Assinatura do webhook inválida.")
    payload = await request.json()
    events = payload if isinstance(payload, list) else [payload]
    accepted = 0
    for item in events:
        signature = str(item.get("signature") or "")
        instruction_index = int(item.get("instruction_index") or item.get("instructionIndex") or 0)
        event_type = str(item.get("type") or "transaction")
        if not signature:
            continue
        existing = db.scalar(
            select(SolanaWebhookEvent).where(
                SolanaWebhookEvent.signature == signature,
                SolanaWebhookEvent.instruction_index == instruction_index,
                SolanaWebhookEvent.event_type == event_type,
            )
        )
        if existing:
            continue
        db.add(
            SolanaWebhookEvent(
                signature=signature,
                instruction_index=instruction_index,
                event_type=event_type,
                payload=json.dumps(item, separators=(",", ":"), sort_keys=True),
            )
        )
        accepted += 1
    db.commit()
    return {"accepted": accepted}


@router.get("/admin/reconciliations")
def list_reconciliations(
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    require_admin(x_admin_key)
    rows = db.scalars(select(ReconciliationRun).order_by(ReconciliationRun.started_at.desc()).limit(100)).all()
    return [
        {
            "id": row.id,
            "type": row.reconciliation_type,
            "program_id": row.loyalty_program_id,
            "status": row.status,
            "expected": int(row.expected_value or 0),
            "actual": int(row.actual_value or 0),
            "difference": int(row.difference or 0),
        }
        for row in rows
    ]


@router.post("/admin/reconciliations/run")
def run_reconciliation(
    program_id: str,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    require_admin(x_admin_key)
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    cache = LedgerService(db).reconcile_cache(program.id)
    vault = EconomyService(db).reconcile_settlements(program)
    TransactionService(db).audit(
        action="reconciliation.executed",
        entity_type="program",
        entity_id=program.id,
        actor_type="admin",
        actor_id="admin_api",
        after={"cache_status": cache.status, "vault_status": vault.status},
    )
    db.commit()
    return {"cache_status": cache.status, "vault_status": vault.status, "settlement_paused": program.settlement_paused}


@router.get("/admin/settlements")
def list_settlements(
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    require_admin(x_admin_key)
    batches = db.scalars(select(SettlementBatch).order_by(SettlementBatch.created_at.desc()).limit(100)).all()
    return [
        {
            "id": batch.id,
            "program_id": batch.loyalty_program_id,
            "status": batch.status,
            "net_supply_delta": int(batch.net_supply_delta),
            "ledger_closing_balance": int(batch.ledger_closing_balance),
            "intent_id": batch.solana_intent_id,
        }
        for batch in batches
    ]


@router.post("/admin/settlements/{batch_id}/retry")
def retry_settlement(
    batch_id: str,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    require_admin(x_admin_key)
    batch = db.get(SettlementBatch, batch_id)
    if batch is None:
        fail(404, "SETTLEMENT_NOT_FOUND", "Liquidação não encontrada.")
    event = db.scalar(
        select(OutboxEvent).where(OutboxEvent.event_type == "settlement.execute", OutboxEvent.aggregate_id == batch.id)
    )
    if event is None:
        db.add(
            OutboxEvent(
                event_type="settlement.execute",
                aggregate_type="settlement_batch",
                aggregate_id=batch.id,
                payload=json.dumps({"batch_id": batch.id}),
            )
        )
    else:
        event.status = "pending"
        event.next_attempt_at = None
    if batch.solana_intent_id:
        intent = db.get(SolanaTransactionIntent, batch.solana_intent_id)
        if intent:
            intent.status = "created"
    TransactionService(db).audit(
        action="settlement.retry_scheduled",
        entity_type="settlement_batch",
        entity_id=batch.id,
        actor_type="admin",
        actor_id="admin_api",
    )
    db.commit()
    return {"id": batch.id, "status": "retry_scheduled"}


@router.get("/admin/dead-letter")
def dead_letter(
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> list[dict]:
    require_admin(x_admin_key)
    events = db.scalars(select(OutboxEvent).where(OutboxEvent.status == "dead_letter")).all()
    return [{"id": event.id, "event_type": event.event_type, "last_error": event.last_error} for event in events]


@router.post("/admin/audit-batches", status_code=201)
def create_audit_batch(
    payload: AuditBatchCreate,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    require_admin(x_admin_key)
    if payload.last_sequence < payload.first_sequence:
        fail(422, "AUDIT_RANGE_INVALID", "Intervalo inválido.")
    batch = LedgerService(db).build_audit_batch(payload.first_sequence, payload.last_sequence, payload.program_id)
    db.add(
        OutboxEvent(
            event_type="audit.publish",
            aggregate_type="audit_batch",
            aggregate_id=batch.id,
            payload=json.dumps({"batch_id": batch.id, "merkle_root": batch.merkle_root}),
        )
    )
    TransactionService(db).audit(
        action="audit_batch.created",
        entity_type="audit_batch",
        entity_id=batch.id,
        actor_type="admin",
        actor_id="admin_api",
        after={"first_sequence": batch.first_sequence, "last_sequence": batch.last_sequence},
    )
    db.commit()
    return {"id": batch.id, "entry_count": batch.entry_count, "merkle_root": batch.merkle_root, "status": batch.status}


@router.get("/admin/audit-batches/{batch_id}/proof/{entry_id}")
def audit_proof(
    batch_id: str,
    entry_id: str,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    require_admin(x_admin_key)
    batch = db.get(AuditBatch, batch_id)
    entry = db.get(JournalEntry, entry_id)
    if batch is None or entry is None or not batch.first_sequence <= entry.sequence <= batch.last_sequence:
        fail(404, "AUDIT_ENTRY_NOT_FOUND", "Lançamento não pertence ao lote.")
    entries = db.scalars(
        select(JournalEntry)
        .where(JournalEntry.sequence >= batch.first_sequence, JournalEntry.sequence <= batch.last_sequence)
        .order_by(JournalEntry.sequence)
    ).all()
    ids = [item.id for item in entries]
    index = ids.index(entry.id)
    leaves = json.loads(batch.leaves_json)
    proof = LedgerService.merkle_proof(leaves, index)
    return {
        "entry_id": entry.id,
        "leaf": leaves[index],
        "proof": proof,
        "root": batch.merkle_root,
        "verified": LedgerService.verify_merkle_proof(leaves[index], proof, batch.merkle_root),
    }
