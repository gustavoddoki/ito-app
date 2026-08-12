import base64
import hashlib
import hmac
import json
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    AuditLog,
    AuditBatch,
    BusinessOperation,
    CashbackTransaction,
    CreditLot,
    Customer,
    LoyaltyProgram,
    Notification,
    Organization,
    OrganizationLocation,
    OutboxEvent,
    PointsLedger,
    Purchase,
    PurchaseQRCode,
    RecoveryCase,
    SettlementBatch,
    SolanaTransactionIntent,
    TokenRedemption,
    WalletBalance,
)
from app.services.blockchain import BlockchainService
from app.services.wallet import WalletService
from app.services.ledger import LedgerService
from app.services.organization_wallet import OrganizationWalletService


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def fail(status: int, code: str, message: str) -> None:
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


class TransactionService:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _encode(payload: dict) -> tuple[str, str, str]:
        raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
        encoded = base64.urlsafe_b64encode(raw).decode().rstrip("=")
        signature = hmac.new(get_settings().qr_signing_secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        return encoded, signature, hashlib.sha256(raw).hexdigest()

    @staticmethod
    def _decode(token: str) -> dict:
        try:
            compact = token.rsplit("/", 1)[-1]
            encoded, signature = compact.split(".", 1)
            expected = hmac.new(get_settings().qr_signing_secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                raise ValueError
            raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
            payload = json.loads(raw)
            if int(payload["exp"]) <= int(datetime.now(timezone.utc).timestamp()):
                fail(409, "QR_EXPIRED", "QR Code expirado.")
            payload["_hash"] = hashlib.sha256(raw).hexdigest()
            payload["_signature"] = signature
            return payload
        except HTTPException:
            raise
        except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=422, detail={"code": "QR_INVALID", "message": "QR Code inválido."}) from exc

    @classmethod
    def purchase_qr_payload(cls, purchase: Purchase, qr: PurchaseQRCode) -> str:
        encoded, _, _ = cls._encode(
            {
                "v": 1,
                "typ": "purchase",
                "merchant_id": purchase.organization_id,
                "unit_id": purchase.location_id,
                "purchase_id": purchase.id,
                "amount_cents": purchase.gross_amount_cents,
                "currency": purchase.currency,
                "nonce": qr.nonce,
                "exp": int(aware(qr.expires_at).timestamp()),
            }
        )
        return f"https://app.ito.com/q/{encoded}.{qr.signature}"

    @classmethod
    def redemption_qr_payload(cls, redemption: TokenRedemption) -> str:
        encoded, signature, _ = cls._encode(
            {
                "v": 1,
                "typ": "redemption",
                "redemption_id": redemption.id,
                "merchant_id": redemption.organization_id,
                "token_amount": redemption.approved_token_amount,
                "benefit_amount_cents": redemption.benefit_amount_cents,
                "nonce": redemption.qr_nonce,
                "exp": int(aware(redemption.expires_at).timestamp()),
            }
        )
        return f"https://app.ito.com/r/{encoded}.{signature}"

    def audit(
        self,
        *,
        action: str,
        entity_type: str,
        entity_id: str,
        actor_type: str,
        actor_id: str | None,
        before: dict | None = None,
        after: dict | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> None:
        self.db.add(
            AuditLog(
                actor_type=actor_type,
                actor_id=actor_id,
                action=action,
                entity_type=entity_type,
                entity_id=entity_id,
                before_data=json.dumps(before, default=str) if before is not None else None,
                after_data=json.dumps(after, default=str) if after is not None else None,
                ip_address=ip_address,
                user_agent=user_agent,
            )
        )

    def active_program(self, organization_id: str, program_id: str | None = None) -> LoyaltyProgram:
        query = select(LoyaltyProgram).where(
            LoyaltyProgram.organization_id == organization_id,
            LoyaltyProgram.status == "active",
        )
        if program_id:
            query = query.where(LoyaltyProgram.id == program_id)
        programs = self.db.scalars(query.limit(2)).all()
        if len(programs) > 1 and not program_id:
            fail(422, "PROGRAM_ID_REQUIRED", "Informe o programa para esta operação.")
        program = programs[0] if programs else None
        if program is None:
            fail(409, "PROGRAM_INACTIVE", "O estabelecimento não possui um programa ativo.")
        return program

    def create_purchase(
        self,
        *,
        organization_id: str,
        loyalty_program_id: str | None = None,
        location_id: str,
        external_reference: str,
        gross_amount_cents: int,
        token_discount_cents: int = 0,
        ineligible_amount_cents: int = 0,
        purchased_at: datetime | None = None,
    ) -> Purchase:
        if (
            gross_amount_cents <= 0
            or token_discount_cents < 0
            or ineligible_amount_cents < 0
            or token_discount_cents + ineligible_amount_cents > gross_amount_cents
        ):
            fail(422, "PURCHASE_NOT_ELIGIBLE", "Valores da compra são inválidos.")
        organization = self.db.get(Organization, organization_id)
        location = self.db.get(OrganizationLocation, location_id)
        if organization is None or location is None or location.organization_id != organization_id or not location.active:
            fail(404, "MERCHANT_NOT_FOUND", "Estabelecimento ou unidade não encontrado.")
        selected_program = self.active_program(organization_id, loyalty_program_id)
        existing = self.db.scalar(
            select(Purchase).where(
                Purchase.organization_id == organization_id,
                Purchase.external_reference == external_reference,
            )
        )
        if existing:
            if (
                existing.location_id != location_id
                or existing.loyalty_program_id != selected_program.id
                or existing.gross_amount_cents != gross_amount_cents
                or existing.token_discount_cents != token_discount_cents
                or existing.ineligible_amount_cents != ineligible_amount_cents
            ):
                fail(409, "IDEMPOTENCY_CONFLICT", "A referência externa já foi usada com outros valores.")
            return existing
        purchase = Purchase(
            organization_id=organization_id,
            loyalty_program_id=selected_program.id,
            location_id=location_id,
            external_reference=external_reference,
            gross_amount_cents=gross_amount_cents,
            token_discount_cents=token_discount_cents,
            ineligible_amount_cents=ineligible_amount_cents,
            cash_amount_cents=gross_amount_cents - token_discount_cents,
            eligible_cashback_cents=gross_amount_cents - token_discount_cents - ineligible_amount_cents,
            purchased_at=purchased_at or datetime.now(timezone.utc),
        )
        self.db.add(purchase)
        self.db.flush()
        self.audit(
            action="purchase.created",
            entity_type="purchase",
            entity_id=purchase.id,
            actor_type="merchant",
            actor_id=organization_id,
            after={"gross_amount_cents": gross_amount_cents, "external_reference": external_reference},
        )
        return purchase

    def create_purchase_qr(self, purchase: Purchase, expires_in_seconds: int = 180) -> tuple[PurchaseQRCode, str]:
        if purchase.status not in {"created", "qr_created"}:
            fail(409, "PURCHASE_NOT_ELIGIBLE", "A compra não aceita um novo QR Code.")
        qr = self.db.scalar(select(PurchaseQRCode).where(PurchaseQRCode.purchase_id == purchase.id))
        expires_at = datetime.now(timezone.utc) + timedelta(seconds=max(30, min(expires_in_seconds, 900)))
        if qr is None:
            qr = PurchaseQRCode(
                purchase_id=purchase.id,
                organization_id=purchase.organization_id,
                payload_hash="",
                signature="",
                expires_at=expires_at,
            )
            self.db.add(qr)
            self.db.flush()
        elif qr.used_at is not None:
            fail(409, "QR_ALREADY_USED", "QR Code já utilizado.")
        else:
            qr.nonce = str(uuid4())
            qr.expires_at = expires_at
            qr.status = "active"
        encoded, signature, payload_hash = self._encode(
            {
                "v": 1,
                "typ": "purchase",
                "merchant_id": purchase.organization_id,
                "unit_id": purchase.location_id,
                "purchase_id": purchase.id,
                "amount_cents": purchase.gross_amount_cents,
                "currency": purchase.currency,
                "nonce": qr.nonce,
                "exp": int(expires_at.timestamp()),
            }
        )
        qr.signature = signature
        qr.payload_hash = payload_hash
        purchase.status = "qr_created"
        return qr, f"https://app.ito.com/q/{encoded}.{signature}"

    def scan_purchase_qr(
        self,
        *,
        qr_payload: str,
        customer: Customer,
        idempotency_key: str,
        device_id: str | None = None,
        ip_address: str | None = None,
        user_agent: str | None = None,
    ) -> CashbackTransaction:
        decoded = self._decode(qr_payload)
        if decoded.get("typ") != "purchase":
            fail(422, "QR_INVALID", "QR Code não representa uma compra.")
        qr = self.db.scalar(select(PurchaseQRCode).where(PurchaseQRCode.nonce == str(decoded.get("nonce"))).with_for_update())
        purchase = self.db.get(Purchase, str(decoded.get("purchase_id")))
        if qr is None or purchase is None or qr.purchase_id != purchase.id or qr.payload_hash != decoded["_hash"]:
            fail(422, "QR_INVALID", "QR Code não corresponde a uma compra válida.")
        by_key = self.db.scalar(select(CashbackTransaction).where(CashbackTransaction.idempotency_key == idempotency_key))
        if by_key:
            if by_key.customer_id == customer.id and by_key.purchase_id == purchase.id:
                return by_key
            fail(409, "IDEMPOTENCY_CONFLICT", "A chave de idempotência já foi usada em outra operação.")
        existing = self.db.scalar(select(CashbackTransaction).where(CashbackTransaction.purchase_id == purchase.id))
        if existing:
            if existing.customer_id != customer.id:
                fail(409, "QR_ALREADY_USED", "Esta compra já foi utilizada.")
            return existing
        if qr.used_at is not None or qr.status != "active":
            fail(409, "QR_ALREADY_USED", "QR Code já utilizado.")
        if aware(qr.expires_at) <= datetime.now(timezone.utc):
            qr.status = "expired"
            fail(409, "QR_EXPIRED", "QR Code expirado.")
        if decoded.get("merchant_id") != purchase.organization_id or int(decoded.get("amount_cents", -1)) != purchase.gross_amount_cents:
            fail(422, "QR_INVALID", "Os dados assinados da compra não conferem.")
        program = self.active_program(purchase.organization_id, purchase.loyalty_program_id)
        if purchase.eligible_cashback_cents < program.minimum_purchase_cents:
            fail(409, "PURCHASE_NOT_ELIGIBLE", "Compra abaixo do valor mínimo do programa.")
        token_amount = purchase.eligible_cashback_cents * program.cashback_rate_bps * program.tokens_per_real // 1_000_000
        if token_amount <= 0:
            fail(409, "PURCHASE_NOT_ELIGIBLE", "A compra não gera cashback.")
        settings = get_settings()
        day_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        customer_tokens = int(
            self.db.scalar(
                select(func.coalesce(func.sum(PointsLedger.points_amount), 0)).where(
                    PointsLedger.customer_id == customer.id,
                    PointsLedger.event_type == "earn",
                    PointsLedger.created_at >= day_start,
                )
            )
            or 0
        )
        program_tokens = int(
            self.db.scalar(
                select(func.coalesce(func.sum(PointsLedger.points_amount), 0)).where(
                    PointsLedger.loyalty_program_id == program.id,
                    PointsLedger.event_type == "earn",
                    PointsLedger.created_at >= day_start,
                )
            )
            or 0
        )
        device_scans = 0
        if device_id:
            device_scans = int(
                self.db.scalar(
                    select(func.count(PointsLedger.id)).where(
                        PointsLedger.device_fingerprint == device_id,
                        PointsLedger.event_type == "earn",
                        PointsLedger.created_at >= day_start,
                    )
                )
                or 0
            )
        if customer_tokens + token_amount > settings.daily_customer_token_limit:
            fail(409, "FRAUD_REVIEW_REQUIRED", "Limite diário do consumidor excedido.")
        if program_tokens + token_amount > settings.daily_program_token_limit:
            fail(409, "FRAUD_REVIEW_REQUIRED", "Limite diário do programa excedido.")
        if device_scans >= settings.purchase_scan_device_daily_limit:
            fail(409, "FRAUD_REVIEW_REQUIRED", "Limite diário do dispositivo excedido.")
        last_scan = self.db.scalar(
            select(func.max(PointsLedger.created_at)).where(
                PointsLedger.customer_id == customer.id,
                PointsLedger.event_type == "earn",
            )
        )
        risk_score = 25 if last_scan and (datetime.now(timezone.utc) - aware(last_scan)).total_seconds() < 10 else 0
        risk_level = "MEDIUM" if risk_score else "LOW"
        WalletService(self.db).join_program(customer, program)
        double_entry = LedgerService(self.db)
        asset = double_entry.ensure_program(program)
        before = double_entry.user_balance(program, customer.id)
        operation, created = double_entry.operation(
            operation_type="cashback_issuance",
            idempotency_key=f"cashback:{idempotency_key}",
            request={
                "purchase_id": purchase.id,
                "eligible_amount_cents": purchase.eligible_cashback_cents,
                "cashback_rate_bps": program.cashback_rate_bps,
                "token_amount": token_amount,
            },
            organization_id=purchase.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            external_reference=purchase.external_reference,
        )
        if not created:
            fail(409, "IDEMPOTENCY_CONFLICT", "A operação econômica já existe.")
        user_account = double_entry.user_account(program, customer.id)
        pool_account = double_entry.account(
            asset,
            "program_promotional_pool",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            allow_negative=True,
        )
        double_entry.post(
            operation,
            "cashback_issuance",
            [(pool_account, -token_amount), (user_account, token_amount)],
            description=f"Cashback da compra {purchase.external_reference}",
        )
        expires_at = (
            datetime.now(timezone.utc) + timedelta(days=program.points_expire_days)
            if program.points_expire_days
            else None
        )
        lot = double_entry.issue_lot(
            operation,
            program,
            customer.id,
            token_amount,
            "cashback",
            expires_at=expires_at,
            priority=20,
        )
        ledger = PointsLedger(
            loyalty_program_id=program.id,
            customer_id=customer.id,
            event_type="earn",
            points_amount=token_amount,
            status="confirmed",
            idempotency_key=f"cashback:{idempotency_key}",
            transaction_type="CASHBACK_CREDIT",
            reference_type="purchase",
            reference_id=purchase.id,
            direction="credit",
            balance_before=before,
            balance_after=before + token_amount,
            source_ip=ip_address,
            device_fingerprint=device_id,
        )
        self.db.add(ledger)
        self.db.flush()
        cashback = CashbackTransaction(
            purchase_id=purchase.id,
            customer_id=customer.id,
            organization_id=purchase.organization_id,
            loyalty_program_id=program.id,
            cashback_rate_bps=program.cashback_rate_bps,
            eligible_amount_cents=purchase.eligible_cashback_cents,
            token_amount=token_amount,
            ledger_id=ledger.id,
            operation_id=operation.id,
            credit_lot_id=lot.id,
            idempotency_key=idempotency_key,
            risk_score=risk_score,
            risk_level=risk_level,
        )
        self.db.add(cashback)
        self.db.flush()
        double_entry.sync_wallet_cache(program, customer.id)
        self.db.add(
            OutboxEvent(
                event_type="cashback.created",
                aggregate_type="cashback",
                aggregate_id=cashback.id,
                payload=json.dumps({"cashback_id": cashback.id}),
            )
        )
        purchase.customer_id = customer.id
        purchase.status = "approved"
        qr.status = "used"
        qr.used_at = datetime.now(timezone.utc)
        self.audit(
            action="cashback.created",
            entity_type="cashback",
            entity_id=cashback.id,
            actor_type="customer",
            actor_id=customer.id,
            after={"token_amount": token_amount, "status": cashback.status},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        return cashback

    def redemption_quote(self, *, customer: Customer, organization_id: str, purchase_amount_cents: int, requested_tokens: int) -> dict:
        if purchase_amount_cents <= 0 or requested_tokens <= 0:
            fail(422, "REDEMPTION_LIMIT_EXCEEDED", "Valores de resgate inválidos.")
        program = self.active_program(organization_id)
        available = LedgerService(self.db).user_balance(program, customer.id)
        max_benefit_cents = purchase_amount_cents * program.max_redemption_bps // 10_000
        max_tokens = max_benefit_cents * program.tokens_per_real // 100
        approved = min(requested_tokens, max_tokens, available)
        benefit = approved * 100 // program.tokens_per_real
        return {
            "merchant_id": organization_id,
            "program_id": program.id,
            "available_token_amount": available,
            "max_token_amount": max_tokens,
            "approved_token_amount": approved,
            "benefit_amount_cents": benefit,
            "remaining_cash_amount_cents": purchase_amount_cents - benefit,
            "expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
        }

    def create_redemption(
        self,
        *,
        customer: Customer,
        organization_id: str,
        purchase_amount_cents: int,
        requested_tokens: int,
        idempotency_key: str,
    ) -> TokenRedemption:
        existing = self.db.scalar(select(TokenRedemption).where(TokenRedemption.idempotency_key == idempotency_key))
        if existing:
            if (
                existing.customer_id != customer.id
                or existing.organization_id != organization_id
                or existing.purchase_amount_cents != purchase_amount_cents
                or existing.requested_token_amount != requested_tokens
            ):
                fail(409, "IDEMPOTENCY_CONFLICT", "A chave de idempotência já foi usada com outros valores.")
            return existing
        quote = self.redemption_quote(
            customer=customer,
            organization_id=organization_id,
            purchase_amount_cents=purchase_amount_cents,
            requested_tokens=requested_tokens,
        )
        approved = int(quote["approved_token_amount"])
        if approved <= 0:
            fail(409, "INSUFFICIENT_BALANCE", "Saldo insuficiente para o resgate.")
        program = self.db.get(LoyaltyProgram, quote["program_id"])
        assert program is not None
        double_entry = LedgerService(self.db)
        operation, created = double_entry.operation(
            operation_type="redemption",
            idempotency_key=f"redemption:{idempotency_key}",
            request={
                "customer_id": customer.id,
                "organization_id": organization_id,
                "purchase_amount_cents": purchase_amount_cents,
                "requested_tokens": requested_tokens,
                "approved_tokens": approved,
            },
            organization_id=organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            status="reserved",
        )
        if not created:
            stored = self.db.scalar(select(TokenRedemption).where(TokenRedemption.operation_id == operation.id))
            if stored:
                return stored
            fail(409, "IDEMPOTENCY_CONFLICT", "A operação de resgate já existe.")
        available_account = double_entry.user_account(program, customer.id)
        pending_account = double_entry.user_account(program, customer.id, "user_pending")
        double_entry.post(
            operation,
            "redemption_reservation",
            [(available_account, -approved), (pending_account, approved)],
            complete=False,
        )
        operation.status = "reserved"
        redemption = TokenRedemption(
            customer_id=customer.id,
            organization_id=organization_id,
            loyalty_program_id=quote["program_id"],
            requested_token_amount=requested_tokens,
            approved_token_amount=approved,
            benefit_amount_cents=quote["benefit_amount_cents"],
            purchase_amount_cents=purchase_amount_cents,
            expires_at=quote["expires_at"],
            idempotency_key=idempotency_key,
            operation_id=operation.id,
        )
        self.db.add(redemption)
        self.db.flush()
        double_entry.sync_wallet_cache(program, customer.id)
        self.audit(
            action="redemption.reserved",
            entity_type="redemption",
            entity_id=redemption.id,
            actor_type="customer",
            actor_id=customer.id,
            after={"approved_token_amount": approved, "benefit_amount_cents": redemption.benefit_amount_cents},
        )
        return redemption

    def verify_redemption_qr(self, redemption: TokenRedemption, qr_payload: str) -> None:
        decoded = self._decode(qr_payload)
        if (
            decoded.get("typ") != "redemption"
            or decoded.get("redemption_id") != redemption.id
            or decoded.get("merchant_id") != redemption.organization_id
            or decoded.get("nonce") != redemption.qr_nonce
            or int(decoded.get("token_amount", -1)) != redemption.approved_token_amount
            or int(decoded.get("benefit_amount_cents", -1)) != redemption.benefit_amount_cents
        ):
            fail(422, "QR_INVALID", "QR Code de resgate inválido.")

    def confirm_redemption(self, redemption: TokenRedemption) -> TokenRedemption:
        if redemption.status == "confirmed":
            return redemption
        if redemption.status != "reserved":
            fail(409, "REDEMPTION_INVALID_STATE", "O resgate não pode ser confirmado.")
        if aware(redemption.expires_at) <= datetime.now(timezone.utc):
            self.cancel_redemption(redemption, expired=True)
            fail(409, "QR_EXPIRED", "O resgate expirou.")
        program = self.db.get(LoyaltyProgram, redemption.loyalty_program_id)
        operation = self.db.get(BusinessOperation, redemption.operation_id)
        if program is None or operation is None:
            fail(409, "REDEMPTION_INVALID_STATE", "O resgate não possui operação contábil válida.")
        double_entry = LedgerService(self.db)
        double_entry.consume_lots(operation, program, redemption.customer_id, redemption.approved_token_amount)
        pending_account = double_entry.user_account(program, redemption.customer_id, "user_pending")
        asset = double_entry.ensure_program(program)
        clearing_account = double_entry.account(
            asset,
            "program_redemption_clearing",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
        )
        double_entry.post(
            operation,
            "redemption",
            [(pending_account, -redemption.approved_token_amount), (clearing_account, redemption.approved_token_amount)],
        )
        double_entry.sync_wallet_cache(program, redemption.customer_id)
        self.db.add(
            OutboxEvent(
                event_type="redemption.confirmed",
                aggregate_type="redemption",
                aggregate_id=redemption.id,
                payload=json.dumps({"redemption_id": redemption.id}),
            )
        )
        redemption.status = "pending_blockchain"
        self.audit(
            action="redemption.confirmed_by_merchant",
            entity_type="redemption",
            entity_id=redemption.id,
            actor_type="merchant",
            actor_id=redemption.organization_id,
            after={"status": redemption.status},
        )
        return redemption

    def cancel_redemption(self, redemption: TokenRedemption, *, expired: bool = False) -> TokenRedemption:
        if redemption.status in {"cancelled", "expired"}:
            return redemption
        if redemption.status != "reserved":
            fail(409, "REDEMPTION_INVALID_STATE", "O resgate não pode ser cancelado.")
        program = self.db.get(LoyaltyProgram, redemption.loyalty_program_id)
        operation = self.db.get(BusinessOperation, redemption.operation_id)
        if program is None or operation is None:
            fail(409, "REDEMPTION_INVALID_STATE", "O resgate não possui operação contábil válida.")
        double_entry = LedgerService(self.db)
        double_entry.reverse_operation(operation, idempotency_key=f"redemption-cancel:{redemption.id}")
        double_entry.sync_wallet_cache(program, redemption.customer_id)
        redemption.status = "expired" if expired else "cancelled"
        self.db.add(
            Notification(
                customer_id=redemption.customer_id,
                event_type=f"redemption.{redemption.status}",
                title="Resgate expirado" if expired else "Resgate cancelado",
                body="Os tokens reservados voltaram ao seu saldo.",
            )
        )
        self.audit(
            action=f"redemption.{redemption.status}",
            entity_type="redemption",
            entity_id=redemption.id,
            actor_type="system" if expired else "customer",
            actor_id=None if expired else redemption.customer_id,
            after={"status": redemption.status},
        )
        return redemption

    def reverse_purchase(self, purchase: Purchase) -> Purchase:
        if purchase.status == "reversed":
            return purchase
        cashback = self.db.scalar(select(CashbackTransaction).where(CashbackTransaction.purchase_id == purchase.id))
        if cashback is None or cashback.status != "confirmed":
            fail(409, "PURCHASE_NOT_ELIGIBLE", "A compra não possui cashback confirmado.")
        program = self.db.get(LoyaltyProgram, cashback.loyalty_program_id)
        operation = self.db.get(BusinessOperation, cashback.operation_id)
        if program is None or operation is None:
            fail(409, "PURCHASE_NOT_ELIGIBLE", "A compra não possui operação contábil válida.")
        double_entry = LedgerService(self.db)
        before = double_entry.user_balance(program, cashback.customer_id)
        lot = self.db.get(CreditLot, cashback.credit_lot_id)
        if lot is None or int(lot.remaining_amount) != cashback.token_amount or before < cashback.token_amount:
            existing_case = self.db.scalar(
                select(RecoveryCase).where(RecoveryCase.original_operation_id == operation.id, RecoveryCase.status == "open")
            )
            if existing_case is None:
                self.db.add(
                    RecoveryCase(
                        organization_id=program.organization_id,
                        loyalty_program_id=program.id,
                        customer_id=cashback.customer_id,
                        original_operation_id=operation.id,
                        amount=max(cashback.token_amount - max(before, 0), 0) or cashback.token_amount,
                    )
                )
            purchase.status = "recovery_required"
            cashback.status = "recovery_required"
            self.audit(
                action="purchase.recovery_required",
                entity_type="purchase",
                entity_id=purchase.id,
                actor_type="merchant",
                actor_id=purchase.organization_id,
                after={"status": purchase.status},
            )
            return purchase
        double_entry.reverse_operation(operation, idempotency_key=f"purchase-reversal:{purchase.id}")
        lot.remaining_amount = 0
        lot.status = "reversed"
        double_entry.sync_wallet_cache(program, cashback.customer_id)
        burn_amount = cashback.token_amount
        ledger = PointsLedger(
            loyalty_program_id=cashback.loyalty_program_id,
            customer_id=cashback.customer_id,
            event_type="reversal_debit",
            points_amount=cashback.token_amount,
            status="confirmed",
            idempotency_key=f"purchase-reversal:{purchase.id}",
            transaction_type="REVERSAL_DEBIT",
            reference_type="purchase",
            reference_id=purchase.id,
            direction="debit",
            balance_before=before,
            balance_after=before - cashback.token_amount,
        )
        self.db.add(ledger)
        self.db.add(
            OutboxEvent(
                event_type="purchase.reversed",
                aggregate_type="purchase",
                aggregate_id=purchase.id,
                payload=json.dumps({"purchase_id": purchase.id, "burn_amount": burn_amount}),
            )
        )
        cashback.status = "reversed"
        purchase.status = "reversed"
        self.db.add(
            Notification(
                customer_id=cashback.customer_id,
                event_type="purchase.reversed",
                title="Compra estornada",
                body=f"{cashback.token_amount} tokens foram ajustados no seu saldo.",
            )
        )
        self.audit(
            action="purchase.reversed",
            entity_type="purchase",
            entity_id=purchase.id,
            actor_type="merchant",
            actor_id=purchase.organization_id,
            before={"status": "confirmed", "balance": before},
            after={"status": "reversed", "balance": before - cashback.token_amount},
        )
        return purchase


class OutboxService:
    NOOP_DOMAIN_EVENTS = {"ledger.entry.created", "refund.requested"}

    def __init__(self, db: Session):
        self.db = db
        self.blockchain = BlockchainService(db)

    def process_pending(self, limit: int = 50) -> int:
        now = datetime.now(timezone.utc)
        events = self.db.scalars(
            select(OutboxEvent)
            .where(
                OutboxEvent.status.in_(["pending", "failed"]),
                (OutboxEvent.next_attempt_at.is_(None)) | (OutboxEvent.next_attempt_at <= now),
            )
            .order_by(OutboxEvent.created_at)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        processed = 0
        for event in events:
            event.attempts += 1
            try:
                if event.event_type == "cashback.created":
                    self._cashback(event.aggregate_id)
                elif event.event_type == "program.activate":
                    self._program(event.aggregate_id)
                elif event.event_type == "redemption.confirmed":
                    self._redemption(event.aggregate_id)
                elif event.event_type == "purchase.reversed":
                    self._reversal(event)
                elif event.event_type == "settlement.execute":
                    self._settlement(event.aggregate_id)
                elif event.event_type == "audit.publish":
                    self._audit(event.aggregate_id)
                elif event.event_type not in self.NOOP_DOMAIN_EVENTS:
                    raise RuntimeError(f"Tipo de evento outbox desconhecido: {event.event_type}")
                event.status = "processed"
                event.processed_at = now
                event.last_error = None
                processed += 1
            except Exception as exc:
                event.status = "dead_letter" if event.attempts >= get_settings().outbox_max_attempts else "failed"
                event.last_error = str(exc)[:1000]
                event.next_attempt_at = (
                    None if event.status == "dead_letter" else now + timedelta(seconds=min(300, 2**event.attempts))
                )
        return processed

    def _program(self, program_id: str) -> None:
        program = self.db.get(LoyaltyProgram, program_id)
        if program is None:
            return
        if not program.mint_address:
            self.blockchain.create_mint(program)
        organization = self.db.get(Organization, program.organization_id)
        if organization is None:
            raise RuntimeError("Programa sem empresa.")
        organization_wallet = OrganizationWalletService(self.db).get_or_create_wallet(organization)
        if not program.vault_token_account_address:
            self.blockchain.create_vault(program, organization_wallet.wallet_address)
        program.status = "active"
        asset = LedgerService(self.db).ensure_program(program)
        asset.solana_mint_address = program.mint_address
        asset.status = "active"

    def expire_redemptions(self) -> int:
        now = datetime.now(timezone.utc)
        redemptions = self.db.scalars(
            select(TokenRedemption).where(TokenRedemption.status == "reserved", TokenRedemption.expires_at <= now)
        ).all()
        for redemption in redemptions:
            TransactionService(self.db).cancel_redemption(redemption, expired=True)
        return len(redemptions)

    def _cashback(self, cashback_id: str) -> None:
        cashback = self.db.get(CashbackTransaction, cashback_id)
        if cashback is None or cashback.status == "confirmed":
            return
        program = self.db.get(LoyaltyProgram, cashback.loyalty_program_id)
        ledger = self.db.get(PointsLedger, cashback.ledger_id)
        if program is None or ledger is None or cashback.operation_id is None:
            raise RuntimeError("Cashback sem programa, ledger ou operação contábil.")
        ledger.status = "confirmed"
        cashback.status = "confirmed"
        cashback.confirmed_at = datetime.now(timezone.utc)
        self.db.add(
            Notification(
                customer_id=cashback.customer_id,
                event_type="cashback.confirmed",
                title="Cashback confirmado",
                body=f"Você recebeu {cashback.token_amount} tokens.",
            )
        )

    def _redemption(self, redemption_id: str) -> None:
        redemption = self.db.get(TokenRedemption, redemption_id)
        if redemption is None or redemption.status == "confirmed":
            return
        if redemption.status != "pending_blockchain":
            raise RuntimeError("Resgate em estado inválido.")
        program = self.db.get(LoyaltyProgram, redemption.loyalty_program_id)
        operation = self.db.get(BusinessOperation, redemption.operation_id)
        if program is None or operation is None or operation.status != "completed":
            raise RuntimeError("Resgate sem operação contábil confirmada.")
        current_balance = LedgerService(self.db).user_balance(program, redemption.customer_id)
        ledger = PointsLedger(
            loyalty_program_id=program.id,
            customer_id=redemption.customer_id,
            event_type="redeem",
            points_amount=redemption.approved_token_amount,
            status="confirmed",
            idempotency_key=f"token-redemption:{redemption.id}",
            transaction_type="REDEMPTION_DEBIT",
            reference_type="redemption",
            reference_id=redemption.id,
            direction="debit",
            balance_before=current_balance + redemption.approved_token_amount,
            balance_after=current_balance,
        )
        self.db.add(ledger)
        self.db.flush()
        redemption.ledger_id = ledger.id
        redemption.status = "confirmed"
        redemption.confirmed_at = datetime.now(timezone.utc)
        self.db.add(
            Notification(
                customer_id=redemption.customer_id,
                event_type="redemption.confirmed",
                title="Tokens utilizados",
                body=f"{redemption.approved_token_amount} tokens foram usados com sucesso.",
            )
        )

    def _reversal(self, event: OutboxEvent) -> None:
        payload = json.loads(event.payload)
        purchase = self.db.get(Purchase, payload["purchase_id"])
        cashback = self.db.scalar(select(CashbackTransaction).where(CashbackTransaction.purchase_id == payload["purchase_id"]))
        burn_amount = int(payload.get("burn_amount") or 0)
        if purchase is None or cashback is None or not burn_amount:
            return
        operation = self.db.get(BusinessOperation, cashback.operation_id)
        if operation is None or operation.status != "reversed":
            raise RuntimeError("Estorno sem operação contábil revertida.")

    def _settlement(self, batch_id: str) -> None:
        batch = self.db.get(SettlementBatch, batch_id)
        if batch is None or batch.status == "settled":
            return
        program = self.db.get(LoyaltyProgram, batch.loyalty_program_id)
        intent = self.db.get(SolanaTransactionIntent, batch.solana_intent_id)
        if program is None or intent is None:
            raise RuntimeError("Liquidação sem programa ou intent.")
        intent.attempt_count += 1
        intent.status = "submitted"
        intent.submitted_at = datetime.now(timezone.utc)
        try:
            delta = int(batch.net_supply_delta)
            if delta:
                self._reserve_fee_budget(intent)
                tx = self.blockchain.settle_program(program, delta, intent.idempotency_key)
                self.db.flush()
                intent.signature = tx.signature
            else:
                intent.signature = f"noop:{batch.id}"
            intent.status = "confirmed"
            intent.confirmed_at = datetime.now(timezone.utc)
            intent.finalized_at = intent.confirmed_at
            batch.status = "settled"
            batch.settled_at = intent.confirmed_at
        except Exception as exc:
            intent.status = "failed_retryable"
            intent.last_error = str(exc)[:1000]
            raise

    def _audit(self, batch_id: str) -> None:
        batch = self.db.get(AuditBatch, batch_id)
        if batch is None or batch.status == "published":
            return
        key = f"audit:{batch.id}"
        intent = self.db.scalar(select(SolanaTransactionIntent).where(SolanaTransactionIntent.idempotency_key == key))
        if intent is None:
            intent = SolanaTransactionIntent(
                loyalty_program_id=batch.loyalty_program_id,
                intent_type="publish_audit_root",
                idempotency_key=key,
                payload=json.dumps({"batch_id": batch.id, "merkle_root": batch.merkle_root}),
            )
            self.db.add(intent)
            self.db.flush()
        intent.attempt_count += 1
        intent.status = "submitted"
        intent.submitted_at = datetime.now(timezone.utc)
        try:
            self._reserve_fee_budget(intent)
            tx = self.blockchain.publish_audit_root(batch.merkle_root, key)
            self.db.flush()
            intent.signature = tx.signature
            intent.status = "confirmed"
            intent.confirmed_at = datetime.now(timezone.utc)
            intent.finalized_at = intent.confirmed_at
            batch.solana_signature = tx.signature
            batch.status = "published"
            batch.published_at = intent.confirmed_at
        except Exception as exc:
            intent.status = "failed_retryable"
            intent.last_error = str(exc)[:1000]
            raise

    def _reserve_fee_budget(self, intent: SolanaTransactionIntent) -> None:
        settings = get_settings()
        if self.db.bind is not None and self.db.bind.dialect.name == "postgresql":
            self.db.execute(text("SELECT pg_advisory_xact_lock(48073119)"))
        start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        spent = int(
            self.db.scalar(
                select(func.coalesce(func.sum(SolanaTransactionIntent.fee_lamports), 0)).where(
                    SolanaTransactionIntent.id != intent.id,
                    SolanaTransactionIntent.created_at >= start,
                    SolanaTransactionIntent.fee_lamports > 0,
                )
            )
            or 0
        )
        estimated = settings.solana_estimated_fee_lamports
        if spent + estimated > settings.fee_payer_daily_lamports_limit:
            raise RuntimeError("Limite diÃ¡rio do fee payer excedido.")
        if self.blockchain.fee_payer_balance() < settings.fee_payer_minimum_balance_lamports:
            raise RuntimeError("Saldo do fee payer abaixo do mÃ­nimo operacional.")
        intent.fee_lamports = estimated
