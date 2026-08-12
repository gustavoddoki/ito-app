from dataclasses import dataclass
import json
from pathlib import Path
from uuid import uuid4

from app.core.config import get_settings
from app.services.solana_bridge import SolanaBridge


@dataclass(frozen=True)
class CustodyWallet:
    wallet_address: str
    provider: str
    custody_type: str
    custody_key_ref: str
    custody_status: str = "active"


class CustodyService:
    """Creates invisible wallet records without storing private keys.

    The local MVP uses simulated addresses. Production custody should replace
    the key reference with a KMS, Turnkey, Privy, Dynamic, or equivalent key id.
    """

    def create_wallet(self, customer_id: str) -> CustodyWallet:
        return self.create_subject_wallet(subject_id=customer_id, subject_type="customer")

    def create_organization_wallet(self, organization_id: str) -> CustodyWallet:
        return self.create_subject_wallet(subject_id=organization_id, subject_type="organization")

    def create_subject_wallet(self, *, subject_id: str, subject_type: str) -> CustodyWallet:
        settings = get_settings()
        if settings.blockchain_mode.lower() == "solana":
            return self._create_local_solana_wallet(subject_id=subject_id, subject_type=subject_type)
        return self._create_external_ref(subject_id=subject_id, subject_type=subject_type, provider="simulated")

    @staticmethod
    def _create_local_solana_wallet(*, subject_id: str, subject_type: str) -> CustodyWallet:
        wallet = SolanaBridge().call("create_wallet", include_config=False)
        key_dir = Path(__file__).resolve().parents[2] / ".keys"
        key_dir.mkdir(parents=True, exist_ok=True)
        key_filename = f"{subject_type}-{subject_id}-{uuid4().hex}.keypair.json"
        key_path = key_dir / key_filename
        key_path.write_text(f"{json.dumps(wallet['keypair'])}\n", encoding="utf-8")
        return CustodyWallet(
            wallet_address=wallet["walletAddress"],
            provider="local-devnet",
            custody_type="custodial",
            custody_key_ref=f"local-file:backend/.keys/{key_filename}",
        )

    @staticmethod
    def _create_external_ref(*, subject_id: str, subject_type: str, provider: str) -> CustodyWallet:
        suffix = uuid4().hex
        return CustodyWallet(
            wallet_address=f"wallet-{suffix}",
            provider=provider,
            custody_type="custodial",
            custody_key_ref=f"{provider}:{subject_type}:{subject_id}:key:{suffix}",
        )
