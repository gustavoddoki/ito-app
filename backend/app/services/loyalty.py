from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Customer, LoyaltyProgram, PointsLedger, QRCode, Reward
from app.services.economy import EconomyService
from app.services.redemption import RedemptionService
from app.services.wallet import WalletService


def as_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class LoyaltyService:
    def __init__(self, db: Session):
        self.db = db
        self.wallets = WalletService(db)

    def create_earn_qr(
        self,
        *,
        program: LoyaltyProgram,
        organization_id: str,
        location_id: str | None,
        points_amount: int,
        max_uses: int = 1,
        expires_in_minutes: int = 15,
    ) -> QRCode:
        qr = QRCode(
            loyalty_program_id=program.id,
            organization_id=organization_id,
            location_id=location_id,
            qr_type="earn",
            points_amount=points_amount,
            max_uses=max_uses,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes),
        )
        self.db.add(qr)
        self.db.flush()
        return qr

    def create_redeem_qr(
        self,
        *,
        program: LoyaltyProgram,
        reward: Reward,
        location_id: str | None,
        max_uses: int = 1,
        expires_in_minutes: int = 15,
    ) -> QRCode:
        qr = QRCode(
            loyalty_program_id=program.id,
            organization_id=program.organization_id,
            location_id=location_id,
            reward_id=reward.id,
            qr_type="redeem",
            points_amount=reward.points_cost,
            max_uses=max_uses,
            expires_at=datetime.now(timezone.utc) + timedelta(minutes=expires_in_minutes),
        )
        self.db.add(qr)
        self.db.flush()
        return qr

    def get_valid_qr(self, nonce: str) -> QRCode:
        qr = self.db.scalar(select(QRCode).where(QRCode.nonce == nonce))
        if qr is None:
            raise HTTPException(status_code=404, detail="QR Code nao encontrado.")
        if not qr.active:
            raise HTTPException(status_code=409, detail="QR Code inativo.")
        if as_aware(qr.expires_at) < datetime.now(timezone.utc):
            raise HTTPException(status_code=409, detail="QR Code expirado.")
        if qr.used_count >= qr.max_uses:
            raise HTTPException(status_code=409, detail="QR Code ja utilizado.")
        return qr

    def earn_by_qr(
        self,
        *,
        nonce: str,
        customer: Customer,
        idempotency_key: str | None = None,
        source_ip: str | None = None,
        device_fingerprint: str | None = None,
    ) -> dict:
        qr = self.get_valid_qr(nonce)
        if qr.qr_type != "earn":
            raise HTTPException(status_code=422, detail="QR Code nao e de ganho.")

        key = idempotency_key or f"qr:{qr.nonce}:customer:{customer.id}"
        existing = self.db.scalar(select(PointsLedger).where(PointsLedger.idempotency_key == key))
        if existing:
            return {"ledger_id": existing.id, "status": existing.status, "idempotent": True}

        program = self.db.get(LoyaltyProgram, qr.loyalty_program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Programa nao encontrado.")
        self.enforce_daily_limits(program_id=program.id, customer_id=customer.id, points_amount=qr.points_amount)

        self.wallets.join_program(customer, program)
        operation = EconomyService(self.db).issue_credit(
            program=program,
            customer=customer,
            amount=qr.points_amount,
            lot_type="promotional",
            external_reference=qr.nonce,
            idempotency_key=key,
            expires_at=qr.expires_at,
        )
        ledger = PointsLedger(
            loyalty_program_id=program.id,
            customer_id=customer.id,
            event_type="earn",
            points_amount=qr.points_amount,
            status="confirmed",
            idempotency_key=key,
            transaction_type="PROMOTIONAL_BONUS",
            reference_type="qr_code",
            reference_id=qr.id,
            direction="credit",
            source_ip=source_ip,
            device_fingerprint=device_fingerprint,
        )
        qr.used_count += 1
        self.db.add(ledger)
        self.db.flush()
        return {
            "ledger_id": ledger.id,
            "points_amount": qr.points_amount,
            "operation_id": operation.id,
            "transaction_signature": None,
            "status": "confirmed",
            "idempotent": False,
        }

    def redeem_by_qr(
        self,
        *,
        nonce: str,
        customer: Customer,
        idempotency_key: str | None = None,
        source_ip: str | None = None,
        device_fingerprint: str | None = None,
    ) -> dict:
        qr = self.get_valid_qr(nonce)
        if qr.qr_type != "redeem":
            raise HTTPException(status_code=422, detail="QR Code nao e de resgate.")
        if qr.reward_id is None:
            raise HTTPException(status_code=422, detail="QR Code sem recompensa vinculada.")
        reward = self.db.get(Reward, qr.reward_id)
        if reward is None:
            raise HTTPException(status_code=404, detail="Recompensa nao encontrada.")

        key = idempotency_key or f"qr-redeem:{qr.nonce}:customer:{customer.id}"
        redemption = RedemptionService(self.db).redeem(
            reward=reward,
            customer=customer,
            idempotency_key=key,
            source_ip=source_ip,
            device_fingerprint=device_fingerprint,
        )
        qr.used_count += 1
        return {
            "redemption_id": redemption.id,
            "reward_id": reward.id,
            "points_amount": reward.points_cost,
            "status": redemption.status,
            "idempotent": False,
        }

    def scan_qr(
        self,
        *,
        nonce: str,
        customer: Customer,
        idempotency_key: str | None = None,
        source_ip: str | None = None,
        device_fingerprint: str | None = None,
    ) -> dict:
        qr = self.db.scalar(select(QRCode).where(QRCode.nonce == nonce))
        if qr is None:
            raise HTTPException(status_code=404, detail="QR Code nao encontrado.")
        if qr.qr_type == "redeem":
            return self.redeem_by_qr(
                nonce=nonce,
                customer=customer,
                idempotency_key=idempotency_key,
                source_ip=source_ip,
                device_fingerprint=device_fingerprint,
            )
        return self.earn_by_qr(
            nonce=nonce,
            customer=customer,
            idempotency_key=idempotency_key,
            source_ip=source_ip,
            device_fingerprint=device_fingerprint,
        )

    def enforce_daily_limits(self, *, program_id: str, customer_id: str, points_amount: int) -> None:
        settings = get_settings()
        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        customer_total = self.db.scalar(
            select(func.coalesce(func.sum(PointsLedger.points_amount), 0)).where(
                PointsLedger.loyalty_program_id == program_id,
                PointsLedger.customer_id == customer_id,
                PointsLedger.event_type == "earn",
                PointsLedger.created_at >= today,
            )
        )
        if int(customer_total or 0) + points_amount > settings.daily_customer_points_limit:
            raise HTTPException(status_code=409, detail="Limite diario de pontos do cliente excedido.")

        program_total = self.db.scalar(
            select(func.coalesce(func.sum(PointsLedger.points_amount), 0)).where(
                PointsLedger.loyalty_program_id == program_id,
                PointsLedger.event_type == "earn",
                PointsLedger.created_at >= today,
            )
        )
        if int(program_total or 0) + points_amount > settings.daily_program_points_limit:
            raise HTTPException(status_code=409, detail="Limite diario de pontos do programa excedido.")

    def program_metrics(self, program_id: str) -> dict:
        emitted = self.db.scalar(
            select(func.coalesce(func.sum(PointsLedger.points_amount), 0)).where(
                PointsLedger.loyalty_program_id == program_id,
                PointsLedger.event_type == "earn",
            )
        )
        redeemed = self.db.scalar(
            select(func.coalesce(func.sum(PointsLedger.points_amount), 0)).where(
                PointsLedger.loyalty_program_id == program_id,
                PointsLedger.event_type == "redeem",
            )
        )
        customers = self.db.scalar(
            select(func.count(func.distinct(PointsLedger.customer_id))).where(PointsLedger.loyalty_program_id == program_id)
        )
        return {"points_emitted": int(emitted or 0), "points_redeemed": int(redeemed or 0), "active_customers": int(customers or 0)}
