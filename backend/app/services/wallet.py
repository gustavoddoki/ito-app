from datetime import datetime, timezone
from uuid import uuid4
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Campaign,
    Customer,
    CustomerWallet,
    LoyaltyProgram,
    Organization,
    Reward,
    WalletBalance,
    WalletProgramMembership,
)
from app.core.config import get_settings
from app.services.custody import CustodyService
from app.services.blockchain import BlockchainService
from app.services.ledger import LedgerService


class WalletService:
    def __init__(self, db: Session):
        self.db = db
        self.blockchain = BlockchainService(db)

    @staticmethod
    def loyalty_level(balance: int) -> dict:
        if balance >= 500:
            return {"name": "Diamante", "next_level": None, "points_to_next": 0}
        if balance >= 200:
            return {"name": "Ouro", "next_level": "Diamante", "points_to_next": 500 - balance}
        if balance >= 80:
            return {"name": "Prata", "next_level": "Ouro", "points_to_next": 200 - balance}
        return {"name": "Bronze", "next_level": "Prata", "points_to_next": max(80 - balance, 0)}

    def get_or_create_customer(self, *, email: str | None, phone: str | None, name: str | None = None) -> Customer:
        if not email and not phone:
            raise ValueError("Informe e-mail ou telefone.")
        stmt = select(Customer)
        if email:
            customer = self.db.scalar(stmt.where(Customer.email == email))
            if customer:
                return customer
        if phone:
            customer = self.db.scalar(stmt.where(Customer.phone == phone))
            if customer:
                return customer
        customer = Customer(email=email, phone=phone, name=name)
        self.db.add(customer)
        self.db.flush()
        self.get_or_create_wallet(customer)
        return customer

    def get_or_create_wallet(self, customer: Customer) -> CustomerWallet:
        wallet = self.db.scalar(select(CustomerWallet).where(CustomerWallet.customer_id == customer.id))
        if wallet:
            if get_settings().blockchain_mode.lower() == "solana" and wallet.wallet_address.startswith("wallet-"):
                custody_wallet = CustodyService().create_wallet(customer.id)
                wallet.wallet_address = custody_wallet.wallet_address
                wallet.provider = custody_wallet.provider
                wallet.custody_type = custody_wallet.custody_type
                wallet.custody_key_ref = custody_wallet.custody_key_ref
                wallet.custody_status = custody_wallet.custody_status
                self.db.flush()
            return wallet
        custody_wallet = CustodyService().create_wallet(customer.id)
        wallet = CustomerWallet(
            customer_id=customer.id,
            wallet_address=custody_wallet.wallet_address,
            provider=custody_wallet.provider,
            custody_type=custody_wallet.custody_type,
            custody_key_ref=custody_wallet.custody_key_ref,
            custody_status=custody_wallet.custody_status,
        )
        self.db.add(wallet)
        self.db.flush()
        return wallet

    def join_program(self, customer: Customer, program: LoyaltyProgram) -> WalletProgramMembership:
        wallet = self.get_or_create_wallet(customer)
        membership = self.db.scalar(
            select(WalletProgramMembership).where(
                WalletProgramMembership.customer_id == customer.id,
                WalletProgramMembership.loyalty_program_id == program.id,
            )
        )
        if membership:
            return membership
        membership = WalletProgramMembership(
            customer_id=customer.id,
            loyalty_program_id=program.id,
            customer_wallet_id=wallet.id,
            last_activity_at=datetime.now(timezone.utc),
        )
        balance = WalletBalance(
            customer_id=customer.id,
            loyalty_program_id=program.id,
            mint_address=program.mint_address,
            wallet_address=wallet.wallet_address,
            token_account_address=None,
            balance=0,
            last_synced_at=None,
        )
        self.db.add_all([membership, balance])
        self.db.flush()
        return membership

    def add_balance(self, customer: Customer, program: LoyaltyProgram, amount: int, signature: str | None = None) -> WalletBalance:
        self.join_program(customer, program)
        balance = self.db.scalar(
            select(WalletBalance).where(
                WalletBalance.customer_id == customer.id,
                WalletBalance.loyalty_program_id == program.id,
            )
        )
        ledger = LedgerService(self.db)
        asset = ledger.ensure_program(program)
        operation, created = ledger.operation(
            operation_type="manual_adjustment",
            idempotency_key=f"wallet-adjustment:{signature or uuid4()}",
            request={"amount": amount, "signature": signature},
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer.id,
        )
        if created:
            user = ledger.user_account(program, customer.id)
            pool = ledger.account(
                asset,
                "program_promotional_pool",
                organization_id=program.organization_id,
                loyalty_program_id=program.id,
                allow_negative=True,
            )
            ledger.post(operation, "manual_adjustment", [(pool, -amount), (user, amount)])
            ledger.issue_lot(operation, program, customer.id, amount, "adjustment")
        ledger.sync_wallet_cache(program, customer.id)
        assert balance is not None
        balance.last_onchain_signature = signature
        balance.last_synced_at = datetime.now(timezone.utc)
        return balance

    def activate_onchain(self, customer: Customer, program: LoyaltyProgram) -> WalletBalance:
        self.join_program(customer, program)
        balance = self.db.scalar(
            select(WalletBalance).where(
                WalletBalance.customer_id == customer.id,
                WalletBalance.loyalty_program_id == program.id,
            )
        )
        assert balance is not None
        if balance.token_account_address:
            return balance
        token_account, tx = self.blockchain.create_token_account(
            program_id=program.id,
            customer_id=customer.id,
            wallet_address=balance.wallet_address,
            mint_address=program.mint_address,
        )
        balance.token_account_address = token_account
        balance.last_onchain_signature = tx.signature
        balance.last_synced_at = datetime.now(timezone.utc)
        return balance

    def wallet_summary(self, customer: Customer) -> dict:
        rows = self.db.execute(
            select(WalletBalance, LoyaltyProgram, Organization)
            .join(LoyaltyProgram, WalletBalance.loyalty_program_id == LoyaltyProgram.id)
            .join(Organization, LoyaltyProgram.organization_id == Organization.id)
            .where(WalletBalance.customer_id == customer.id)
        ).all()
        programs = []
        for balance, program, organization in rows:
            rewards = self.db.scalars(
                select(Reward).where(Reward.loyalty_program_id == program.id, Reward.active.is_(True))
            ).all()
            campaigns = self.db.scalars(
                select(Campaign).where(Campaign.loyalty_program_id == program.id, Campaign.active.is_(True))
            ).all()
            programs.append(
                {
                    "program_id": program.id,
                    "organization_id": organization.id,
                    "organization_name": organization.name,
                    "category": organization.category,
                    "points_name": program.points_name,
                    "balance": balance.balance,
                    "level": self.loyalty_level(balance.balance),
                    "token_account_address": balance.token_account_address,
                    "rewards": [
                        {"id": r.id, "title": r.title, "points_cost": r.points_cost, "active": r.active}
                        for r in rewards
                    ],
                    "campaigns": [
                        {"id": c.id, "name": c.name, "campaign_type": c.campaign_type, "points_reward": c.points_reward}
                        for c in campaigns
                    ],
                }
            )
        return {"customer_id": customer.id, "name": customer.name, "programs": programs}
