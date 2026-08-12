import json
import urllib.error
import urllib.request
from typing import Any

from app.services.blockchain import SolanaProvider
from app.core.config import get_settings


class HeliusDataError(RuntimeError):
    pass


class HeliusDataService:
    @staticmethod
    def _rpc_url() -> str:
        settings = get_settings()
        rpc_url = SolanaProvider._resolve_rpc_url(settings.solana_cluster, settings.helius_rpc_url, settings.helius_api_key)
        if not rpc_url:
            raise HeliusDataError("Configure HELIUS_RPC_URL ou HELIUS_API_KEY.")
        return rpc_url

    def enhanced_transactions_for_address(self, address: str, *, limit: int = 20) -> list[dict[str, Any]]:
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": "enhanced-transactions",
                "method": "getTransactionsForAddress",
                "params": [address, {"limit": min(max(limit, 1), 100)}],
            }
        ).encode("utf-8")
        request = urllib.request.Request(
            self._rpc_url(),
            data=body,
            headers={"content-type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise HeliusDataError(f"Helius recusou a chamada: HTTP {exc.code}.") from exc
        except Exception as exc:
            raise HeliusDataError(str(exc)) from exc

        if payload.get("error"):
            raise HeliusDataError(json.dumps(payload["error"]))
        result = payload.get("result")
        return result if isinstance(result, list) else []
