from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import code_digest, issue_session, revoke_session, rotate_session, verify_access_token
from app.db.session import get_db
from app.models import (
    AuthChallenge,
    AuthSession,
    AuditLog,
    CashbackTransaction,
    Customer,
    LoyaltyProgram,
    Notification,
    Organization,
    OrganizationLocation,
    OrganizationMember,
    OutboxEvent,
    PointsLedger,
    Purchase,
    PurchaseQRCode,
    RecoveryCase,
    ReconciliationRun,
    SettlementBatch,
    SolanaTransactionIntent,
    TokenRedemption,
    User,
    WalletBalance,
)
from app.services.transactions import TransactionService, aware, fail
from app.services.wallet import WalletService
from app.services.ledger import LedgerService


router = APIRouter(prefix="/v1", tags=["v1"])


class AuthStart(BaseModel):
    email: str | None = None
    phone: str | None = None
    name: str | None = None
    device_id: str | None = Field(default=None, max_length=160)


class AuthVerify(BaseModel):
    challenge_id: str
    code: str = Field(min_length=6, max_length=6)
    device_id: str | None = Field(default=None, max_length=160)


class RefreshRequest(BaseModel):
    refresh_token: str
    device_id: str | None = Field(default=None, max_length=160)


class MerchantCreate(BaseModel):
    legal_name: str
    trade_name: str
    document_number: str = Field(min_length=11, max_length=18)
    slug: str = Field(min_length=2, max_length=120, pattern=r"^[a-z0-9-]+$")
    timezone: str = "America/Sao_Paulo"


class UnitCreate(BaseModel):
    merchant_id: str
    name: str
    address: str
    city: str | None = None
    neighborhood: str | None = None
    latitude: str | None = None
    longitude: str | None = None


class ProgramCreate(BaseModel):
    merchant_id: str
    name: str
    token_symbol: str = Field(min_length=2, max_length=16, pattern=r"^[A-Z0-9]+$")
    cashback_rate_bps: int = Field(default=500, ge=1, le=5000)
    tokens_per_real: int = Field(default=100, ge=1, le=1_000_000)
    max_redemption_bps: int = Field(default=3000, ge=1, le=10000)
    minimum_purchase_amount: Decimal = Field(default=Decimal("0"), ge=0)


class ProgramUpdate(BaseModel):
    merchant_id: str
    name: str | None = None
    cashback_rate_bps: int | None = Field(default=None, ge=1, le=5000)
    tokens_per_real: int | None = Field(default=None, ge=1, le=1_000_000)
    max_redemption_bps: int | None = Field(default=None, ge=1, le=10000)
    minimum_purchase_amount: Decimal | None = Field(default=None, ge=0)


class PurchaseCreate(BaseModel):
    merchant_id: str
    program_id: str | None = None
    unit_id: str
    external_reference: str = Field(min_length=1, max_length=160)
    gross_amount: Decimal = Field(gt=0)
    token_discount_amount: Decimal = Field(default=Decimal("0"), ge=0)
    ineligible_amount: Decimal = Field(default=Decimal("0"), ge=0)
    purchased_at: datetime | None = None


class PurchaseQRCreate(BaseModel):
    expires_in_seconds: int = Field(default=180, ge=30, le=900)


class ScanRequest(BaseModel):
    qr_payload: str = Field(min_length=20, max_length=4096)
    device_id: str | None = Field(default=None, max_length=160)


class RedemptionQuoteRequest(BaseModel):
    merchant_id: str
    purchase_amount: Decimal = Field(gt=0)
    requested_token_amount: int = Field(gt=0)


class RedemptionCreate(RedemptionQuoteRequest):
    pass


class RedemptionConfirmRequest(BaseModel):
    qr_payload: str = Field(min_length=20, max_length=4096)


def to_cents(value: Decimal) -> int:
    normalized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if normalized != value:
        fail(422, "AMOUNT_INVALID", "Valores monetários aceitam no máximo duas casas decimais.")
    return int(normalized * 100)


def money(cents: int) -> str:
    return f"{Decimal(cents) / 100:.2f}"


def bearer_customer(authorization: str | None = Header(default=None), db: Session = Depends(get_db)) -> Customer:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED", "message": "Autenticação obrigatória."})
    customer = db.get(Customer, verify_access_token(authorization.split(" ", 1)[1]))
    if customer is None or customer.status != "active":
        raise HTTPException(status_code=401, detail={"code": "AUTH_INVALID", "message": "Conta inválida ou inativa."})
    return customer


def actor_user(db: Session, organization_id: str, actor_email: str | None, allowed_roles: set[str] | None = None) -> User:
    if not actor_email:
        raise HTTPException(status_code=401, detail={"code": "MERCHANT_AUTH_REQUIRED", "message": "Informe X-Actor-Email."})
    user = db.scalar(select(User).where(User.email == actor_email))
    membership = None if user is None else db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user.id,
        )
    )
    if user is None or membership is None:
        raise HTTPException(status_code=403, detail={"code": "MERCHANT_FORBIDDEN", "message": "Usuário sem acesso ao estabelecimento."})
    if allowed_roles and membership.role.upper() not in allowed_roles:
        raise HTTPException(status_code=403, detail={"code": "MERCHANT_FORBIDDEN", "message": "Perfil sem permissão para esta ação."})
    return user


def merchant_identity_email(
    authorization: str | None = Header(default=None),
    x_actor_email: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> str:
    if authorization and authorization.lower().startswith("bearer "):
        customer = db.get(Customer, verify_access_token(authorization.split(" ", 1)[1]))
        if customer and customer.email:
            return customer.email
    if get_settings().environment.lower() in {"local", "test", "development"} and x_actor_email:
        return x_actor_email
    fail(401, "MERCHANT_AUTH_REQUIRED", "Autenticação do estabelecimento obrigatória.")


def start_auth(payload: AuthStart, db: Session) -> dict:
    if not payload.email and not payload.phone:
        fail(422, "AUTH_CONTACT_REQUIRED", "Informe e-mail ou telefone.")
    customer = WalletService(db).get_or_create_customer(email=payload.email, phone=payload.phone, name=payload.name)
    recent = db.scalar(
        select(func.count(AuthChallenge.id)).where(
            AuthChallenge.customer_id == customer.id,
            AuthChallenge.created_at >= datetime.now(timezone.utc) - timedelta(minutes=10),
        )
    )
    if int(recent or 0) >= 5:
        fail(429, "AUTH_RATE_LIMITED", "Muitas tentativas. Aguarde alguns minutos.")
    settings = get_settings()
    challenge = AuthChallenge(
        customer_id=customer.id,
        code_hash=code_digest(settings.auth_code),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db.add(challenge)
    db.commit()
    response = {"challenge_id": challenge.id, "expires_in": 300}
    if settings.environment.lower() in {"local", "test", "development"}:
        response["dev_code"] = settings.auth_code
    return response


def customer_json(customer: Customer) -> dict:
    return {
        "id": customer.id,
        "name": customer.name,
        "email": customer.email,
        "phone": customer.phone,
        "status": customer.status,
        "created_at": customer.created_at,
    }


def merchant_json(merchant: Organization) -> dict:
    return {
        "id": merchant.id,
        "legal_name": merchant.description or merchant.name,
        "trade_name": merchant.name,
        "document_number": None,
        "status": merchant.status,
        "timezone": merchant.timezone,
        "created_at": merchant.created_at,
    }


def program_json(program: LoyaltyProgram) -> dict:
    return {
        "id": program.id,
        "merchant_id": program.organization_id,
        "name": program.name,
        "token": {
            "name": program.points_name,
            "symbol": program.token_symbol,
            "decimals": 0,
            "mint_address": program.mint_address,
            "asset_id": program.asset_id,
            "vault_token_account_address": program.vault_token_account_address,
        },
        "cashback_rate_bps": program.cashback_rate_bps,
        "cashback_rate": f"{Decimal(program.cashback_rate_bps) / 100:.2f}",
        "tokens_per_real": program.tokens_per_real,
        "max_redemption_bps": program.max_redemption_bps,
        "minimum_purchase_amount": money(program.minimum_purchase_cents),
        "status": program.status,
        "config_version": program.config_version,
        "settlement_mode": program.settlement_mode,
        "settlement_paused": program.settlement_paused,
    }


def purchase_json(purchase: Purchase) -> dict:
    return {
        "id": purchase.id,
        "merchant_id": purchase.organization_id,
        "program_id": purchase.loyalty_program_id,
        "unit_id": purchase.location_id,
        "customer_id": purchase.customer_id,
        "external_reference": purchase.external_reference,
        "gross_amount": money(purchase.gross_amount_cents),
        "token_discount_amount": money(purchase.token_discount_cents),
        "ineligible_amount": money(purchase.ineligible_amount_cents),
        "cash_amount": money(purchase.cash_amount_cents),
        "eligible_cashback_amount": money(purchase.eligible_cashback_cents),
        "currency": purchase.currency,
        "status": purchase.status,
        "purchased_at": purchase.purchased_at,
    }


def cashback_json(cashback: CashbackTransaction) -> dict:
    return {
        "id": cashback.id,
        "purchase_id": cashback.purchase_id,
        "merchant_id": cashback.organization_id,
        "program_id": cashback.loyalty_program_id,
        "cashback_rate_bps": cashback.cashback_rate_bps,
        "eligible_amount": money(cashback.eligible_amount_cents),
        "token_amount": cashback.token_amount,
        "status": cashback.status,
        "risk_level": cashback.risk_level,
        "blockchain_transaction_id": cashback.onchain_transaction_id,
        "created_at": cashback.created_at,
        "confirmed_at": cashback.confirmed_at,
    }


def redemption_json(redemption: TokenRedemption) -> dict:
    data = {
        "id": redemption.id,
        "merchant_id": redemption.organization_id,
        "program_id": redemption.loyalty_program_id,
        "requested_token_amount": redemption.requested_token_amount,
        "approved_token_amount": redemption.approved_token_amount,
        "benefit_amount": money(redemption.benefit_amount_cents),
        "purchase_amount": money(redemption.purchase_amount_cents),
        "remaining_cash_amount": money(redemption.purchase_amount_cents - redemption.benefit_amount_cents),
        "status": redemption.status,
        "expires_at": redemption.expires_at,
        "blockchain_transaction_id": redemption.onchain_transaction_id,
    }
    if redemption.status in {"reserved", "pending_blockchain"}:
        data["qr_payload"] = TransactionService.redemption_qr_payload(redemption)
    return data


@router.post("/auth/register", status_code=201)
def register(payload: AuthStart, db: Session = Depends(get_db)) -> dict:
    return start_auth(payload, db)


@router.post("/auth/login")
def login(payload: AuthStart, db: Session = Depends(get_db)) -> dict:
    return start_auth(payload, db)


@router.post("/auth/verify")
def verify(payload: AuthVerify, db: Session = Depends(get_db)) -> dict:
    challenge = db.scalar(select(AuthChallenge).where(AuthChallenge.id == payload.challenge_id).with_for_update())
    now = datetime.now(timezone.utc)
    if challenge is None or challenge.used_at is not None or aware(challenge.expires_at) <= now:
        fail(401, "AUTH_CODE_EXPIRED", "Código inválido ou expirado.")
    if challenge.code_hash != code_digest(payload.code):
        fail(401, "AUTH_CODE_INVALID", "Código inválido ou expirado.")
    challenge.used_at = now
    tokens = issue_session(db, challenge.customer_id, payload.device_id)
    db.commit()
    return tokens


@router.post("/auth/refresh")
def refresh(payload: RefreshRequest, db: Session = Depends(get_db)) -> dict:
    tokens = rotate_session(db, payload.refresh_token, payload.device_id)
    db.commit()
    return tokens


@router.post("/auth/logout", status_code=204)
def logout(payload: RefreshRequest, db: Session = Depends(get_db)) -> None:
    revoke_session(db, payload.refresh_token)
    db.commit()


@router.get("/me")
def me(customer: Customer = Depends(bearer_customer)) -> dict:
    return customer_json(customer)


@router.get("/me/balances")
def balances(customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(
        select(WalletBalance, LoyaltyProgram, Organization)
        .join(LoyaltyProgram, WalletBalance.loyalty_program_id == LoyaltyProgram.id)
        .join(Organization, LoyaltyProgram.organization_id == Organization.id)
        .where(WalletBalance.customer_id == customer.id)
    ).all()
    result = []
    ledger = LedgerService(db)
    for _, program, merchant in rows:
        available = ledger.user_balance(program, customer.id)
        reserved = ledger.user_balance(program, customer.id, "user_pending")
        result.append(
            {
                "merchant_id": merchant.id,
                "merchant_name": merchant.name,
                "program_id": program.id,
                "token_symbol": program.token_symbol,
                "available_balance": available,
                "reserved_balance": reserved,
                "total_balance": available + reserved,
                "token_value": money(available * 100 // program.tokens_per_real),
                "status": "active",
            }
        )
    return result


@router.get("/me/transactions")
def transactions(customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> list[dict]:
    entries = db.scalars(
        select(PointsLedger).where(PointsLedger.customer_id == customer.id).order_by(PointsLedger.created_at.desc())
    ).all()
    return [
        {
            "id": entry.id,
            "program_id": entry.loyalty_program_id,
            "type": entry.transaction_type or entry.event_type,
            "direction": entry.direction or ("credit" if entry.event_type == "earn" else "debit"),
            "token_amount": entry.points_amount,
            "status": entry.status,
            "reference_type": entry.reference_type,
            "reference_id": entry.reference_id,
            "balance_after": entry.balance_after,
            "created_at": entry.created_at,
        }
        for entry in entries
    ]


@router.get("/me/programs")
def programs(customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> list[dict]:
    return [
        {
            "program_id": item["program_id"],
            "merchant_id": item["merchant_id"],
            "merchant_name": item["merchant_name"],
            "balance": item["available_balance"],
        }
        for item in balances(customer, db)
    ]


@router.get("/me/notifications")
def notifications(customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> list[dict]:
    items = db.scalars(
        select(Notification).where(Notification.customer_id == customer.id).order_by(Notification.created_at.desc()).limit(100)
    ).all()
    return [
        {
            "id": item.id,
            "event_type": item.event_type,
            "title": item.title,
            "body": item.body,
            "status": item.status,
            "read_at": item.read_at,
            "created_at": item.created_at,
        }
        for item in items
    ]


@router.get("/me/export")
def export_account(customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> dict:
    balance_rows = balances(customer, db)
    entries = db.scalars(select(PointsLedger).where(PointsLedger.customer_id == customer.id)).all()
    notices = db.scalars(select(Notification).where(Notification.customer_id == customer.id)).all()
    return {
        "exported_at": datetime.now(timezone.utc),
        "account": customer_json(customer),
        "balances": [
            {
                "program_id": row["program_id"],
                "available_balance": row["available_balance"],
                "reserved_balance": row["reserved_balance"],
            }
            for row in balance_rows
        ],
        "transactions": [
            {
                "id": entry.id,
                "type": entry.transaction_type or entry.event_type,
                "amount": entry.points_amount,
                "status": entry.status,
                "created_at": entry.created_at,
            }
            for entry in entries
        ],
        "notifications": [
            {"id": item.id, "event_type": item.event_type, "title": item.title, "created_at": item.created_at}
            for item in notices
        ],
    }


@router.delete("/me", status_code=204)
def delete_account(customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> None:
    if db.scalar(select(TokenRedemption).where(TokenRedemption.customer_id == customer.id, TokenRedemption.status.in_(["reserved", "pending_blockchain"]))):
        fail(409, "ACCOUNT_HAS_PENDING_OPERATIONS", "Conclua ou cancele os resgates pendentes antes de excluir a conta.")
    original_email = customer.email
    customer.status = "deleted"
    customer.name = "Conta excluída"
    customer.email = f"deleted+{customer.id}@ito.invalid"
    customer.phone = None
    now = datetime.now(timezone.utc)
    for session in db.scalars(select(AuthSession).where(AuthSession.customer_id == customer.id, AuthSession.revoked_at.is_(None))).all():
        session.revoked_at = now
    TransactionService(db).audit(
        action="customer.deleted",
        entity_type="customer",
        entity_id=customer.id,
        actor_type="customer",
        actor_id=customer.id,
        before={"email": original_email, "status": "active"},
        after={"status": "deleted"},
    )
    db.commit()


@router.post("/me/notifications/{notification_id}/read")
def read_notification(
    notification_id: str,
    customer: Customer = Depends(bearer_customer),
    db: Session = Depends(get_db),
) -> dict:
    item = db.get(Notification, notification_id)
    if item is None or item.customer_id != customer.id:
        fail(404, "NOTIFICATION_NOT_FOUND", "Notificação não encontrada.")
    item.read_at = item.read_at or datetime.now(timezone.utc)
    db.commit()
    return {"id": item.id, "read_at": item.read_at}


@router.post("/merchants", status_code=201)
@router.post("/companies", status_code=201)
def create_merchant(
    payload: MerchantCreate,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    if db.scalar(select(Organization).where(Organization.slug == payload.slug)):
        fail(409, "MERCHANT_ALREADY_EXISTS", "Slug já utilizado.")
    document_hash = hmac.new(
        get_settings().auth_secret.encode(),
        "".join(c for c in payload.document_number if c.isdigit()).encode(),
        hashlib.sha256,
    ).hexdigest()
    if db.scalar(select(Organization).where(Organization.document_hash == document_hash)):
        fail(409, "MERCHANT_ALREADY_EXISTS", "Documento já cadastrado.")
    user = db.scalar(select(User).where(User.email == actor_email))
    if user is None:
        user = User(email=actor_email, name=payload.trade_name, role="owner")
        db.add(user)
        db.flush()
    merchant = Organization(
        name=payload.trade_name,
        slug=payload.slug,
        document_number=None,
        document_hash=document_hash,
        description=payload.legal_name,
        owner_user_id=user.id,
        status="pending",
        timezone=payload.timezone,
    )
    db.add(merchant)
    db.flush()
    db.add(OrganizationMember(organization_id=merchant.id, user_id=user.id, role="OWNER"))
    TransactionService(db).audit(
        action="merchant.created",
        entity_type="merchant",
        entity_id=merchant.id,
        actor_type="merchant_user",
        actor_id=user.id,
        after={"status": merchant.status},
    )
    db.commit()
    return merchant_json(merchant)


@router.post("/admin/merchants/{merchant_id}/approve")
def approve_merchant(
    merchant_id: str,
    x_admin_key: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    if x_admin_key != get_settings().admin_api_key:
        fail(403, "ADMIN_FORBIDDEN", "Credencial administrativa inválida.")
    merchant = db.get(Organization, merchant_id)
    if merchant is None:
        fail(404, "MERCHANT_NOT_FOUND", "Estabelecimento não encontrado.")
    merchant.status = "approved"
    TransactionService(db).audit(
        action="merchant.approved",
        entity_type="merchant",
        entity_id=merchant.id,
        actor_type="admin",
        actor_id=None,
        after={"status": merchant.status},
    )
    db.commit()
    return merchant_json(merchant)


@router.get("/merchants")
def list_merchants(db: Session = Depends(get_db)) -> list[dict]:
    return [merchant_json(item) for item in db.scalars(select(Organization).where(Organization.status == "approved")).all()]


@router.get("/merchants/{merchant_id}")
def get_merchant(merchant_id: str, db: Session = Depends(get_db)) -> dict:
    merchant = db.get(Organization, merchant_id)
    if merchant is None or merchant.status != "approved":
        fail(404, "MERCHANT_NOT_FOUND", "Estabelecimento não encontrado.")
    return merchant_json(merchant)


@router.get("/merchants/{merchant_id}/program")
def get_merchant_program(merchant_id: str, db: Session = Depends(get_db)) -> dict:
    return program_json(TransactionService(db).active_program(merchant_id))


@router.post("/merchant/units", status_code=201)
def create_unit(payload: UnitCreate, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, payload.merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER"})
    unit = OrganizationLocation(
        organization_id=payload.merchant_id,
        name=payload.name,
        address=payload.address,
        city=payload.city,
        neighborhood=payload.neighborhood,
        latitude=payload.latitude,
        longitude=payload.longitude,
    )
    db.add(unit)
    db.commit()
    return {"id": unit.id, "merchant_id": unit.organization_id, "name": unit.name, "address": unit.address, "status": "active"}


@router.get("/merchant/units")
def list_units(merchant_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> list[dict]:
    actor_user(db, merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER"})
    return [
        {"id": unit.id, "merchant_id": unit.organization_id, "name": unit.name, "address": unit.address, "status": "active" if unit.active else "inactive"}
        for unit in db.scalars(select(OrganizationLocation).where(OrganizationLocation.organization_id == merchant_id)).all()
    ]


@router.post("/merchant/program", status_code=201)
def create_program(payload: ProgramCreate, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, payload.merchant_id, actor_email, {"OWNER", "ADMIN"})
    merchant = db.get(Organization, payload.merchant_id)
    if merchant is None or merchant.status != "approved":
        fail(409, "MERCHANT_INACTIVE", "O estabelecimento ainda não foi aprovado.")
    if db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.organization_id == payload.merchant_id)):
        fail(409, "PROGRAM_ALREADY_EXISTS", "O estabelecimento já possui um Brand Token.")
    program = LoyaltyProgram(
        organization_id=payload.merchant_id,
        name=payload.name,
        points_name=payload.name,
        token_symbol=payload.token_symbol,
        cashback_rate_bps=payload.cashback_rate_bps,
        tokens_per_real=payload.tokens_per_real,
        max_redemption_bps=payload.max_redemption_bps,
        minimum_purchase_cents=to_cents(payload.minimum_purchase_amount),
        status="draft",
    )
    db.add(program)
    db.commit()
    return program_json(program)


@router.patch("/merchant/program")
def update_program(payload: ProgramUpdate, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, payload.merchant_id, actor_email, {"OWNER", "ADMIN"})
    program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.organization_id == payload.merchant_id))
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    if payload.name is not None:
        program.name = payload.name
        program.points_name = payload.name
    for field in ("cashback_rate_bps", "tokens_per_real", "max_redemption_bps"):
        value = getattr(payload, field)
        if value is not None:
            setattr(program, field, value)
    if payload.minimum_purchase_amount is not None:
        program.minimum_purchase_cents = to_cents(payload.minimum_purchase_amount)
    db.commit()
    return program_json(program)


@router.post("/merchant/program/activate")
def activate_program(merchant_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, merchant_id, actor_email, {"OWNER", "ADMIN"})
    merchant = db.get(Organization, merchant_id)
    program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.organization_id == merchant_id))
    if merchant is None or merchant.status != "approved":
        fail(409, "MERCHANT_INACTIVE", "O estabelecimento ainda não foi aprovado.")
    if program is None:
        fail(404, "PROGRAM_NOT_FOUND", "Programa não encontrado.")
    if program.status == "active":
        return program_json(program)
    if not db.scalar(select(OutboxEvent).where(OutboxEvent.event_type == "program.activate", OutboxEvent.aggregate_id == program.id)):
        db.add(OutboxEvent(event_type="program.activate", aggregate_type="program", aggregate_id=program.id, payload="{}"))
    program.status = "pending_blockchain"
    db.commit()
    return program_json(program)


@router.post("/merchant/purchases", status_code=201)
def create_purchase(payload: PurchaseCreate, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, payload.merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "CASHIER"})
    purchase = TransactionService(db).create_purchase(
        organization_id=payload.merchant_id,
        loyalty_program_id=payload.program_id,
        location_id=payload.unit_id,
        external_reference=payload.external_reference,
        gross_amount_cents=to_cents(payload.gross_amount),
        token_discount_cents=to_cents(payload.token_discount_amount),
        ineligible_amount_cents=to_cents(payload.ineligible_amount),
        purchased_at=payload.purchased_at,
    )
    db.commit()
    return purchase_json(purchase)


@router.post("/merchant/purchases/{purchase_id}/qr", status_code=201)
def create_purchase_qr(
    purchase_id: str,
    payload: PurchaseQRCreate,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        fail(404, "PURCHASE_NOT_FOUND", "Compra não encontrada.")
    actor_user(db, purchase.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "CASHIER"})
    qr, qr_payload = TransactionService(db).create_purchase_qr(purchase, payload.expires_in_seconds)
    db.commit()
    return {"id": qr.id, "purchase_id": purchase.id, "qr_payload": qr_payload, "expires_at": qr.expires_at, "status": qr.status}


@router.post("/qr/scan")
def scan_qr(
    payload: ScanRequest,
    request: Request,
    customer: Customer = Depends(bearer_customer),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe o header Idempotency-Key.")
    cashback = TransactionService(db).scan_purchase_qr(
        qr_payload=payload.qr_payload,
        customer=customer,
        idempotency_key=idempotency_key,
        device_id=payload.device_id,
        ip_address=request.headers.get("x-forwarded-for") or (request.client.host if request.client else None),
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    return {"scan_id": cashback.id, **cashback_json(cashback)}


@router.get("/scans/{scan_id}/status")
def scan_status(scan_id: str, customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> dict:
    cashback = db.get(CashbackTransaction, scan_id)
    if cashback is None or cashback.customer_id != customer.id:
        fail(404, "CASHBACK_NOT_FOUND", "Cashback não encontrado.")
    return cashback_json(cashback)


@router.get("/cashback/{cashback_id}")
@router.get("/cashback/{cashback_id}/status")
def get_cashback(cashback_id: str, customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> dict:
    cashback = db.get(CashbackTransaction, cashback_id)
    if cashback is None or cashback.customer_id != customer.id:
        fail(404, "CASHBACK_NOT_FOUND", "Cashback não encontrado.")
    return cashback_json(cashback)


@router.post("/redemptions/quote")
def quote_redemption(
    payload: RedemptionQuoteRequest,
    customer: Customer = Depends(bearer_customer),
    db: Session = Depends(get_db),
) -> dict:
    quote = TransactionService(db).redemption_quote(
        customer=customer,
        organization_id=payload.merchant_id,
        purchase_amount_cents=to_cents(payload.purchase_amount),
        requested_tokens=payload.requested_token_amount,
    )
    benefit_amount_cents = quote.pop("benefit_amount_cents")
    remaining_cash_amount_cents = quote.pop("remaining_cash_amount_cents")
    return {
        **quote,
        "benefit_amount": money(benefit_amount_cents),
        "remaining_cash_amount": money(remaining_cash_amount_cents),
    }


@router.post("/redemptions", status_code=201)
def create_redemption(
    payload: RedemptionCreate,
    customer: Customer = Depends(bearer_customer),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> dict:
    if not idempotency_key:
        fail(422, "IDEMPOTENCY_KEY_REQUIRED", "Informe o header Idempotency-Key.")
    redemption = TransactionService(db).create_redemption(
        customer=customer,
        organization_id=payload.merchant_id,
        purchase_amount_cents=to_cents(payload.purchase_amount),
        requested_tokens=payload.requested_token_amount,
        idempotency_key=idempotency_key,
    )
    db.commit()
    return redemption_json(redemption)


@router.post("/redemptions/{redemption_id}/confirm")
def confirm_redemption(
    redemption_id: str,
    payload: RedemptionConfirmRequest,
    actor_email: str = Depends(merchant_identity_email),
    db: Session = Depends(get_db),
) -> dict:
    redemption = db.get(TokenRedemption, redemption_id)
    if redemption is None:
        fail(404, "REDEMPTION_NOT_FOUND", "Resgate não encontrado.")
    actor_user(db, redemption.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "CASHIER"})
    service = TransactionService(db)
    service.verify_redemption_qr(redemption, payload.qr_payload)
    service.confirm_redemption(redemption)
    db.commit()
    return redemption_json(redemption)


@router.post("/redemptions/{redemption_id}/cancel")
def cancel_redemption(redemption_id: str, customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> dict:
    redemption = db.get(TokenRedemption, redemption_id)
    if redemption is None or redemption.customer_id != customer.id:
        fail(404, "REDEMPTION_NOT_FOUND", "Resgate não encontrado.")
    TransactionService(db).cancel_redemption(redemption)
    db.commit()
    return redemption_json(redemption)


@router.get("/redemptions/{redemption_id}")
def get_redemption(redemption_id: str, customer: Customer = Depends(bearer_customer), db: Session = Depends(get_db)) -> dict:
    redemption = db.get(TokenRedemption, redemption_id)
    if redemption is None or redemption.customer_id != customer.id:
        fail(404, "REDEMPTION_NOT_FOUND", "Resgate não encontrado.")
    return redemption_json(redemption)


@router.post("/merchant/purchases/{purchase_id}/reverse")
def reverse_purchase(purchase_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    purchase = db.get(Purchase, purchase_id)
    if purchase is None:
        fail(404, "PURCHASE_NOT_FOUND", "Compra não encontrada.")
    actor_user(db, purchase.organization_id, actor_email, {"OWNER", "ADMIN", "MANAGER"})
    TransactionService(db).reverse_purchase(purchase)
    db.commit()
    return purchase_json(purchase)


@router.get("/merchant/dashboard")
def merchant_dashboard(merchant_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "ANALYST"})
    purchases = int(db.scalar(select(func.count(Purchase.id)).where(Purchase.organization_id == merchant_id)) or 0)
    cashback = int(
        db.scalar(
            select(func.coalesce(func.sum(CashbackTransaction.token_amount), 0)).where(
                CashbackTransaction.organization_id == merchant_id,
                CashbackTransaction.status == "confirmed",
            )
        )
        or 0
    )
    redemptions = int(
        db.scalar(
            select(func.coalesce(func.sum(TokenRedemption.approved_token_amount), 0)).where(
                TokenRedemption.organization_id == merchant_id,
                TokenRedemption.status == "confirmed",
            )
        )
        or 0
    )
    customers = int(
        db.scalar(
            select(func.count(func.distinct(CashbackTransaction.customer_id))).where(CashbackTransaction.organization_id == merchant_id)
        )
        or 0
    )
    return {"purchases": purchases, "customers": customers, "tokens_issued": cashback, "tokens_redeemed": redemptions}


@router.get("/merchant/transactions")
def merchant_transactions(merchant_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> list[dict]:
    actor_user(db, merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "ANALYST"})
    return [cashback_json(item) for item in db.scalars(select(CashbackTransaction).where(CashbackTransaction.organization_id == merchant_id)).all()]


@router.get("/merchant/customers")
def merchant_customers(merchant_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> list[dict]:
    actor_user(db, merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "ANALYST"})
    rows = db.execute(
        select(Customer).join(CashbackTransaction, CashbackTransaction.customer_id == Customer.id).where(
            CashbackTransaction.organization_id == merchant_id
        ).distinct()
    ).scalars().all()
    return [customer_json(customer) for customer in rows]


@router.get("/merchant/economy")
def merchant_economy(merchant_id: str, actor_email: str = Depends(merchant_identity_email), db: Session = Depends(get_db)) -> dict:
    actor_user(db, merchant_id, actor_email, {"OWNER", "ADMIN", "MANAGER", "ANALYST"})
    program = TransactionService(db).active_program(merchant_id)
    issued = int(
        db.scalar(
            select(func.coalesce(func.sum(CashbackTransaction.token_amount), 0)).where(
                CashbackTransaction.organization_id == merchant_id,
                CashbackTransaction.status == "confirmed",
            )
        )
        or 0
    )
    redeemed = int(
        db.scalar(
            select(func.coalesce(func.sum(TokenRedemption.approved_token_amount), 0)).where(
                TokenRedemption.organization_id == merchant_id,
                TokenRedemption.status == "confirmed",
            )
        )
        or 0
    )
    return {
        "tokens_issued": issued,
        "tokens_redeemed": redeemed,
        "outstanding_tokens": max(issued - redeemed, 0),
        "outstanding_value": money(max(issued - redeemed, 0) * 100 // program.tokens_per_real),
    }


@router.get("/admin/audit-logs")
def audit_logs(x_admin_key: str | None = Header(default=None), db: Session = Depends(get_db)) -> list[dict]:
    if x_admin_key != get_settings().admin_api_key:
        fail(403, "ADMIN_FORBIDDEN", "Credencial administrativa inválida.")
    logs = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(200)).all()
    return [
        {
            "id": log.id,
            "actor_type": log.actor_type,
            "actor_id": log.actor_id,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            "created_at": log.created_at,
        }
        for log in logs
    ]


@router.get("/admin/metrics")
def admin_metrics(x_admin_key: str | None = Header(default=None), db: Session = Depends(get_db)) -> dict:
    if x_admin_key != get_settings().admin_api_key:
        fail(403, "ADMIN_FORBIDDEN", "Credencial administrativa inválida.")
    return {
        "cashback": dict(db.execute(select(CashbackTransaction.status, func.count()).group_by(CashbackTransaction.status)).all()),
        "redemptions": dict(db.execute(select(TokenRedemption.status, func.count()).group_by(TokenRedemption.status)).all()),
        "purchase_qr": dict(db.execute(select(PurchaseQRCode.status, func.count()).group_by(PurchaseQRCode.status)).all()),
        "outbox": dict(db.execute(select(OutboxEvent.status, func.count()).group_by(OutboxEvent.status)).all()),
        "solana_intents": dict(
            db.execute(select(SolanaTransactionIntent.status, func.count()).group_by(SolanaTransactionIntent.status)).all()
        ),
        "solana_fee_lamports_total": int(
            db.scalar(select(func.coalesce(func.sum(SolanaTransactionIntent.fee_lamports), 0))) or 0
        ),
        "settlements": dict(
            db.execute(select(SettlementBatch.status, func.count()).group_by(SettlementBatch.status)).all()
        ),
        "reconciliations": dict(
            db.execute(select(ReconciliationRun.status, func.count()).group_by(ReconciliationRun.status)).all()
        ),
        "recovery_cases": dict(
            db.execute(select(RecoveryCase.status, func.count()).group_by(RecoveryCase.status)).all()
        ),
    }
