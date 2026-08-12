import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import CustomerWallet, LoyaltyProgram, OnchainTransaction, OrganizationWallet
from app.services.solana_bridge import SolanaBridge, SolanaBridgeError


class BlockchainConfigurationError(RuntimeError):
    pass


@dataclass(frozen=True)
class BlockchainResult:
    mint_address: str | None
    signature: str
    status: str
    raw_payload: dict


class SimulatedSolanaProvider:
    mode = "simulated"

    def create_mint(self, program: LoyaltyProgram) -> BlockchainResult:
        mint_address = f"devnet-mint-{program.token_symbol.lower()}-{uuid4().hex[:16]}"
        return BlockchainResult(
            mint_address=mint_address,
            signature=f"sig-create-mint-{uuid4().hex}",
            status="confirmed",
            raw_payload={"mode": self.mode, "cluster": "devnet", "token_symbol": program.token_symbol, "token_standard": "Token-2022"},
        )

    def mint_points(self, *, amount: int, mint_address: str | None, token_account_address: str | None) -> BlockchainResult:
        return BlockchainResult(
            mint_address=None,
            signature=f"sig-mint-{uuid4().hex}",
            status="confirmed",
            raw_payload={"mode": self.mode, "amount": amount, "mint_address": mint_address, "token_account_address": token_account_address},
        )

    def burn_points(
        self,
        *,
        amount: int,
        mint_address: str | None,
        token_account_address: str | None,
        owner_keypair: list[int] | None = None,
    ) -> BlockchainResult:
        return BlockchainResult(
            mint_address=None,
            signature=f"sig-burn-{uuid4().hex}",
            status="confirmed",
            raw_payload={"mode": self.mode, "amount": amount, "mint_address": mint_address, "token_account_address": token_account_address},
        )

    def create_token_account(self, *, wallet_address: str, mint_address: str | None) -> BlockchainResult:
        token_account = f"ata-{uuid4().hex[:16]}"
        return BlockchainResult(
            mint_address=token_account,
            signature=f"sig-create-token-account-{uuid4().hex}",
            status="confirmed",
            raw_payload={"mode": self.mode, "wallet_address": wallet_address, "mint_address": mint_address, "token_account": token_account},
        )

    def publish_audit_root(self, audit_root: str) -> BlockchainResult:
        return BlockchainResult(
            mint_address=None,
            signature=f"sig-audit-{audit_root[:16]}-{uuid4().hex}",
            status="confirmed",
            raw_payload={"mode": self.mode, "audit_root": audit_root},
        )

    @staticmethod
    def fee_payer_balance() -> int:
        return 1_000_000_000


class SolanaProvider:
    mode = "solana"

    def __init__(self) -> None:
        settings = get_settings()
        self.cluster = settings.solana_cluster
        self.rpc_url = self._resolve_rpc_url(settings.solana_cluster, settings.helius_rpc_url, settings.helius_api_key)
        self.fee_payer_keypair = settings.solana_fee_payer_keypair
        if not self.rpc_url:
            raise BlockchainConfigurationError("Configure HELIUS_RPC_URL ou HELIUS_API_KEY para usar BLOCKCHAIN_MODE=solana.")
        if not self.fee_payer_keypair:
            raise BlockchainConfigurationError("Configure SOLANA_FEE_PAYER_KEYPAIR para usar BLOCKCHAIN_MODE=solana.")
        self.bridge = SolanaBridge()

    @staticmethod
    def _default_rpc_url(cluster: str, api_key: str | None) -> str | None:
        if not api_key:
            return None
        if cluster == "mainnet":
            return f"https://mainnet.helius-rpc.com/?api-key={api_key}"
        if cluster == "devnet":
            return f"https://devnet.helius-rpc.com/?api-key={api_key}"
        return None

    @classmethod
    def _resolve_rpc_url(cls, cluster: str, rpc_url: str | None, api_key: str | None) -> str | None:
        if not rpc_url:
            return cls._default_rpc_url(cluster, api_key)
        if "api-key=" in rpc_url or not api_key:
            return rpc_url
        separator = "&" if "?" in rpc_url else "?"
        return f"{rpc_url.rstrip('/')}{separator}api-key={api_key}"

    @staticmethod
    def _load_local_keypair_ref(custody_key_ref: str | None) -> list[int] | None:
        if not custody_key_ref or not custody_key_ref.startswith("local-file:"):
            return None
        path = Path(custody_key_ref.removeprefix("local-file:"))
        if not path.is_absolute():
            path = Path(__file__).resolve().parents[3] / path
        try:
            return [int(value) for value in json.loads(path.read_text(encoding="utf-8"))]
        except Exception as exc:
            raise BlockchainConfigurationError("Nao foi possivel carregar a chave custodial local do cliente.") from exc

    def create_mint(self, program: LoyaltyProgram) -> BlockchainResult:
        try:
            result = self.bridge.call("create_mint", {"tokenSymbol": program.token_symbol})
        except SolanaBridgeError as exc:
            raise BlockchainConfigurationError(str(exc)) from exc
        mint_address = result["mintAddress"]
        return BlockchainResult(
            mint_address=mint_address,
            signature=result.get("signature") or f"create-mint:{mint_address}",
            status="confirmed",
            raw_payload={"mode": self.mode, "cluster": self.cluster, "mint_address": mint_address, "token_symbol": program.token_symbol, "token_standard": "Token-2022"},
        )

    def create_token_account(self, *, wallet_address: str, mint_address: str | None) -> BlockchainResult:
        if not mint_address:
            raise BlockchainConfigurationError("Mint address obrigatorio para criar token account.")
        try:
            result = self.bridge.call("create_token_account", {"walletAddress": wallet_address, "mintAddress": mint_address})
        except SolanaBridgeError as exc:
            raise BlockchainConfigurationError(str(exc)) from exc
        token_account = result["tokenAccountAddress"]
        return BlockchainResult(
            mint_address=token_account,
            signature=result.get("signature") or f"create-token-account:{token_account}",
            status="confirmed",
            raw_payload={"mode": self.mode, "cluster": self.cluster, "wallet_address": wallet_address, "mint_address": mint_address, "token_account": token_account},
        )

    def mint_points(self, *, amount: int, mint_address: str | None, token_account_address: str | None) -> BlockchainResult:
        if not mint_address or not token_account_address:
            raise BlockchainConfigurationError("Mint real requer mint_address e token_account_address.")
        try:
            result = self.bridge.call(
                "mint_points",
                {"amount": amount, "mintAddress": mint_address, "tokenAccountAddress": token_account_address},
            )
        except SolanaBridgeError as exc:
            raise BlockchainConfigurationError(str(exc)) from exc
        return BlockchainResult(
            mint_address=None,
            signature=result["signature"],
            status="confirmed",
            raw_payload={
                "mode": self.mode,
                "cluster": self.cluster,
                "amount": amount,
                "mint_address": mint_address,
                "token_account_address": token_account_address,
                "token_balance": result.get("tokenBalance"),
            },
        )

    def burn_points(
        self,
        *,
        amount: int,
        mint_address: str | None,
        token_account_address: str | None,
        owner_keypair: list[int] | None = None,
    ) -> BlockchainResult:
        if not mint_address or not token_account_address:
            raise BlockchainConfigurationError("Burn real requer mint_address e token_account_address.")
        if not owner_keypair:
            raise BlockchainConfigurationError("Burn real requer chave custodial do owner da token account.")
        try:
            result = self.bridge.call(
                "burn_points",
                {
                    "amount": amount,
                    "mintAddress": mint_address,
                    "tokenAccountAddress": token_account_address,
                    "ownerKeypair": owner_keypair,
                },
            )
        except SolanaBridgeError as exc:
            raise BlockchainConfigurationError(str(exc)) from exc
        return BlockchainResult(
            mint_address=None,
            signature=result["signature"],
            status="confirmed",
            raw_payload={
                "mode": self.mode,
                "cluster": self.cluster,
                "amount": amount,
                "mint_address": mint_address,
                "token_account_address": token_account_address,
                "token_balance": result.get("tokenBalance"),
            },
        )

    def publish_audit_root(self, audit_root: str) -> BlockchainResult:
        try:
            result = self.bridge.call("publish_audit_root", {"auditRoot": audit_root})
        except SolanaBridgeError as exc:
            raise BlockchainConfigurationError(str(exc)) from exc
        return BlockchainResult(
            mint_address=None,
            signature=result["signature"],
            status="confirmed",
            raw_payload={"mode": self.mode, "cluster": self.cluster, "audit_root": audit_root},
        )

    def fee_payer_balance(self) -> int:
        try:
            return int(self.bridge.call("get_balance", {}).get("lamports") or 0)
        except SolanaBridgeError as exc:
            raise BlockchainConfigurationError(str(exc)) from exc


def get_provider():
    mode = get_settings().blockchain_mode.lower()
    if mode == "simulated":
        return SimulatedSolanaProvider()
    if mode == "solana":
        return SolanaProvider()
    raise BlockchainConfigurationError(f"BLOCKCHAIN_MODE invalido: {mode}")


class BlockchainService:
    """Solana adapter facade."""

    def __init__(self, db: Session):
        self.db = db
        self.provider = get_provider()

    def fee_payer_balance(self) -> int:
        return self.provider.fee_payer_balance()

    @staticmethod
    def status() -> dict:
        settings = get_settings()
        mode = settings.blockchain_mode.lower()
        configured = mode == "simulated" or bool((settings.helius_rpc_url or settings.helius_api_key) and settings.solana_fee_payer_keypair)
        return {
            "mode": mode,
            "cluster": settings.solana_cluster,
            "configured": configured,
            "rpc_configured": bool(settings.helius_rpc_url or settings.helius_api_key),
            "signer_configured": bool(settings.solana_fee_payer_keypair),
        }

    @staticmethod
    def rpc_health() -> dict:
        settings = get_settings()
        rpc_url = SolanaProvider._resolve_rpc_url(settings.solana_cluster, settings.helius_rpc_url, settings.helius_api_key)
        if not rpc_url:
            return {
                "ok": False,
                "cluster": settings.solana_cluster,
                "rpc_configured": False,
                "error": "Configure HELIUS_RPC_URL ou HELIUS_API_KEY.",
            }

        body = json.dumps({"jsonrpc": "2.0", "id": "health", "method": "getHealth"}).encode("utf-8")
        request = urllib.request.Request(
            rpc_url,
            data=body,
            headers={"content-type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return {
                "ok": False,
                "cluster": settings.solana_cluster,
                "rpc_configured": True,
                "status_code": exc.code,
                "error": "RPC recusou a chamada. Verifique chave/plano/cluster.",
            }
        except Exception as exc:
            return {
                "ok": False,
                "cluster": settings.solana_cluster,
                "rpc_configured": True,
                "error": str(exc),
            }

        return {
            "ok": payload.get("result") == "ok",
            "cluster": settings.solana_cluster,
            "rpc_configured": True,
            "result": payload.get("result"),
            "error": payload.get("error"),
        }

    def create_mint(self, program: LoyaltyProgram) -> str:
        operation_key = f"create_mint:{program.id}"
        existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
        if existing and program.mint_address:
            return program.mint_address
        result = self.provider.create_mint(program)
        mint_address = result.mint_address
        program.mint_address = mint_address
        tx = OnchainTransaction(
            loyalty_program_id=program.id,
            transaction_type="create_mint",
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        self.db.add(tx)
        return mint_address or ""

    def create_token_account(
        self,
        *,
        program_id: str,
        customer_id: str,
        wallet_address: str,
        mint_address: str | None,
    ) -> tuple[str, OnchainTransaction]:
        operation_key = f"create_token_account:{program_id}:{customer_id}"
        existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
        if existing:
            try:
                payload = json.loads(existing.raw_payload or "{}")
                return str(payload.get("token_account") or ""), existing
            except json.JSONDecodeError:
                return "", existing
        result = self.provider.create_token_account(wallet_address=wallet_address, mint_address=mint_address)
        token_account = result.mint_address or ""
        tx = OnchainTransaction(
            loyalty_program_id=program_id,
            customer_id=customer_id,
            transaction_type="create_token_account",
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        self.db.add(tx)
        return token_account, tx

    def create_vault(self, program: LoyaltyProgram, wallet_address: str) -> tuple[str, OnchainTransaction]:
        operation_key = f"create_vault:{program.id}"
        existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
        if existing and program.vault_token_account_address:
            return program.vault_token_account_address, existing
        result = self.provider.create_token_account(wallet_address=wallet_address, mint_address=program.mint_address)
        vault = result.mint_address or ""
        tx = OnchainTransaction(
            loyalty_program_id=program.id,
            transaction_type="create_vault",
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        program.vault_token_account_address = vault
        self.db.add(tx)
        return vault, tx

    def settle_program(self, program: LoyaltyProgram, amount: int, operation_key: str) -> OnchainTransaction:
        existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
        if existing:
            return existing
        if not program.vault_token_account_address:
            raise BlockchainConfigurationError("Programa sem vault agregada.")
        if amount >= 0:
            result = self.provider.mint_points(
                amount=amount,
                mint_address=program.mint_address,
                token_account_address=program.vault_token_account_address,
            )
            transaction_type = "mint_to_vault"
        else:
            owner_keypair = None
            if isinstance(self.provider, SolanaProvider):
                wallet = self.db.scalar(
                    select(OrganizationWallet).where(OrganizationWallet.organization_id == program.organization_id)
                )
                owner_keypair = self.provider._load_local_keypair_ref(wallet.custody_key_ref if wallet else None)
            result = self.provider.burn_points(
                amount=-amount,
                mint_address=program.mint_address,
                token_account_address=program.vault_token_account_address,
                owner_keypair=owner_keypair,
            )
            transaction_type = "burn_from_vault"
        tx = OnchainTransaction(
            loyalty_program_id=program.id,
            transaction_type=transaction_type,
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        self.db.add(tx)
        return tx

    def publish_audit_root(self, audit_root: str, operation_key: str) -> OnchainTransaction:
        existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
        if existing:
            return existing
        result = self.provider.publish_audit_root(audit_root)
        tx = OnchainTransaction(
            transaction_type="publish_audit_root",
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        self.db.add(tx)
        return tx

    def mint_points(
        self,
        program_id: str,
        customer_id: str,
        amount: int,
        mint_address: str | None = None,
        token_account_address: str | None = None,
        operation_key: str | None = None,
    ) -> OnchainTransaction:
        if operation_key:
            existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
            if existing:
                return existing
        result = self.provider.mint_points(amount=amount, mint_address=mint_address, token_account_address=token_account_address)
        tx = OnchainTransaction(
            loyalty_program_id=program_id,
            customer_id=customer_id,
            transaction_type="mint_points",
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        self.db.add(tx)
        return tx

    def burn_points(
        self,
        program_id: str,
        customer_id: str,
        amount: int,
        mint_address: str | None = None,
        token_account_address: str | None = None,
        operation_key: str | None = None,
    ) -> OnchainTransaction:
        if operation_key:
            existing = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.operation_key == operation_key))
            if existing:
                return existing
        owner_keypair = None
        if isinstance(self.provider, SolanaProvider):
            wallet = self.db.query(CustomerWallet).filter(CustomerWallet.customer_id == customer_id).first()
            owner_keypair = self.provider._load_local_keypair_ref(wallet.custody_key_ref if wallet else None)
        result = self.provider.burn_points(
            amount=amount,
            mint_address=mint_address,
            token_account_address=token_account_address,
            owner_keypair=owner_keypair,
        )
        tx = OnchainTransaction(
            loyalty_program_id=program_id,
            customer_id=customer_id,
            transaction_type="burn_points",
            operation_key=operation_key,
            signature=result.signature,
            status=result.status,
            raw_payload=json.dumps(result.raw_payload),
            confirmed_at=datetime.now(timezone.utc) if result.status == "confirmed" else None,
        )
        self.db.add(tx)
        return tx
