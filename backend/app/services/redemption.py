from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Customer, LoyaltyProgram, OutboxEvent, PointsLedger, Redemption, Reward
import json
from app.services.ledger import LedgerService
from app.services.wallet import WalletService


class RedemptionService:
    def __init__(self, db: Session):
        self.db = db
        self.wallets = WalletService(db)

    def redeem(
        self,
        *,
        reward: Reward,
        customer: Customer,
        idempotency_key: str | None = None,
        source_ip: str | None = None,
        device_fingerprint: str | None = None,
    ) -> Redemption:
        key = idempotency_key or f"redeem:{reward.id}:customer:{customer.id}"
        existing_ledger = self.db.scalar(select(PointsLedger).where(PointsLedger.idempotency_key == key))
        if existing_ledger:
            redemption = self.db.scalar(
                select(Redemption).where(
                    Redemption.customer_id == customer.id,
                    Redemption.reward_id == reward.id,
                    Redemption.onchain_transaction_id == existing_ledger.related_transaction_id,
                )
            )
            if redemption:
                return redemption

        program = self.db.get(LoyaltyProgram, reward.loyalty_program_id)
        if program is None:
            raise HTTPException(status_code=404, detail="Programa não encontrado.")
        double_entry = LedgerService(self.db)
        if double_entry.user_balance(program, customer.id) < reward.points_cost:
            raise HTTPException(status_code=409, detail="Saldo insuficiente para resgatar esta recompensa.")
        if reward.stock_quantity is not None and reward.stock_quantity <= 0:
            raise HTTPException(status_code=409, detail="Recompensa sem estoque.")

        operation, created = double_entry.operation(
            operation_type="redemption",
            idempotency_key=key,
            request={"reward_id": reward.id, "points_cost": reward.points_cost},
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
            external_reference=reward.id,
        )
        if not created:
            redemption = self.db.scalar(
                select(Redemption).where(Redemption.customer_id == customer.id, Redemption.reward_id == reward.id)
            )
            if redemption:
                return redemption
        double_entry.consume_lots(operation, program, customer.id, reward.points_cost)
        user = double_entry.user_account(program, customer.id)
        clearing = double_entry.account(
            double_entry.ensure_program(program),
            "program_redemption_clearing",
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
        )
        before = double_entry.balance(user)
        double_entry.post(operation, "redemption", [(user, -reward.points_cost), (clearing, reward.points_cost)])
        redemption = Redemption(
            reward_id=reward.id,
            customer_id=customer.id,
            loyalty_program_id=program.id,
            points_cost=reward.points_cost,
            status="confirmed",
        )
        ledger = PointsLedger(
            loyalty_program_id=program.id,
            customer_id=customer.id,
            event_type="redeem",
            points_amount=reward.points_cost,
            status="confirmed",
            idempotency_key=key,
            source_ip=source_ip,
            device_fingerprint=device_fingerprint,
            transaction_type="REDEMPTION_DEBIT",
            direction="debit",
            balance_before=before,
            balance_after=before - reward.points_cost,
        )
        double_entry.sync_wallet_cache(program, customer.id)
        if reward.stock_quantity is not None:
            reward.stock_quantity -= 1
        self.db.add_all([redemption, ledger])
        self.db.add(
            OutboxEvent(
                event_type="ledger.entry.created",
                aggregate_type="business_operation",
                aggregate_id=operation.id,
                payload=json.dumps({"operation_id": operation.id}),
            )
        )
        self.db.flush()
        return redemption
