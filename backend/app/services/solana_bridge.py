import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from app.core.config import get_settings


class SolanaBridgeError(RuntimeError):
    pass


class SolanaBridge:
    def __init__(self) -> None:
        self.root_dir = Path(__file__).resolve().parents[3]
        self.tools_dir = self.root_dir / "tools"
        self.script_path = self.tools_dir / "solana-backend-bridge.ts"

    @staticmethod
    def _parse_secret(raw: str | None) -> list[int] | None:
        if not raw:
            return None
        raw = raw.strip()
        if raw.startswith("["):
            return [int(value) for value in json.loads(raw)]
        if "," in raw:
            return [int(part.strip()) for part in raw.split(",") if part.strip()]
        raise SolanaBridgeError("Keypair deve estar em formato JSON array ou lista separada por virgula.")

    @staticmethod
    def _resolve_rpc_url() -> str:
        from app.services.blockchain import SolanaProvider

        settings = get_settings()
        rpc_url = SolanaProvider._resolve_rpc_url(settings.solana_cluster, settings.helius_rpc_url, settings.helius_api_key)
        if not rpc_url:
            raise SolanaBridgeError("Configure HELIUS_RPC_URL ou HELIUS_API_KEY.")
        return rpc_url

    def call(self, action: str, payload: dict[str, Any] | None = None, *, include_config: bool = True) -> dict[str, Any]:
        request: dict[str, Any] = {"action": action}
        if payload:
            request.update(payload)

        if include_config:
            settings = get_settings()
            request["rpcUrl"] = self._resolve_rpc_url()
            request["feePayerKeypair"] = self._parse_secret(settings.solana_fee_payer_keypair)

        if not self.script_path.exists():
            raise SolanaBridgeError(f"Ponte Solana nao encontrada: {self.script_path}")

        npm_bin = shutil.which("npm.cmd") or shutil.which("npm")
        if not npm_bin:
            raise SolanaBridgeError("npm nao encontrado no PATH.")

        process = subprocess.run(
            [npm_bin, "exec", "tsx", "--", str(self.script_path.name)],
            cwd=self.tools_dir,
            input=json.dumps(request),
            text=True,
            capture_output=True,
            timeout=120,
        )
        output = (process.stdout or process.stderr).strip()
        try:
            response = json.loads(output.splitlines()[-1])
        except Exception as exc:
            raise SolanaBridgeError(f"Resposta invalida da ponte Solana: {output}") from exc
        if process.returncode != 0 or not response.get("ok"):
            raise SolanaBridgeError(response.get("error") or output or "Falha na ponte Solana.")
        return response["result"]
