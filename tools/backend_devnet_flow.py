import os
import time

os.environ.setdefault("BLOCKCHAIN_MODE", "solana")
os.environ.setdefault("SOLANA_CLUSTER", "devnet")
os.environ.setdefault("DATABASE_URL", "sqlite:///./devnet_validation.db")

from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.session import engine
from app.main import app
from app.worker import ReconciliationWorker


def main() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    client = TestClient(app)
    suffix = str(int(time.time()))

    status = client.get("/admin/blockchain/status")
    assert status.status_code == 200, status.text
    assert status.json()["mode"] == "solana", status.text
    assert status.json()["cluster"] == "devnet", status.text
    assert status.json()["configured"] is True, status.text

    health = client.get("/admin/blockchain/rpc-health")
    assert health.status_code == 200, health.text
    assert health.json()["ok"] is True, health.text

    org = client.post(
        "/organizations",
        json={"name": f"Devnet Loja {suffix}", "slug": f"devnet-loja-{suffix}", "category": "Teste"},
    )
    assert org.status_code == 200, org.text

    program = client.post(
        f"/organizations/{org.json()['id']}/programs",
        json={"name": "Clube Devnet", "points_name": "Pontos", "token_symbol": f"DVT{suffix[-3:]}"},
    )
    assert program.status_code == 200, program.text

    reward = client.post(
        f"/programs/{program.json()['id']}/rewards",
        json={"title": "Teste burn", "points_cost": 10, "stock_quantity": 3},
    )
    assert reward.status_code == 200, reward.text

    qr = client.post(f"/programs/{program.json()['id']}/qr/earn", json={"points_amount": 25, "max_uses": 1})
    assert qr.status_code == 200, qr.text

    email = f"devnet-{suffix}@cliente.local"
    scan = client.post("/qr/scan", json={"nonce": qr.json()["nonce"], "email": email, "name": "Cliente Devnet"})
    assert scan.status_code == 200, scan.text

    redeem = client.post(f"/rewards/{reward.json()['id']}/redeem", json={"email": email})
    assert redeem.status_code == 200, redeem.text

    worker_result = ReconciliationWorker().run_once()
    assert worker_result["onchain_balances_checked"] >= 1, worker_result

    wallet = client.get("/wallet/me", params={"email": email})
    assert wallet.status_code == 200, wallet.text
    assert wallet.json()["programs"][0]["balance"] == 15, wallet.text

    txs = client.get("/admin/onchain-transactions")
    assert txs.status_code == 200, txs.text
    assert all('"mode": "solana"' in tx["raw_payload"] for tx in txs.json()), txs.text
    assert any(tx["transaction_type"] == "create_mint" for tx in txs.json()), txs.text
    assert any(tx["transaction_type"] == "create_token_account" for tx in txs.json()), txs.text
    assert any(tx["transaction_type"] == "mint_points" for tx in txs.json()), txs.text
    assert any(tx["transaction_type"] == "burn_points" for tx in txs.json()), txs.text

    dashboard = client.get(f"/business/programs/{program.json()['id']}/dashboard")
    assert dashboard.status_code == 200, dashboard.text
    assert dashboard.json()["customers"][0]["email"] == email, dashboard.text
    assert dashboard.json()["redemptions"][0]["id"] == redeem.json()["id"], dashboard.text

    organization_wallets = client.get("/admin/organization-wallets")
    assert organization_wallets.status_code == 200, organization_wallets.text
    customer_wallets = client.get("/admin/customer-wallets")
    assert customer_wallets.status_code == 200, customer_wallets.text

    print(
        {
            "organization_wallet": organization_wallets.json()[0]["wallet_address"],
            "customer_wallet": customer_wallets.json()[0]["wallet_address"],
            "mint_address": program.json()["mint_address"],
            "token_account_address": wallet.json()["programs"][0]["token_account_address"],
            "wallet_balance": wallet.json()["programs"][0]["balance"],
            "earn_signature": scan.json()["transaction_signature"],
            "worker_result": worker_result,
            "redeem_status": redeem.json()["status"],
            "tx_types": [tx["transaction_type"] for tx in txs.json()],
        }
    )


if __name__ == "__main__":
    main()
