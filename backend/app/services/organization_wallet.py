from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Organization, OrganizationWallet
from app.services.custody import CustodyService


class OrganizationWalletService:
    def __init__(self, db: Session):
        self.db = db

    def get_or_create_wallet(self, organization: Organization) -> OrganizationWallet:
        wallet = self.db.scalar(select(OrganizationWallet).where(OrganizationWallet.organization_id == organization.id))
        if wallet:
            if get_settings().blockchain_mode.lower() == "solana" and wallet.wallet_address.startswith("wallet-"):
                custody_wallet = CustodyService().create_organization_wallet(organization.id)
                wallet.wallet_address = custody_wallet.wallet_address
                wallet.provider = custody_wallet.provider
                wallet.custody_type = custody_wallet.custody_type
                wallet.custody_key_ref = custody_wallet.custody_key_ref
                wallet.custody_status = custody_wallet.custody_status
                self.db.flush()
            return wallet

        custody_wallet = CustodyService().create_organization_wallet(organization.id)
        wallet = OrganizationWallet(
            organization_id=organization.id,
            wallet_address=custody_wallet.wallet_address,
            provider=custody_wallet.provider,
            custody_type=custody_wallet.custody_type,
            custody_key_ref=custody_wallet.custody_key_ref,
            custody_status=custody_wallet.custody_status,
        )
        self.db.add(wallet)
        self.db.flush()
        return wallet
