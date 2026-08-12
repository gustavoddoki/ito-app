from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from uuid import uuid4

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


def new_id() -> str:
    return str(uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ProgramStatus(str, Enum):
    draft = "draft"
    active = "active"
    paused = "paused"


class TransactionStatus(str, Enum):
    pending = "pending"
    confirmed = "confirmed"
    failed = "failed"


class FiscalClaimStatus(str, Enum):
    received = "received"
    validating = "validating"
    pending_review = "pending_review"
    approved = "approved"
    mint_pending = "mint_pending"
    confirmed = "confirmed"
    rejected = "rejected"
    validation_error = "validation_error"


class QRType(str, Enum):
    earn = "earn"
    redeem = "redeem"
    checkin = "checkin"
    referral = "referral"


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(32), unique=True)
    name: Mapped[str | None] = mapped_column(String(160))
    role: Mapped[str] = mapped_column(String(40), default="member")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(160))
    slug: Mapped[str] = mapped_column(String(120), unique=True)
    document_number: Mapped[str | None] = mapped_column(String(40))
    document_hash: Mapped[str | None] = mapped_column(String(64), unique=True, index=True)
    category: Mapped[str | None] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    logo_url: Mapped[str | None] = mapped_column(String(500))
    primary_color: Mapped[str | None] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    timezone: Mapped[str] = mapped_column(String(80), default="America/Sao_Paulo")
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    locations: Mapped[list["OrganizationLocation"]] = relationship(back_populates="organization")
    programs: Mapped[list["LoyaltyProgram"]] = relationship(back_populates="organization")


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_member"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(40), default="owner")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrganizationWallet(Base):
    __tablename__ = "organization_wallets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), unique=True)
    wallet_address: Mapped[str] = mapped_column(String(128), unique=True)
    provider: Mapped[str] = mapped_column(String(80), default="platform")
    custody_type: Mapped[str] = mapped_column(String(40), default="custodial")
    custody_key_ref: Mapped[str | None] = mapped_column(String(255))
    custody_status: Mapped[str] = mapped_column(String(40), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrganizationLocation(Base):
    __tablename__ = "organization_locations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(160))
    address: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(120))
    neighborhood: Mapped[str | None] = mapped_column(String(120))
    latitude: Mapped[str | None] = mapped_column(String(40))
    longitude: Mapped[str | None] = mapped_column(String(40))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="locations")


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str | None] = mapped_column(String(160))
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    phone: Mapped[str | None] = mapped_column(String(32), unique=True)
    cpf_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    cpf_last4: Mapped[str | None] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(40), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    wallets: Mapped[list["CustomerWallet"]] = relationship(back_populates="customer")


class CustomerWallet(Base):
    __tablename__ = "customer_wallets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    wallet_address: Mapped[str] = mapped_column(String(128), unique=True)
    provider: Mapped[str] = mapped_column(String(80), default="platform")
    custody_type: Mapped[str] = mapped_column(String(40), default="custodial")
    custody_key_ref: Mapped[str | None] = mapped_column(String(255))
    custody_status: Mapped[str] = mapped_column(String(40), default="active")
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    customer: Mapped[Customer] = relationship(back_populates="wallets")


class LoyaltyProgram(Base):
    __tablename__ = "loyalty_programs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(160))
    points_name: Mapped[str] = mapped_column(String(80), default="pontos")
    token_symbol: Mapped[str] = mapped_column(String(16))
    mint_address: Mapped[str | None] = mapped_column(String(128), unique=True)
    vault_token_account_address: Mapped[str | None] = mapped_column(String(128), unique=True)
    visible_in_wallet: Mapped[bool] = mapped_column(Boolean, default=True)
    terms_url: Mapped[str | None] = mapped_column(String(500))
    points_expire_days: Mapped[int | None] = mapped_column(Integer)
    cashback_rate_bps: Mapped[int] = mapped_column(Integer, default=500)
    tokens_per_real: Mapped[int] = mapped_column(Integer, default=100)
    max_redemption_bps: Mapped[int] = mapped_column(Integer, default=3000)
    minimum_purchase_cents: Mapped[int] = mapped_column(Integer, default=0)
    asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"))
    config_version: Mapped[int] = mapped_column(Integer, default=1)
    settlement_mode: Mapped[str] = mapped_column(String(20), default="aggregated")
    settlement_paused: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(40), default=ProgramStatus.draft.value)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    organization: Mapped[Organization] = relationship(back_populates="programs")


class WalletProgramMembership(Base):
    __tablename__ = "wallet_program_memberships"
    __table_args__ = (UniqueConstraint("customer_id", "loyalty_program_id", name="uq_customer_program"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    customer_wallet_id: Mapped[str] = mapped_column(ForeignKey("customer_wallets.id"))
    status: Mapped[str] = mapped_column(String(40), default="active")
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WalletBalance(Base):
    __tablename__ = "wallet_balances"
    __table_args__ = (UniqueConstraint("customer_id", "loyalty_program_id", name="uq_wallet_balance"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    mint_address: Mapped[str | None] = mapped_column(String(128))
    wallet_address: Mapped[str] = mapped_column(String(128))
    token_account_address: Mapped[str | None] = mapped_column(String(128))
    balance: Mapped[int] = mapped_column(Integer, default=0)
    reserved_balance: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=0)
    last_onchain_signature: Mapped[str | None] = mapped_column(String(128))
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class RewardRule(Base):
    __tablename__ = "reward_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    name: Mapped[str] = mapped_column(String(160))
    rule_type: Mapped[str] = mapped_column(String(80))
    points_amount: Mapped[int] = mapped_column(Integer, default=0)
    spend_amount: Mapped[int | None] = mapped_column(Integer)
    min_spend_amount_cents: Mapped[int | None] = mapped_column(Integer)
    max_points_per_invoice: Mapped[int | None] = mapped_column(Integer)
    submission_window_days: Mapped[int] = mapped_column(Integer, default=7)
    requires_cpf: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class Reward(Base):
    __tablename__ = "rewards"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    points_cost: Mapped[int] = mapped_column(Integer)
    stock_quantity: Mapped[int | None] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CampaignTemplate(Base):
    __tablename__ = "campaign_templates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    key: Mapped[str] = mapped_column(String(120), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    campaign_type: Mapped[str] = mapped_column(String(80))
    default_config: Mapped[str] = mapped_column(Text, default="{}")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    campaign_type: Mapped[str] = mapped_column(String(80))
    template_key: Mapped[str | None] = mapped_column(String(120))
    target_description: Mapped[str | None] = mapped_column(Text)
    points_reward: Mapped[int | None] = mapped_column(Integer)
    reward_id: Mapped[str | None] = mapped_column(ForeignKey("rewards.id"))
    min_visits: Mapped[int | None] = mapped_column(Integer)
    return_within_days: Mapped[int | None] = mapped_column(Integer)
    location_id: Mapped[str | None] = mapped_column(ForeignKey("organization_locations.id"))
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PartnerCampaign(Base):
    __tablename__ = "partner_campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    primary_organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    partner_organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    campaign_id: Mapped[str] = mapped_column(ForeignKey("campaigns.id"))
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class QRCode(Base):
    __tablename__ = "qr_codes"
    __table_args__ = (UniqueConstraint("nonce", name="uq_qr_nonce"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    location_id: Mapped[str | None] = mapped_column(ForeignKey("organization_locations.id"))
    reward_id: Mapped[str | None] = mapped_column(ForeignKey("rewards.id"))
    qr_type: Mapped[str] = mapped_column(String(40), default=QRType.earn.value)
    nonce: Mapped[str] = mapped_column(String(80), default=new_id)
    points_amount: Mapped[int] = mapped_column(Integer, default=0)
    max_uses: Mapped[int] = mapped_column(Integer, default=1)
    used_count: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PointsLedger(Base):
    __tablename__ = "points_ledger"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_ledger_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    event_type: Mapped[str] = mapped_column(String(40))
    points_amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), default=TransactionStatus.pending.value)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    related_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("onchain_transactions.id"))
    source_ip: Mapped[str | None] = mapped_column(String(80))
    device_fingerprint: Mapped[str | None] = mapped_column(String(160))
    transaction_type: Mapped[str | None] = mapped_column(String(40))
    reference_type: Mapped[str | None] = mapped_column(String(40))
    reference_id: Mapped[str | None] = mapped_column(String(36))
    direction: Mapped[str | None] = mapped_column(String(10))
    balance_before: Mapped[int | None] = mapped_column(Integer)
    balance_after: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrganizationFiscalIdentity(Base):
    __tablename__ = "organization_fiscal_identities"
    __table_args__ = (UniqueConstraint("cnpj", name="uq_fiscal_identity_cnpj"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    cnpj: Mapped[str] = mapped_column(String(14))
    legal_name: Mapped[str] = mapped_column(String(200))
    uf: Mapped[str] = mapped_column(String(2))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FiscalClaim(Base):
    __tablename__ = "fiscal_claims"
    __table_args__ = (
        UniqueConstraint("access_key", name="uq_fiscal_claim_access_key"),
        UniqueConstraint("ledger_id", name="uq_fiscal_claim_ledger"),
        UniqueConstraint("onchain_transaction_id", name="uq_fiscal_claim_onchain_tx"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    access_key: Mapped[str] = mapped_column(String(44))
    access_key_hash: Mapped[str] = mapped_column(String(64), index=True)
    encrypted_qr_payload: Mapped[str | None] = mapped_column(Text)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"))
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"))
    issuer_cnpj: Mapped[str] = mapped_column(String(14), index=True)
    uf: Mapped[str] = mapped_column(String(2), index=True)
    document_model: Mapped[str] = mapped_column(String(2))
    environment: Mapped[str] = mapped_column(String(20))
    source_url_host: Mapped[str] = mapped_column(String(255))
    total_amount_cents: Mapped[int | None] = mapped_column(Integer)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fiscal_status: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40), default=FiscalClaimStatus.received.value, index=True)
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    rejection_code: Mapped[str | None] = mapped_column(String(80))
    rejection_reason: Mapped[str | None] = mapped_column(String(500))
    points_amount: Mapped[int | None] = mapped_column(Integer)
    ledger_id: Mapped[str | None] = mapped_column(ForeignKey("points_ledger.id"))
    onchain_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("onchain_transactions.id"))
    device_fingerprint: Mapped[str | None] = mapped_column(String(160), index=True)
    source_ip: Mapped[str | None] = mapped_column(String(80))
    validation_attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    validated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class FiscalValidationAttempt(Base):
    __tablename__ = "fiscal_validation_attempts"
    __table_args__ = (UniqueConstraint("fiscal_claim_id", "attempt_number", name="uq_fiscal_attempt_number"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    fiscal_claim_id: Mapped[str] = mapped_column(ForeignKey("fiscal_claims.id"))
    adapter: Mapped[str] = mapped_column(String(120))
    attempt_number: Mapped[int] = mapped_column(Integer)
    result: Mapped[str] = mapped_column(String(40))
    http_status: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(80))
    evidence_hash: Mapped[str | None] = mapped_column(String(64))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OnchainTransaction(Base):
    __tablename__ = "onchain_transactions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"))
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"))
    transaction_type: Mapped[str] = mapped_column(String(60))
    operation_key: Mapped[str | None] = mapped_column(String(160), unique=True)
    signature: Mapped[str] = mapped_column(String(128), unique=True)
    status: Mapped[str] = mapped_column(String(40), default=TransactionStatus.pending.value)
    error_message: Mapped[str | None] = mapped_column(Text)
    raw_payload: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Redemption(Base):
    __tablename__ = "redemptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    reward_id: Mapped[str] = mapped_column(ForeignKey("rewards.id"))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    points_cost: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), default="pending")
    onchain_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("onchain_transactions.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    fulfilled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    provider: Mapped[str] = mapped_column(String(80), default="helius")
    event_type: Mapped[str] = mapped_column(String(80))
    signature: Mapped[str | None] = mapped_column(String(128))
    payload: Mapped[str] = mapped_column(Text)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuthChallenge(Base):
    __tablename__ = "auth_challenges"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"))
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    device_id: Mapped[str | None] = mapped_column(String(160))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (UniqueConstraint("organization_id", "external_reference", name="uq_purchase_external_reference"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    location_id: Mapped[str] = mapped_column(ForeignKey("organization_locations.id"))
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"))
    external_reference: Mapped[str] = mapped_column(String(160))
    gross_amount_cents: Mapped[int] = mapped_column(Integer)
    token_discount_cents: Mapped[int] = mapped_column(Integer, default=0)
    ineligible_amount_cents: Mapped[int] = mapped_column(Integer, default=0)
    cash_amount_cents: Mapped[int] = mapped_column(Integer)
    eligible_cashback_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    status: Mapped[str] = mapped_column(String(40), default="created", index=True)
    purchased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class PurchaseQRCode(Base):
    __tablename__ = "purchase_qr_codes"
    __table_args__ = (
        UniqueConstraint("purchase_id", name="uq_purchase_qr_purchase"),
        UniqueConstraint("nonce", name="uq_purchase_qr_nonce"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    purchase_id: Mapped[str] = mapped_column(ForeignKey("purchases.id"))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    nonce: Mapped[str] = mapped_column(String(80), default=new_id)
    payload_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), default="active", index=True)
    signature: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CashbackTransaction(Base):
    __tablename__ = "cashback_transactions"
    __table_args__ = (
        UniqueConstraint("purchase_id", name="uq_cashback_purchase"),
        UniqueConstraint("idempotency_key", name="uq_cashback_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    purchase_id: Mapped[str] = mapped_column(ForeignKey("purchases.id"))
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    cashback_rate_bps: Mapped[int] = mapped_column(Integer)
    eligible_amount_cents: Mapped[int] = mapped_column(Integer)
    token_amount: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), default="pending_blockchain", index=True)
    onchain_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("onchain_transactions.id"))
    ledger_id: Mapped[str] = mapped_column(ForeignKey("points_ledger.id"), unique=True)
    operation_id: Mapped[str | None] = mapped_column(ForeignKey("business_operations.id"), unique=True)
    credit_lot_id: Mapped[str | None] = mapped_column(ForeignKey("credit_lots.id"), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    failure_code: Mapped[str | None] = mapped_column(String(80))
    risk_score: Mapped[int] = mapped_column(Integer, default=0)
    risk_level: Mapped[str] = mapped_column(String(20), default="LOW")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TokenRedemption(Base):
    __tablename__ = "token_redemptions"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_token_redemption_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"))
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"))
    purchase_id: Mapped[str | None] = mapped_column(ForeignKey("purchases.id"))
    requested_token_amount: Mapped[int] = mapped_column(Integer)
    approved_token_amount: Mapped[int] = mapped_column(Integer)
    benefit_amount_cents: Mapped[int] = mapped_column(Integer)
    purchase_amount_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), default="reserved", index=True)
    qr_nonce: Mapped[str] = mapped_column(String(80), unique=True, default=new_id)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    onchain_transaction_id: Mapped[str | None] = mapped_column(ForeignKey("onchain_transactions.id"))
    ledger_id: Mapped[str | None] = mapped_column(ForeignKey("points_ledger.id"), unique=True)
    operation_id: Mapped[str | None] = mapped_column(ForeignKey("business_operations.id"), unique=True)
    idempotency_key: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (UniqueConstraint("event_type", "aggregate_id", name="uq_outbox_operation"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    aggregate_type: Mapped[str] = mapped_column(String(80))
    aggregate_id: Mapped[str] = mapped_column(String(36))
    payload: Mapped[str] = mapped_column(Text, default="{}")
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    actor_type: Mapped[str] = mapped_column(String(40))
    actor_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(120), index=True)
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(36))
    before_data: Mapped[str | None] = mapped_column(Text)
    after_data: Mapped[str | None] = mapped_column(Text)
    ip_address: Mapped[str | None] = mapped_column(String(80))
    user_agent: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    event_type: Mapped[str] = mapped_column(String(80), index=True)
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(40), default="delivered")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Asset(Base):
    __tablename__ = "assets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    code: Mapped[str] = mapped_column(String(80), unique=True)
    asset_type: Mapped[str] = mapped_column(String(40))
    decimals: Mapped[int] = mapped_column(Integer, default=0)
    solana_mint_address: Mapped[str | None] = mapped_column(String(128), unique=True)
    token_program: Mapped[str | None] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(40), default="draft")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LedgerAccount(Base):
    __tablename__ = "ledger_accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    scope_key: Mapped[str] = mapped_column(String(260), unique=True)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), index=True)
    account_type: Mapped[str] = mapped_column(String(60), index=True)
    allow_negative: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(40), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class BusinessOperation(Base):
    __tablename__ = "business_operations"
    __table_args__ = (UniqueConstraint("organization_id", "idempotency_key", name="uq_business_operation_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    operation_type: Mapped[str] = mapped_column(String(60), index=True)
    organization_id: Mapped[str | None] = mapped_column(ForeignKey("organizations.id"), index=True)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    customer_id: Mapped[str | None] = mapped_column(ForeignKey("customers.id"), index=True)
    external_reference: Mapped[str | None] = mapped_column(String(200))
    idempotency_key: Mapped[str] = mapped_column(String(200))
    request_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JournalEntry(Base):
    __tablename__ = "journal_entries"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    sequence: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    operation_id: Mapped[str] = mapped_column(ForeignKey("business_operations.id"), index=True)
    entry_type: Mapped[str] = mapped_column(String(60), index=True)
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    description: Mapped[str | None] = mapped_column(String(500))
    reversal_of_entry_id: Mapped[str | None] = mapped_column(ForeignKey("journal_entries.id"), unique=True)
    settlement_batch_id: Mapped[str | None] = mapped_column(ForeignKey("settlement_batches.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class JournalLine(Base):
    __tablename__ = "journal_lines"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    journal_entry_id: Mapped[str] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("ledger_accounts.id"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AccountBalance(Base):
    __tablename__ = "account_balances"

    account_id: Mapped[str] = mapped_column(ForeignKey("ledger_accounts.id"), primary_key=True)
    balance: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    version: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class CreditLot(Base):
    __tablename__ = "credit_lots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    operation_id: Mapped[str] = mapped_column(ForeignKey("business_operations.id"), index=True)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    lot_type: Mapped[str] = mapped_column(String(40), index=True)
    original_amount: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    remaining_amount: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    refund_policy: Mapped[str] = mapped_column(String(40), default="non_refundable")
    priority: Mapped[int] = mapped_column(Integer, default=100)
    status: Mapped[str] = mapped_column(String(40), default="active", index=True)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")


class LotConsumption(Base):
    __tablename__ = "lot_consumptions"
    __table_args__ = (UniqueConstraint("redemption_operation_id", "credit_lot_id", name="uq_lot_consumption"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    redemption_operation_id: Mapped[str] = mapped_column(ForeignKey("business_operations.id"), index=True)
    credit_lot_id: Mapped[str] = mapped_column(ForeignKey("credit_lots.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ConversionRule(Base):
    __tablename__ = "conversion_rules"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    source_asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    destination_asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    numerator: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    denominator: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    max_total_amount: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    max_amount_per_user: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    status: Mapped[str] = mapped_column(String(40), default="active")
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class SolanaTransactionIntent(Base):
    __tablename__ = "solana_transaction_intents"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_solana_intent_idempotency"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    operation_id: Mapped[str | None] = mapped_column(ForeignKey("business_operations.id"), index=True)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    intent_type: Mapped[str] = mapped_column(String(60), index=True)
    idempotency_key: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(40), default="created", index=True)
    payload: Mapped[str] = mapped_column(Text, default="{}")
    expected_asset_id: Mapped[str | None] = mapped_column(ForeignKey("assets.id"))
    expected_amount: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    signature: Mapped[str | None] = mapped_column(String(128), unique=True)
    slot: Mapped[int | None] = mapped_column(BigInteger)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    fee_lamports: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SolanaWebhookEvent(Base):
    __tablename__ = "solana_webhook_events"
    __table_args__ = (
        UniqueConstraint("signature", "instruction_index", "event_type", name="uq_solana_webhook_instruction"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    signature: Mapped[str] = mapped_column(String(128))
    instruction_index: Mapped[int] = mapped_column(Integer, default=0)
    event_type: Mapped[str] = mapped_column(String(80), default="transaction")
    payload: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), default="pending")


class SettlementBatch(Base):
    __tablename__ = "settlement_batches"
    __table_args__ = (
        UniqueConstraint("loyalty_program_id", "asset_id", "period_start", "period_end", name="uq_settlement_period"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"))
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    first_sequence: Mapped[int] = mapped_column(BigInteger)
    last_sequence: Mapped[int] = mapped_column(BigInteger)
    gross_issued: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    gross_redeemed: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    gross_expired: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    gross_refunded: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    net_supply_delta: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    ledger_closing_balance: Mapped[Decimal] = mapped_column(Numeric(38, 0), default=0)
    status: Mapped[str] = mapped_column(String(40), default="created", index=True)
    solana_intent_id: Mapped[str | None] = mapped_column(ForeignKey("solana_transaction_intents.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SettlementCursor(Base):
    __tablename__ = "settlement_cursors"

    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"), primary_key=True)
    asset_id: Mapped[str] = mapped_column(ForeignKey("assets.id"), primary_key=True)
    last_entry_sequence: Mapped[int] = mapped_column(BigInteger, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AuditBatch(Base):
    __tablename__ = "audit_batches"
    __table_args__ = (
        UniqueConstraint("first_sequence", "last_sequence", "canonicalization_version", name="uq_audit_range"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    first_sequence: Mapped[int] = mapped_column(BigInteger)
    last_sequence: Mapped[int] = mapped_column(BigInteger)
    entry_count: Mapped[int] = mapped_column(Integer)
    hash_algorithm: Mapped[str] = mapped_column(String(20), default="sha256")
    canonicalization_version: Mapped[int] = mapped_column(Integer, default=1)
    merkle_root: Mapped[str] = mapped_column(String(64))
    leaves_json: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(40), default="ready", index=True)
    solana_signature: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReconciliationRun(Base):
    __tablename__ = "reconciliation_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    reconciliation_type: Mapped[str] = mapped_column(String(60), index=True)
    loyalty_program_id: Mapped[str | None] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(40), default="running")
    expected_value: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    actual_value: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    difference: Mapped[Decimal | None] = mapped_column(Numeric(38, 0))
    details_json: Mapped[str] = mapped_column(Text, default="{}")


class RecoveryCase(Base):
    __tablename__ = "recovery_cases"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    loyalty_program_id: Mapped[str] = mapped_column(ForeignKey("loyalty_programs.id"), index=True)
    customer_id: Mapped[str] = mapped_column(ForeignKey("customers.id"), index=True)
    original_operation_id: Mapped[str] = mapped_column(ForeignKey("business_operations.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(38, 0))
    status: Mapped[str] = mapped_column(String(40), default="open")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
