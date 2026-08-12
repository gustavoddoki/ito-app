from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.core.config import get_settings
from app.models import (
    Campaign,
    CampaignTemplate,
    Customer,
    CustomerWallet,
    FiscalClaim,
    FiscalValidationAttempt,
    LoyaltyProgram,
    OnchainTransaction,
    Organization,
    OrganizationFiscalIdentity,
    OrganizationLocation,
    OrganizationMember,
    OrganizationWallet,
    OutboxEvent,
    PartnerCampaign,
    PointsLedger,
    QRCode,
    Redemption,
    Reward,
    RewardRule,
    User,
    WalletBalance,
    WebhookEvent,
)
from app.services.blockchain import BlockchainService
from app.services.campaigns import CampaignService
from app.services.discovery import DiscoveryService
from app.services.helius import HeliusDataError, HeliusDataService
from app.services.fiscal import FiscalClaimError, FiscalClaimService, FiscalPayloadCipher, FiscalQRParser, default_adapter_for
from app.services.loyalty import LoyaltyService
from app.services.organization_wallet import OrganizationWalletService
from app.services.redemption import RedemptionService
from app.services.wallet import WalletService
from app.services.webhooks import WebhookService

router = APIRouter()


class LoginRequest(BaseModel):
    email: str | None = None
    phone: str | None = None
    name: str | None = None
    cpf: str | None = None


class OrganizationCreate(BaseModel):
    name: str
    slug: str
    category: str | None = None
    description: str | None = None
    primary_color: str | None = None
    owner_email: str | None = None
    owner_name: str | None = None


class LocationCreate(BaseModel):
    name: str
    address: str | None = None
    city: str | None = None
    neighborhood: str | None = None
    actor_email: str | None = None


class ProgramCreate(BaseModel):
    name: str
    points_name: str = "pontos"
    token_symbol: str = Field(min_length=2, max_length=16)
    points_expire_days: int | None = None
    actor_email: str | None = None


class RewardCreate(BaseModel):
    title: str
    description: str | None = None
    points_cost: int
    stock_quantity: int | None = None
    actor_email: str | None = None


class RewardRuleCreate(BaseModel):
    name: str
    rule_type: str = "manual_grant"
    points_amount: int = 10
    spend_amount: int | None = None
    min_spend_amount_cents: int | None = None
    max_points_per_invoice: int | None = None
    submission_window_days: int = Field(default=7, ge=1, le=90)
    requires_cpf: bool = False
    active: bool = True
    actor_email: str | None = None


class CampaignCreate(BaseModel):
    template_key: str
    name: str | None = None
    actor_email: str | None = None


class PartnerCampaignCreate(BaseModel):
    partner_organization_id: str
    campaign_id: str
    title: str
    description: str | None = None
    status: str = "active"
    actor_email: str | None = None


class QRCreate(BaseModel):
    points_amount: int = 10
    location_id: str | None = None
    max_uses: int = 1
    expires_in_minutes: int = 15
    actor_email: str | None = None


class QRRedeemCreate(BaseModel):
    reward_id: str
    location_id: str | None = None
    max_uses: int = 1
    expires_in_minutes: int = 15
    actor_email: str | None = None


class QRScanRequest(BaseModel):
    nonce: str | None = None
    invoice_qr_payload: str | None = None
    email: str | None = None
    phone: str | None = None
    name: str | None = None
    device_id: str | None = None
    idempotency_key: str | None = None


class FiscalClaimScanRequest(BaseModel):
    qr_payload: str = Field(min_length=1, max_length=4096)
    email: str | None = None
    phone: str | None = None
    name: str | None = None
    cpf: str | None = None
    device_id: str | None = Field(default=None, max_length=160)


class FiscalIdentityCreate(BaseModel):
    loyalty_program_id: str
    cnpj: str
    legal_name: str
    uf: str = Field(min_length=2, max_length=2)
    active: bool = True
    actor_email: str | None = None


class FiscalIdentityUpdate(BaseModel):
    legal_name: str | None = None
    active: bool | None = None
    actor_email: str | None = None


class FiscalAdminDecision(BaseModel):
    decision: str
    reason: str = Field(min_length=3, max_length=500)
    total_amount_cents: int | None = Field(default=None, ge=0)
    points_amount: int | None = Field(default=None, ge=1)


class RedeemRequest(BaseModel):
    email: str | None = None
    phone: str | None = None
    name: str | None = None
    idempotency_key: str | None = None


class FulfillRedemptionRequest(BaseModel):
    status: str = "fulfilled"


def serialize_model(model) -> dict:
    data = {}
    for column in model.__table__.columns:
        value = getattr(model, column.name)
        data[column.name] = value
    return data


def customer_from_query(db: Session, email: str | None, phone: str | None) -> Customer:
    return WalletService(db).get_or_create_customer(email=email, phone=phone)


def update_customer_cpf(customer: Customer, cpf: str | None) -> None:
    if not cpf:
        return
    digits = "".join(character for character in cpf if character.isdigit())
    if len(digits) != 11:
        raise HTTPException(status_code=422, detail="CPF deve conter 11 digitos.")
    customer.cpf_hash = FiscalPayloadCipher().hash_personal_id(digits)
    customer.cpf_last4 = digits[-4:]


def source_ip_from(request: Request) -> str | None:
    return request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else None)


def fiscal_error(exc: FiscalClaimError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": str(exc)})


def duplicate_fiscal_claim_response(db: Session, *, qr_payload: str, customer: Customer) -> dict:
    parsed = FiscalQRParser.parse(qr_payload)
    existing = db.scalar(select(FiscalClaim).where(FiscalClaim.access_key == parsed.access_key))
    if existing is None:
        raise FiscalClaimError("Conflito ao registrar a nota; tente novamente.", code="claim_conflict", status_code=409)
    if existing.customer_id != customer.id:
        raise FiscalClaimError("Esta nota ja foi enviada por outra conta.", code="already_claimed", status_code=409)
    return FiscalClaimService.public_claim(existing, idempotent=True)


def get_or_create_user(db: Session, *, email: str, name: str | None = None, role: str = "owner") -> User:
    user = db.scalar(select(User).where(User.email == email))
    if user:
        if name and not user.name:
            user.name = name
        return user
    user = User(email=email, name=name, role=role)
    db.add(user)
    db.flush()
    return user


def ensure_organization_member(db: Session, *, organization_id: str, user_id: str, role: str = "owner") -> OrganizationMember:
    membership = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user_id,
        )
    )
    if membership:
        return membership
    membership = OrganizationMember(organization_id=organization_id, user_id=user_id, role=role)
    db.add(membership)
    db.flush()
    return membership


def require_org_access(db: Session, *, organization_id: str, actor_email: str | None) -> None:
    if not actor_email:
        return
    user = db.scalar(select(User).where(User.email == actor_email))
    if user is None:
        raise HTTPException(status_code=403, detail="Usuário não pertence à organização.")
    membership = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(status_code=403, detail="Usuário não pertence à organização.")


def require_program_access(db: Session, *, program_id: str, actor_email: str | None) -> LoyaltyProgram:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")
    require_org_access(db, organization_id=program.organization_id, actor_email=actor_email)
    return program


def parse_invoice_qr_payload(payload: str | None) -> tuple[str | None, str | None]:
    if not payload:
        return None, None
    raw = payload.strip()
    parsed = urlparse(raw)
    query = parse_qs(parsed.query)

    nonce = None
    for key in ("nonce", "benefit_nonce", "loyalty_nonce", "qr", "code"):
        if query.get(key):
            nonce = query[key][0]
            break
    if nonce is None and not parsed.scheme:
        nonce = raw

    fiscal_key = None
    for key in ("chNFe", "chave", "access_key", "invoice_key"):
        if query.get(key):
            fiscal_key = query[key][0]
            break
    if fiscal_key is None and query.get("p"):
        fiscal_key = query["p"][0].split("|")[0]

    return nonce, fiscal_key


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "product": "universal-benefits-wallet"}


@router.post("/auth/login")
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    wallet_service = WalletService(db)
    customer = wallet_service.get_or_create_customer(email=payload.email, phone=payload.phone, name=payload.name)
    update_customer_cpf(customer, payload.cpf)
    db.commit()
    return {"customer": serialize_model(customer), "wallet": serialize_model(wallet_service.get_or_create_wallet(customer))}


@router.post("/business/auth/login")
def business_login(payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    if not payload.email:
        raise HTTPException(status_code=422, detail="E-mail é obrigatório para acesso B2B.")
    user = get_or_create_user(db, email=payload.email, name=payload.name, role="owner")
    memberships = db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == user.id)).all()
    db.commit()
    return {"user": serialize_model(user), "memberships": [serialize_model(membership) for membership in memberships]}


@router.get("/business/me")
def business_me(email: str, db: Session = Depends(get_db)) -> dict:
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise HTTPException(status_code=404, detail="Usuário não encontrado.")
    memberships = db.scalars(select(OrganizationMember).where(OrganizationMember.user_id == user.id)).all()
    organization_ids = [membership.organization_id for membership in memberships]
    organizations = db.scalars(select(Organization).where(Organization.id.in_(organization_ids))).all() if organization_ids else []
    return {
        "user": serialize_model(user),
        "memberships": [serialize_model(membership) for membership in memberships],
        "organizations": [serialize_model(org) for org in organizations],
    }


@router.post("/organizations")
def create_organization(payload: OrganizationCreate, db: Session = Depends(get_db)) -> dict:
    existing = db.scalar(select(Organization).where(Organization.slug == payload.slug))
    if existing:
        raise HTTPException(status_code=409, detail="Slug já cadastrado.")
    owner = get_or_create_user(db, email=payload.owner_email, name=payload.owner_name or payload.owner_email, role="owner") if payload.owner_email else None
    org_data = payload.model_dump(exclude={"owner_email", "owner_name"})
    org = Organization(owner_user_id=owner.id if owner else None, **org_data)
    db.add(org)
    db.flush()
    if owner:
        ensure_organization_member(db, organization_id=org.id, user_id=owner.id, role="owner")
    OrganizationWalletService(db).get_or_create_wallet(org)
    db.commit()
    db.refresh(org)
    return serialize_model(org)


@router.get("/organizations")
def list_organizations(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(org) for org in db.scalars(select(Organization)).all()]


@router.get("/organizations/{organization_id}")
def get_organization(organization_id: str, db: Session = Depends(get_db)) -> dict:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organização não encontrada.")
    return serialize_model(org)


@router.post("/organizations/{organization_id}/locations")
def create_location(organization_id: str, payload: LocationCreate, db: Session = Depends(get_db)) -> dict:
    if db.get(Organization, organization_id) is None:
        raise HTTPException(status_code=404, detail="Organização não encontrada.")
    require_org_access(db, organization_id=organization_id, actor_email=payload.actor_email)
    location = OrganizationLocation(organization_id=organization_id, **payload.model_dump(exclude={"actor_email"}))
    db.add(location)
    db.commit()
    db.refresh(location)
    return serialize_model(location)


@router.get("/organizations/{organization_id}/locations")
def list_locations(organization_id: str, db: Session = Depends(get_db)) -> list[dict]:
    return [
        serialize_model(location)
        for location in db.scalars(select(OrganizationLocation).where(OrganizationLocation.organization_id == organization_id)).all()
    ]


@router.post("/organizations/{organization_id}/programs")
def create_program(organization_id: str, payload: ProgramCreate, db: Session = Depends(get_db)) -> dict:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organização não encontrada.")
    require_org_access(db, organization_id=organization_id, actor_email=payload.actor_email)
    OrganizationWalletService(db).get_or_create_wallet(org)
    program = LoyaltyProgram(
        organization_id=organization_id,
        status="pending_blockchain",
        **payload.model_dump(exclude={"actor_email"}),
    )
    db.add(program)
    db.flush()
    db.add(OutboxEvent(event_type="program.activate", aggregate_type="program", aggregate_id=program.id, payload="{}"))
    db.commit()
    db.refresh(program)
    return serialize_model(program)


@router.get("/organizations/{organization_id}/programs")
def list_programs(organization_id: str, db: Session = Depends(get_db)) -> list[dict]:
    return [
        serialize_model(program)
        for program in db.scalars(select(LoyaltyProgram).where(LoyaltyProgram.organization_id == organization_id)).all()
    ]


@router.get("/programs/{program_id}")
def get_program(program_id: str, db: Session = Depends(get_db)) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")
    return serialize_model(program)


@router.post("/programs/{program_id}/rules")
def create_reward_rule(program_id: str, payload: RewardRuleCreate, db: Session = Depends(get_db)) -> dict:
    require_program_access(db, program_id=program_id, actor_email=payload.actor_email)
    rule = RewardRule(loyalty_program_id=program_id, **payload.model_dump(exclude={"actor_email"}))
    db.add(rule)
    db.commit()
    db.refresh(rule)
    return serialize_model(rule)


@router.get("/programs/{program_id}/rules")
def list_reward_rules(program_id: str, db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(rule) for rule in db.scalars(select(RewardRule).where(RewardRule.loyalty_program_id == program_id)).all()]


@router.post("/organizations/{organization_id}/fiscal-identities")
def create_fiscal_identity(organization_id: str, payload: FiscalIdentityCreate, db: Session = Depends(get_db)) -> dict:
    require_org_access(db, organization_id=organization_id, actor_email=payload.actor_email)
    program = db.get(LoyaltyProgram, payload.loyalty_program_id)
    if program is None or program.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Programa nao pertence a organizacao.")
    cnpj = "".join(character for character in payload.cnpj if character.isdigit())
    if len(cnpj) != 14:
        raise HTTPException(status_code=422, detail="CNPJ deve conter 14 digitos.")
    if db.scalar(select(OrganizationFiscalIdentity).where(OrganizationFiscalIdentity.cnpj == cnpj)):
        raise HTTPException(status_code=409, detail="CNPJ ja cadastrado na plataforma.")
    identity = OrganizationFiscalIdentity(
        organization_id=organization_id,
        loyalty_program_id=program.id,
        cnpj=cnpj,
        legal_name=payload.legal_name,
        uf=payload.uf.upper(),
        active=payload.active,
    )
    db.add(identity)
    db.commit()
    db.refresh(identity)
    return serialize_model(identity)


@router.get("/organizations/{organization_id}/fiscal-identities")
def list_fiscal_identities(organization_id: str, actor_email: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    require_org_access(db, organization_id=organization_id, actor_email=actor_email)
    identities = db.scalars(
        select(OrganizationFiscalIdentity).where(OrganizationFiscalIdentity.organization_id == organization_id)
    ).all()
    return [serialize_model(identity) for identity in identities]


@router.patch("/organizations/{organization_id}/fiscal-identities/{identity_id}")
def update_fiscal_identity(organization_id: str, identity_id: str, payload: FiscalIdentityUpdate, db: Session = Depends(get_db)) -> dict:
    require_org_access(db, organization_id=organization_id, actor_email=payload.actor_email)
    identity = db.get(OrganizationFiscalIdentity, identity_id)
    if identity is None or identity.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Identidade fiscal nao encontrada.")
    if payload.legal_name is not None:
        identity.legal_name = payload.legal_name
    if payload.active is not None:
        identity.active = payload.active
    db.commit()
    db.refresh(identity)
    return serialize_model(identity)


@router.post("/programs/{program_id}/rewards")
def create_reward(program_id: str, payload: RewardCreate, db: Session = Depends(get_db)) -> dict:
    require_program_access(db, program_id=program_id, actor_email=payload.actor_email)
    reward = Reward(loyalty_program_id=program_id, **payload.model_dump(exclude={"actor_email"}))
    db.add(reward)
    db.commit()
    db.refresh(reward)
    return serialize_model(reward)


@router.get("/programs/{program_id}/rewards")
def list_rewards(program_id: str, db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(reward) for reward in db.scalars(select(Reward).where(Reward.loyalty_program_id == program_id)).all()]


@router.get("/campaign-templates")
def campaign_templates(db: Session = Depends(get_db)) -> list[dict]:
    service = CampaignService(db)
    service.ensure_templates()
    db.commit()
    return [serialize_model(template) for template in db.scalars(select(CampaignTemplate).where(CampaignTemplate.active.is_(True))).all()]


@router.post("/programs/{program_id}/campaigns")
def create_campaign(program_id: str, payload: CampaignCreate, db: Session = Depends(get_db)) -> dict:
    require_program_access(db, program_id=program_id, actor_email=payload.actor_email)
    try:
        campaign = CampaignService(db).create_from_template(program_id=program_id, template_key=payload.template_key, name=payload.name)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    db.commit()
    db.refresh(campaign)
    return serialize_model(campaign)


@router.get("/programs/{program_id}/campaigns")
def list_campaigns(program_id: str, db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(campaign) for campaign in db.scalars(select(Campaign).where(Campaign.loyalty_program_id == program_id)).all()]


@router.post("/organizations/{organization_id}/partner-campaigns")
def create_partner_campaign(organization_id: str, payload: PartnerCampaignCreate, db: Session = Depends(get_db)) -> dict:
    require_org_access(db, organization_id=organization_id, actor_email=payload.actor_email)
    if db.get(Organization, payload.partner_organization_id) is None:
        raise HTTPException(status_code=404, detail="Organizacao parceira nao encontrada.")
    campaign = db.get(Campaign, payload.campaign_id)
    if campaign is None:
        raise HTTPException(status_code=404, detail="Campanha nao encontrada.")
    program = db.get(LoyaltyProgram, campaign.loyalty_program_id)
    if program is None or program.organization_id != organization_id:
        raise HTTPException(status_code=403, detail="Campanha nao pertence a organizacao principal.")
    if payload.status not in {"draft", "active", "paused"}:
        raise HTTPException(status_code=422, detail="Status deve ser draft, active ou paused.")

    partner_campaign = PartnerCampaign(
        primary_organization_id=organization_id,
        partner_organization_id=payload.partner_organization_id,
        campaign_id=campaign.id,
        title=payload.title,
        description=payload.description,
        status=payload.status,
    )
    db.add(partner_campaign)
    db.commit()
    db.refresh(partner_campaign)
    return serialize_model(partner_campaign)


@router.get("/organizations/{organization_id}/partner-campaigns")
def list_partner_campaigns(organization_id: str, db: Session = Depends(get_db)) -> list[dict]:
    return [
        serialize_model(campaign)
        for campaign in db.scalars(
            select(PartnerCampaign).where(
                (PartnerCampaign.primary_organization_id == organization_id)
                | (PartnerCampaign.partner_organization_id == organization_id)
            )
        ).all()
    ]


@router.post("/programs/{program_id}/qr/earn")
def create_earn_qr(program_id: str, payload: QRCreate, db: Session = Depends(get_db)) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")
    require_org_access(db, organization_id=program.organization_id, actor_email=payload.actor_email)
    qr = LoyaltyService(db).create_earn_qr(
        program=program,
        organization_id=program.organization_id,
        location_id=payload.location_id,
        points_amount=payload.points_amount,
        max_uses=payload.max_uses,
        expires_in_minutes=payload.expires_in_minutes,
    )
    db.commit()
    db.refresh(qr)
    return serialize_model(qr)


@router.post("/programs/{program_id}/qr/redeem")
def create_redeem_qr(program_id: str, payload: QRRedeemCreate, db: Session = Depends(get_db)) -> dict:
    program = require_program_access(db, program_id=program_id, actor_email=payload.actor_email)
    reward = db.get(Reward, payload.reward_id)
    if reward is None or reward.loyalty_program_id != program.id:
        raise HTTPException(status_code=404, detail="Recompensa nao encontrada para este programa.")
    qr = LoyaltyService(db).create_redeem_qr(
        program=program,
        reward=reward,
        location_id=payload.location_id,
        max_uses=payload.max_uses,
        expires_in_minutes=payload.expires_in_minutes,
    )
    db.commit()
    db.refresh(qr)
    return serialize_model(qr)


@router.post("/qr/scan")
def scan_qr(payload: QRScanRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    customer = WalletService(db).get_or_create_customer(email=payload.email, phone=payload.phone, name=payload.name)
    if payload.invoice_qr_payload:
        try:
            service = FiscalClaimService(db)
            claim, idempotent = service.submit(
                customer=customer,
                qr_payload=payload.invoice_qr_payload,
                source_ip=source_ip_from(request),
                device_fingerprint=payload.device_id,
            )
            if get_settings().fiscal_auto_process_scans and claim.status == "received":
                service.process(claim)
            db.commit()
            db.refresh(claim)
            return service.public_claim(claim, idempotent=idempotent)
        except FiscalClaimError as exc:
            db.rollback()
            raise fiscal_error(exc) from exc
        except IntegrityError as exc:
            db.rollback()
            try:
                return duplicate_fiscal_claim_response(db, qr_payload=payload.invoice_qr_payload, customer=customer)
            except FiscalClaimError as conflict:
                raise fiscal_error(conflict) from exc
    nonce = payload.nonce
    if not nonce:
        raise HTTPException(status_code=422, detail="Informe um QR valido.")
    result = LoyaltyService(db).scan_qr(
        nonce=nonce,
        customer=customer,
        idempotency_key=payload.idempotency_key,
        source_ip=source_ip_from(request),
        device_fingerprint=payload.device_id,
    )
    db.commit()
    return result


@router.post("/fiscal-claims/scan")
def scan_fiscal_claim(payload: FiscalClaimScanRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    customer = WalletService(db).get_or_create_customer(email=payload.email, phone=payload.phone, name=payload.name)
    update_customer_cpf(customer, payload.cpf)
    try:
        service = FiscalClaimService(db)
        claim, idempotent = service.submit(
            customer=customer,
            qr_payload=payload.qr_payload,
            source_ip=source_ip_from(request),
            device_fingerprint=payload.device_id,
        )
        if get_settings().fiscal_auto_process_scans and claim.status == "received":
            service.process(claim)
        db.commit()
        db.refresh(claim)
        return service.public_claim(claim, idempotent=idempotent)
    except FiscalClaimError as exc:
        db.rollback()
        raise fiscal_error(exc) from exc
    except IntegrityError as exc:
        db.rollback()
        try:
            return duplicate_fiscal_claim_response(db, qr_payload=payload.qr_payload, customer=customer)
        except FiscalClaimError as conflict:
            raise fiscal_error(conflict) from exc


@router.get("/fiscal-claims/{claim_id}")
def get_fiscal_claim(
    claim_id: str,
    email: str | None = None,
    phone: str | None = None,
    db: Session = Depends(get_db),
) -> dict:
    customer = customer_from_query(db, email, phone)
    claim = db.get(FiscalClaim, claim_id)
    if claim is None or claim.customer_id != customer.id:
        raise HTTPException(status_code=404, detail="Nota nao encontrada.")
    return FiscalClaimService.public_claim(claim)


@router.get("/wallet/fiscal-claims")
def wallet_fiscal_claims(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    customer = customer_from_query(db, email, phone)
    claims = db.scalars(
        select(FiscalClaim).where(FiscalClaim.customer_id == customer.id).order_by(FiscalClaim.submitted_at.desc())
    ).all()
    return [FiscalClaimService.public_claim(claim) for claim in claims]


@router.post("/rewards/{reward_id}/redeem")
def redeem_reward(reward_id: str, payload: RedeemRequest, db: Session = Depends(get_db)) -> dict:
    reward = db.get(Reward, reward_id)
    if reward is None:
        raise HTTPException(status_code=404, detail="Recompensa não encontrada.")
    customer = WalletService(db).get_or_create_customer(email=payload.email, phone=payload.phone, name=payload.name)
    redemption = RedemptionService(db).redeem(reward=reward, customer=customer, idempotency_key=payload.idempotency_key)
    db.commit()
    db.refresh(redemption)
    return serialize_model(redemption)


@router.post("/redemptions/{redemption_id}/fulfill")
def fulfill_redemption(redemption_id: str, payload: FulfillRedemptionRequest, db: Session = Depends(get_db)) -> dict:
    redemption = db.get(Redemption, redemption_id)
    if redemption is None:
        raise HTTPException(status_code=404, detail="Resgate não encontrado.")
    if payload.status not in {"fulfilled", "cancelled"}:
        raise HTTPException(status_code=422, detail="Status deve ser fulfilled ou cancelled.")
    redemption.status = payload.status
    redemption.fulfilled_at = datetime.now(timezone.utc) if payload.status == "fulfilled" else None
    db.commit()
    db.refresh(redemption)
    return serialize_model(redemption)


@router.get("/wallet/me")
def wallet_me(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> dict:
    customer = WalletService(db).get_or_create_customer(email=email, phone=phone)
    db.commit()
    return WalletService(db).wallet_summary(customer)


@router.get("/wallet/balances")
def wallet_balances(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> dict:
    customer = WalletService(db).get_or_create_customer(email=email, phone=phone)
    db.commit()
    return WalletService(db).wallet_summary(customer)


@router.get("/wallet/programs")
def wallet_programs(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    customer = customer_from_query(db, email, phone)
    db.commit()
    return WalletService(db).wallet_summary(customer)["programs"]


@router.get("/wallet/programs/{program_id}")
def wallet_program_detail(program_id: str, email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> dict:
    customer = customer_from_query(db, email, phone)
    summary = WalletService(db).wallet_summary(customer)
    for program in summary["programs"]:
        if program["program_id"] == program_id:
            return program
    raise HTTPException(status_code=404, detail="Programa não encontrado na carteira.")


@router.get("/wallet/rewards")
def wallet_rewards(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    customer = customer_from_query(db, email, phone)
    summary = WalletService(db).wallet_summary(customer)
    rewards = []
    for program in summary["programs"]:
        for reward in program["rewards"]:
            rewards.append({**reward, "program_id": program["program_id"], "organization_name": program["organization_name"]})
    return rewards


@router.get("/wallet/campaigns")
def wallet_campaigns(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    customer = customer_from_query(db, email, phone)
    summary = WalletService(db).wallet_summary(customer)
    campaigns = []
    for program in summary["programs"]:
        for campaign in program["campaigns"]:
            campaigns.append({**campaign, "program_id": program["program_id"], "organization_name": program["organization_name"]})
    return campaigns


@router.get("/wallet/history")
def wallet_history(email: str | None = None, phone: str | None = None, db: Session = Depends(get_db)) -> list[dict]:
    customer = customer_from_query(db, email, phone)
    events = db.scalars(select(PointsLedger).where(PointsLedger.customer_id == customer.id).order_by(PointsLedger.created_at.desc())).all()
    return [serialize_model(event) for event in events]


@router.get("/wallet/discover")
def wallet_discover(db: Session = Depends(get_db)) -> list[dict]:
    return DiscoveryService(db).participating_companies()


@router.post("/wallet/programs/{program_id}/join")
def join_program(program_id: str, payload: LoginRequest, db: Session = Depends(get_db)) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")
    customer = WalletService(db).get_or_create_customer(email=payload.email, phone=payload.phone, name=payload.name)
    membership = WalletService(db).join_program(customer, program)
    db.commit()
    db.refresh(membership)
    return serialize_model(membership)


@router.get("/business/programs/{program_id}/dashboard")
def business_dashboard(program_id: str, db: Session = Depends(get_db)) -> dict:
    program = db.get(LoyaltyProgram, program_id)
    if program is None:
        raise HTTPException(status_code=404, detail="Programa não encontrado.")
    organization_wallet = db.scalar(select(OrganizationWallet).where(OrganizationWallet.organization_id == program.organization_id))
    rewards = db.scalars(select(Reward).where(Reward.loyalty_program_id == program_id)).all()
    campaigns = db.scalars(select(Campaign).where(Campaign.loyalty_program_id == program_id)).all()
    qrs = db.scalars(select(QRCode).where(QRCode.loyalty_program_id == program_id)).all()
    redemptions = db.scalars(
        select(Redemption)
        .where(Redemption.loyalty_program_id == program_id)
        .order_by(Redemption.created_at.desc())
        .limit(20)
    ).all()
    customer_rows = db.execute(
        select(Customer, WalletBalance)
        .join(WalletBalance, WalletBalance.customer_id == Customer.id)
        .where(WalletBalance.loyalty_program_id == program_id)
        .order_by(WalletBalance.updated_at.desc())
        .limit(20)
    ).all()
    transactions = db.scalars(
        select(OnchainTransaction)
        .where(OnchainTransaction.loyalty_program_id == program_id)
        .order_by(OnchainTransaction.created_at.desc())
        .limit(8)
    ).all()
    metrics = LoyaltyService(db).program_metrics(program_id)
    fiscal_claims = db.scalars(
        select(FiscalClaim)
        .where(FiscalClaim.loyalty_program_id == program_id)
        .order_by(FiscalClaim.submitted_at.desc())
        .limit(20)
    ).all()
    fiscal_identities = db.scalars(
        select(OrganizationFiscalIdentity).where(OrganizationFiscalIdentity.loyalty_program_id == program_id)
    ).all()
    return {
        "program": serialize_model(program),
        "organization_wallet": serialize_model(organization_wallet) if organization_wallet else None,
        "metrics": metrics,
        "rewards": [serialize_model(reward) for reward in rewards],
        "campaigns": [serialize_model(campaign) for campaign in campaigns],
        "qr_codes": [serialize_model(qr) for qr in qrs],
        "redemptions": [serialize_model(redemption) for redemption in redemptions],
        "customers": [
            {
                "id": customer.id,
                "name": customer.name,
                "email": customer.email,
                "phone": customer.phone,
                "balance": balance.balance,
                "last_activity_at": balance.updated_at,
            }
            for customer, balance in customer_rows
        ],
        "recent_transactions": [serialize_model(tx) for tx in transactions],
        "fiscal_identities": [serialize_model(identity) for identity in fiscal_identities],
        "fiscal_claims": [FiscalClaimService.public_claim(claim) for claim in fiscal_claims],
    }


@router.get("/admin/overview")
def admin_overview(db: Session = Depends(get_db)) -> dict:
    return {
        "organizations": len(db.scalars(select(Organization)).all()),
        "organization_members": len(db.scalars(select(OrganizationMember)).all()),
        "organization_wallets": len(db.scalars(select(OrganizationWallet)).all()),
        "programs": len(db.scalars(select(LoyaltyProgram)).all()),
        "partner_campaigns": len(db.scalars(select(PartnerCampaign)).all()),
        "customers": len(db.scalars(select(Customer)).all()),
        "wallet_balances": len(db.scalars(select(WalletBalance)).all()),
        "onchain_transactions": len(db.scalars(select(OnchainTransaction)).all()),
        "webhook_events": len(db.scalars(select(WebhookEvent)).all()),
        "webhook_errors": len(db.scalars(select(WebhookEvent).where(WebhookEvent.error_message.is_not(None))).all()),
        "transaction_errors": len(
            db.scalars(
                select(OnchainTransaction).where(
                    (OnchainTransaction.error_message.is_not(None)) | (OnchainTransaction.status == "failed")
                )
            ).all()
        ),
        "redemptions": len(db.scalars(select(Redemption)).all()),
        "ledger_events": len(db.scalars(select(PointsLedger)).all()),
        "fiscal_claims": len(db.scalars(select(FiscalClaim)).all()),
        "fiscal_claims_pending": len(
            db.scalars(select(FiscalClaim).where(FiscalClaim.status.in_(["received", "validating", "validation_error", "pending_review"]))).all()
        ),
        "fiscal_claims_confirmed": len(db.scalars(select(FiscalClaim).where(FiscalClaim.status == "confirmed")).all()),
    }


@router.get("/admin/blockchain/status")
def admin_blockchain_status() -> dict:
    return BlockchainService.status()


@router.get("/admin/fiscal/status")
def admin_fiscal_status() -> dict:
    settings = get_settings()
    adapter = default_adapter_for(settings.fiscal_pilot_uf.upper())
    return {
        "pilot_uf": settings.fiscal_pilot_uf.upper(),
        "validation_mode": settings.fiscal_validation_mode.lower(),
        "adapter": adapter.name if adapter else None,
        "configured": adapter is not None,
        "auto_process_scans": settings.fiscal_auto_process_scans,
        "mint_enabled": settings.fiscal_mint_enabled,
    }


@router.get("/admin/fiscal/metrics")
def admin_fiscal_metrics(db: Session = Depends(get_db)) -> dict:
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    status_rows = db.execute(select(FiscalClaim.status, func.count(FiscalClaim.id)).group_by(FiscalClaim.status)).all()
    uf_rows = db.execute(select(FiscalClaim.uf, func.count(FiscalClaim.id)).group_by(FiscalClaim.uf)).all()
    recent_total = db.scalar(select(func.count(FiscalClaim.id)).where(FiscalClaim.submitted_at >= since)) or 0
    recent_errors = db.scalar(
        select(func.count(FiscalClaim.id)).where(
            FiscalClaim.submitted_at >= since,
            FiscalClaim.status.in_(["validation_error", "pending_review"]),
        )
    ) or 0
    durations = []
    validated_claims = db.scalars(
        select(FiscalClaim).where(FiscalClaim.validated_at.is_not(None), FiscalClaim.submitted_at >= since)
    ).all()
    for claim in validated_claims:
        submitted = claim.submitted_at if claim.submitted_at.tzinfo else claim.submitted_at.replace(tzinfo=timezone.utc)
        validated = claim.validated_at if claim.validated_at.tzinfo else claim.validated_at.replace(tzinfo=timezone.utc)
        durations.append(max((validated - submitted).total_seconds(), 0))
    error_rate = (int(recent_errors) / int(recent_total)) if recent_total else 0.0
    return {
        "by_status": {status: count for status, count in status_rows},
        "by_uf": {uf: count for uf, count in uf_rows},
        "last_24h": int(recent_total),
        "errors_last_24h": int(recent_errors),
        "error_rate_last_24h": round(error_rate, 4),
        "average_validation_seconds": round(sum(durations) / len(durations), 2) if durations else None,
        "adapter_alert": int(recent_total) >= 5 and error_rate >= 0.2,
    }


@router.get("/admin/blockchain/rpc-health")
def admin_blockchain_rpc_health() -> dict:
    return BlockchainService.rpc_health()


@router.get("/admin/blockchain/enhanced-transactions/{address}")
def admin_enhanced_transactions(address: str, limit: int = 20) -> dict:
    try:
        transactions = HeliusDataService().enhanced_transactions_for_address(address, limit=limit)
    except HeliusDataError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return {"address": address, "transactions": transactions}


@router.get("/admin/organizations")
def admin_organizations(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(org) for org in db.scalars(select(Organization)).all()]


@router.get("/admin/organization-members")
def admin_organization_members(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(member) for member in db.scalars(select(OrganizationMember)).all()]


@router.get("/admin/organization-wallets")
def admin_organization_wallets(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(wallet) for wallet in db.scalars(select(OrganizationWallet)).all()]


@router.get("/admin/programs")
def admin_programs(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(program) for program in db.scalars(select(LoyaltyProgram)).all()]


@router.get("/admin/partner-campaigns")
def admin_partner_campaigns(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(campaign) for campaign in db.scalars(select(PartnerCampaign).order_by(PartnerCampaign.created_at.desc())).all()]


@router.get("/admin/customers")
def admin_customers(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(customer) for customer in db.scalars(select(Customer)).all()]


@router.get("/admin/customer-wallets")
def admin_customer_wallets(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(wallet) for wallet in db.scalars(select(CustomerWallet)).all()]


@router.get("/admin/fiscal-claims")
def admin_fiscal_claims(
    status: str | None = None,
    uf: str | None = None,
    cnpj: str | None = None,
    min_risk: int = 0,
    db: Session = Depends(get_db),
) -> list[dict]:
    statement = select(FiscalClaim)
    if status:
        statement = statement.where(FiscalClaim.status == status)
    if uf:
        statement = statement.where(FiscalClaim.uf == uf.upper())
    if cnpj:
        statement = statement.where(FiscalClaim.issuer_cnpj == "".join(character for character in cnpj if character.isdigit()))
    statement = statement.where(FiscalClaim.risk_score >= min_risk).order_by(FiscalClaim.submitted_at.desc())
    return [FiscalClaimService.public_claim(claim) for claim in db.scalars(statement).all()]


@router.get("/admin/fiscal-claims/{claim_id}/attempts")
def admin_fiscal_claim_attempts(claim_id: str, db: Session = Depends(get_db)) -> list[dict]:
    if db.get(FiscalClaim, claim_id) is None:
        raise HTTPException(status_code=404, detail="Nota nao encontrada.")
    attempts = db.scalars(
        select(FiscalValidationAttempt)
        .where(FiscalValidationAttempt.fiscal_claim_id == claim_id)
        .order_by(FiscalValidationAttempt.attempt_number)
    ).all()
    return [serialize_model(attempt) for attempt in attempts]


@router.post("/admin/fiscal-claims/{claim_id}/reprocess")
def admin_reprocess_fiscal_claim(claim_id: str, db: Session = Depends(get_db)) -> dict:
    claim = db.get(FiscalClaim, claim_id)
    if claim is None:
        raise HTTPException(status_code=404, detail="Nota nao encontrada.")
    if claim.status not in {"validation_error", "pending_review", "approved"}:
        raise HTTPException(status_code=409, detail="Estado da nota nao permite reprocessamento.")
    if claim.status == "pending_review" and not claim.encrypted_qr_payload:
        raise HTTPException(status_code=409, detail="Nota sem payload para nova consulta; use decisao administrativa.")
    claim.status = "received" if claim.encrypted_qr_payload else "approved"
    claim.rejection_code = None
    claim.rejection_reason = None
    try:
        FiscalClaimService(db).process(claim)
        db.commit()
        db.refresh(claim)
        return FiscalClaimService.public_claim(claim)
    except FiscalClaimError as exc:
        db.rollback()
        raise fiscal_error(exc) from exc


@router.post("/admin/fiscal-claims/{claim_id}/decision")
def admin_decide_fiscal_claim(claim_id: str, payload: FiscalAdminDecision, db: Session = Depends(get_db)) -> dict:
    claim = db.get(FiscalClaim, claim_id)
    if claim is None:
        raise HTTPException(status_code=404, detail="Nota nao encontrada.")
    if claim.status not in {"pending_review", "validation_error", "received"}:
        raise HTTPException(status_code=409, detail="Nota nao esta aguardando decisao.")
    try:
        service = FiscalClaimService(db)
        service.admin_decide(
            claim,
            decision=payload.decision,
            reason=payload.reason,
            total_amount_cents=payload.total_amount_cents,
            points_amount=payload.points_amount,
        )
        db.commit()
        db.refresh(claim)
        return service.public_claim(claim)
    except FiscalClaimError as exc:
        db.rollback()
        raise fiscal_error(exc) from exc


@router.get("/admin/onchain-transactions")
def admin_onchain_transactions(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(tx) for tx in db.scalars(select(OnchainTransaction).order_by(OnchainTransaction.created_at.desc())).all()]


@router.get("/admin/webhook-events")
def admin_webhook_events(db: Session = Depends(get_db)) -> list[dict]:
    return [serialize_model(event) for event in db.scalars(select(WebhookEvent).order_by(WebhookEvent.created_at.desc())).all()]


@router.post("/admin/webhook-events/{event_id}/reprocess")
def admin_reprocess_webhook_event(event_id: str, db: Session = Depends(get_db)) -> dict:
    event = db.get(WebhookEvent, event_id)
    if event is None:
        raise HTTPException(status_code=404, detail="Evento não encontrado.")
    WebhookService(db).process_event(event)
    db.commit()
    db.refresh(event)
    return serialize_model(event)


@router.post("/webhooks/helius")
def helius_webhook(payload: dict | list[dict], db: Session = Depends(get_db)) -> dict | list[dict]:
    webhook_service = WebhookService(db)
    if isinstance(payload, list):
        events = [webhook_service.ingest_helius(item) for item in payload]
        db.commit()
        for event in events:
            db.refresh(event)
        return [serialize_model(event) for event in events]

    event = webhook_service.ingest_helius(payload)
    db.commit()
    db.refresh(event)
    return serialize_model(event)


@router.post("/dev/seed")
def seed_demo(db: Session = Depends(get_db)) -> dict:
    CampaignService(db).ensure_templates()
    user = db.scalar(select(User).where(User.email == "dono@demo.local"))
    if user is None:
        user = User(email="dono@demo.local", name="Dono Demo", role="owner")
        db.add(user)
        db.flush()

    org_specs = [
        ("Café Aurora", "cafe-aurora", "Cafeteria", "Grãos", "12345678000195"),
        ("Barbearia Prime", "barbearia-prime", "Barbearia", "Cortes", "98765432000198"),
    ]
    programs = []
    for name, slug, category, points_name, cnpj in org_specs:
        org = db.scalar(select(Organization).where(Organization.slug == slug))
        if org is None:
            org = Organization(name=name, slug=slug, category=category, owner_user_id=user.id)
            db.add(org)
            db.flush()
            OrganizationWalletService(db).get_or_create_wallet(org)
            db.add(OrganizationLocation(organization_id=org.id, name=f"{name} Centro", city="Curitiba", neighborhood="Centro"))
        else:
            OrganizationWalletService(db).get_or_create_wallet(org)
        ensure_organization_member(db, organization_id=org.id, user_id=user.id, role="owner")
        program = db.scalar(select(LoyaltyProgram).where(LoyaltyProgram.organization_id == org.id))
        if program is None:
            program = LoyaltyProgram(
                organization_id=org.id,
                name=f"Clube {name}",
                points_name=points_name,
                token_symbol=slug.replace("-", "")[:8].upper(),
                status="pending_blockchain",
            )
            db.add(program)
            db.flush()
            db.add(OutboxEvent(event_type="program.activate", aggregate_type="program", aggregate_id=program.id, payload="{}"))
            db.add(Reward(loyalty_program_id=program.id, title=f"Benefício {name}", description="Recompensa de demonstração.", points_cost=50, stock_quantity=20))
            db.add(RewardRule(loyalty_program_id=program.id, name="Compra padrão", rule_type="manual_grant", points_amount=10, active=True))
            CampaignService(db).create_from_template(program_id=program.id, template_key="volte_em_7_dias")
        fiscal_rule = db.scalar(
            select(RewardRule).where(
                RewardRule.loyalty_program_id == program.id,
                RewardRule.rule_type == "fiscal_proportional",
            )
        )
        if fiscal_rule is None:
            db.add(
                RewardRule(
                    loyalty_program_id=program.id,
                    name="1 ponto por R$ 1 em nota",
                    rule_type="fiscal_proportional",
                    points_amount=1,
                    spend_amount=100,
                    min_spend_amount_cents=100,
                    max_points_per_invoice=500,
                    submission_window_days=7,
                    active=True,
                )
            )
        fiscal_identity = db.scalar(select(OrganizationFiscalIdentity).where(OrganizationFiscalIdentity.cnpj == cnpj))
        if fiscal_identity is None:
            db.add(
                OrganizationFiscalIdentity(
                    organization_id=org.id,
                    loyalty_program_id=program.id,
                    cnpj=cnpj,
                    legal_name=name,
                    uf="PR",
                    active=True,
                )
            )
        programs.append(program)

    customer = WalletService(db).get_or_create_customer(email="cliente@demo.local", phone="+5511999999999", name="Cliente Demo")
    for program in programs:
        WalletService(db).join_program(customer, program)
        seed_key = f"seed:{program.id}:customer:{customer.id}"
        if db.scalar(select(PointsLedger).where(PointsLedger.idempotency_key == seed_key)) is None:
            WalletService(db).add_balance(customer, program, 60, signature="seed")
            db.add(
                PointsLedger(
                    loyalty_program_id=program.id,
                    customer_id=customer.id,
                    event_type="earn",
                    points_amount=60,
                    status="confirmed",
                    idempotency_key=seed_key,
                )
            )

    expired_qr = QRCode(
        loyalty_program_id=programs[0].id,
        organization_id=programs[0].organization_id,
        qr_type="earn",
        points_amount=10,
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
        active=True,
    )
    db.add(expired_qr)
    db.commit()
    return {"status": "seeded", "customer_email": "cliente@demo.local", "program_ids": [program.id for program in programs]}
