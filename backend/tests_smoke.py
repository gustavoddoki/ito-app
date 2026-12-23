import json
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_smoke.db"
os.environ["FISCAL_VALIDATION_MODE"] = "fixture"
os.environ["ENVIRONMENT"] = "test"

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.core.config import get_settings
from app.main import app
from app.models import Customer, FiscalClaim, OnchainTransaction, PointsLedger, QRCode, WalletBalance, WebhookEvent
from app.services.fiscal import FiscalQRParser, ParanaFiscalAdapter, access_key_digit
from app.worker import ReconciliationWorker


def fresh_client() -> TestClient:
    engine.dispose()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestClient(app)


def fiscal_access_key(*, cnpj: str = "12345678000195", uf_code: str = "41", model: str = "65", number: int = 1) -> str:
    body = f"{uf_code}2607{cnpj}{model}001{number:09d}1{number:08d}"
    assert len(body) == 43
    return body + access_key_digit(body)


def fiscal_qr(*, key: str, status: str = "authorized", amount_cents: int = 1250, environment: str = "1") -> str:
    return (
        f"https://nfce.test/consulta?p={key}|3|{environment}"
        f"&fixtureStatus={status}&fixtureAmount={amount_cents}&fixtureIssuedAt={datetime.now(timezone.utc).isoformat()}"
    )


class FakeHTTPResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode("utf-8")


def test_seed_wallet_qr_redeem_webhook_and_admin_flow():
    client = fresh_client()
    seed = client.post("/dev/seed")
    assert seed.status_code == 200

    wallet = client.get("/wallet/me", params={"email": "cliente@demo.local"})
    assert wallet.status_code == 200
    assert len(wallet.json()["programs"]) >= 2
    # ATAs are created lazily only when the customer opts into on-chain materialization.
    assert all(program["token_account_address"] is None for program in wallet.json()["programs"])
    assert all(program["level"]["name"] in {"Bronze", "Prata", "Ouro", "Diamante"} for program in wallet.json()["programs"])

    organization_wallets = client.get("/admin/organization-wallets")
    assert organization_wallets.status_code == 200
    assert len(organization_wallets.json()) >= 2
    assert all(wallet["wallet_address"] for wallet in organization_wallets.json())
    assert all(wallet["custody_key_ref"] for wallet in organization_wallets.json())

    customer_wallets = client.get("/admin/customer-wallets")
    assert customer_wallets.status_code == 200
    assert customer_wallets.json()[0]["custody_type"] == "custodial"
    assert customer_wallets.json()[0]["custody_key_ref"]
    assert "private" not in customer_wallets.json()[0]["custody_key_ref"].lower()

    phone_login = client.post("/auth/login", json={"phone": "+5511888888888", "name": "Cliente Telefone"})
    assert phone_login.status_code == 200
    assert phone_login.json()["customer"]["phone"] == "+5511888888888"
    phone_wallet = client.get("/wallet/me", params={"phone": "+5511888888888"})
    assert phone_wallet.status_code == 200
    assert phone_wallet.json()["customer_id"] == phone_login.json()["customer"]["id"]

    program_id = seed.json()["program_ids"][0]
    qr = client.post(f"/programs/{program_id}/qr/earn", json={"points_amount": 10, "max_uses": 1})
    assert qr.status_code == 200

    scan = client.post(
        "/qr/scan",
        json={"nonce": qr.json()["nonce"], "email": "cliente@demo.local", "device_id": "device-smoke"},
        headers={"x-forwarded-for": "203.0.113.10"},
    )
    assert scan.status_code == 200

    history_after_scan = client.get("/wallet/history", params={"email": "cliente@demo.local"})
    assert history_after_scan.status_code == 200
    earn_event = next(event for event in history_after_scan.json() if event["id"] == scan.json()["ledger_id"])
    assert earn_event["device_fingerprint"] == "device-smoke"
    assert earn_event["source_ip"] == "203.0.113.10"

    duplicate = client.post("/qr/scan", json={"nonce": qr.json()["nonce"], "email": "cliente@demo.local"})
    assert duplicate.status_code == 409

    invoice_payload = fiscal_qr(key=fiscal_access_key())
    invoice_scan = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": invoice_payload, "email": "cliente@demo.local", "device_id": "device-invoice"},
    )
    assert invoice_scan.status_code == 200
    assert invoice_scan.json()["status"] == "received"
    assert invoice_scan.json()["points_amount"] is None
    ReconciliationWorker().run_once()
    processed_invoice = client.get(
        f"/fiscal-claims/{invoice_scan.json()['claim_id']}",
        params={"email": "cliente@demo.local"},
    )
    assert processed_invoice.status_code == 200
    assert processed_invoice.json()["status"] == "confirmed"
    assert processed_invoice.json()["points_amount"] == 12
    invoice_duplicate = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": invoice_payload, "email": "cliente@demo.local", "device_id": "device-invoice"},
    )
    assert invoice_duplicate.status_code == 200
    assert invoice_duplicate.json()["idempotent"] is True

    invalid_invoice = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": "https://nfce.test/consulta?chNFe=sem-beneficio", "email": "cliente@demo.local"},
    )
    assert invalid_invoice.status_code == 422

    oversized_qr = client.post(f"/programs/{program_id}/qr/earn", json={"points_amount": 501, "max_uses": 1})
    assert oversized_qr.status_code == 200
    oversized_scan = client.post("/qr/scan", json={"nonce": oversized_qr.json()["nonce"], "email": "cliente@demo.local"})
    assert oversized_scan.status_code == 409

    rewards = client.get("/wallet/rewards", params={"email": "cliente@demo.local"})
    assert rewards.status_code == 200
    assert rewards.json()

    campaigns = client.get("/wallet/campaigns", params={"email": "cliente@demo.local"})
    assert campaigns.status_code == 200
    assert campaigns.json()

    history = client.get("/wallet/history", params={"email": "cliente@demo.local"})
    assert history.status_code == 200
    assert any(event["event_type"] == "earn" for event in history.json())

    reward_id = rewards.json()[0]["id"]
    redemption = client.post(f"/rewards/{reward_id}/redeem", json={"email": "cliente@demo.local"})
    assert redemption.status_code == 200
    assert redemption.json()["status"] == "confirmed"

    fulfilled = client.post(f"/redemptions/{redemption.json()['id']}/fulfill", json={"status": "fulfilled"})
    assert fulfilled.status_code == 200
    assert fulfilled.json()["status"] == "fulfilled"

    organizations = client.get("/admin/organizations")
    assert organizations.status_code == 200
    assert len(organizations.json()) >= 2
    dashboard = client.get(f"/business/programs/{program_id}/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["campaigns"]
    assert dashboard.json()["customers"]
    assert dashboard.json()["customers"][0]["email"] == "cliente@demo.local"
    partner_campaign = client.post(
        f"/organizations/{organizations.json()[0]['id']}/partner-campaigns",
        json={
            "partner_organization_id": organizations.json()[1]["id"],
            "campaign_id": dashboard.json()["campaigns"][0]["id"],
            "title": "Rota de beneficios do bairro",
            "description": "Campanha cruzada controlada entre empresas do piloto.",
            "status": "active",
            "actor_email": "dono@demo.local",
        },
    )
    assert partner_campaign.status_code == 200

    admin_partner_campaigns = client.get("/admin/partner-campaigns")
    assert admin_partner_campaigns.status_code == 200
    assert admin_partner_campaigns.json()[0]["title"] == "Rota de beneficios do bairro"

    discover = client.get("/wallet/discover")
    assert discover.status_code == 200
    assert any(item["partner_campaigns"] for item in discover.json())

    txs = client.get("/admin/onchain-transactions")
    assert txs.status_code == 200
    assert txs.json()
    assert any(tx["transaction_type"] == "create_mint" for tx in txs.json())
    assert any(tx["transaction_type"] == "create_vault" for tx in txs.json())
    assert '"mode": "simulated"' in txs.json()[0]["raw_payload"]

    blockchain_status = client.get("/admin/blockchain/status")
    assert blockchain_status.status_code == 200
    assert blockchain_status.json()["mode"] == "simulated"
    assert blockchain_status.json()["configured"] is True

    rpc_health = client.get("/admin/blockchain/rpc-health")
    assert rpc_health.status_code == 200
    assert "ok" in rpc_health.json()
    assert "rpc_configured" in rpc_health.json()

    webhook = client.post("/webhooks/helius", json={"type": "transaction", "signature": txs.json()[0]["signature"]})
    assert webhook.status_code == 200
    assert webhook.json()["processed"] is True

    reprocessed = client.post(f"/admin/webhook-events/{webhook.json()['id']}/reprocess")
    assert reprocessed.status_code == 200
    assert reprocessed.json()["processed"] is True

    bad_webhook = client.post("/webhooks/helius", json={"type": "transaction"})
    assert bad_webhook.status_code == 200
    assert bad_webhook.json()["processed"] is True
    assert bad_webhook.json()["error_message"]

    with SessionLocal() as db:
        db.add(OnchainTransaction(transaction_type="mint_points", signature="sig-batch-webhook", status="pending"))
        db.commit()

    batch_webhook = client.post(
        "/webhooks/helius",
        json=[{"type": "transaction", "signature": "sig-batch-webhook"}],
    )
    assert batch_webhook.status_code == 200
    assert len(batch_webhook.json()) == 1
    assert batch_webhook.json()[0]["processed"] is True
    with SessionLocal() as db:
        batch_tx = db.query(OnchainTransaction).filter(OnchainTransaction.signature == "sig-batch-webhook").one()
        assert batch_tx.status == "confirmed"
        assert batch_tx.confirmed_at is not None

    admin_webhooks = client.get("/admin/webhook-events")
    assert admin_webhooks.status_code == 200
    assert any(event["error_message"] for event in admin_webhooks.json())

    overview = client.get("/admin/overview")
    assert overview.status_code == 200
    assert overview.json()["webhook_errors"] >= 1

    with SessionLocal() as db:
        expired_nonce = (
            db.query(QRCode)
            .filter(
                QRCode.loyalty_program_id == program_id,
                QRCode.used_count == 0,
                QRCode.expires_at < datetime.now(timezone.utc),
            )
            .one()
            .nonce
        )
    expired = client.post("/qr/scan", json={"nonce": expired_nonce, "email": "cliente@demo.local"})
    assert expired.status_code == 409
    assert expired.json()["detail"] == "QR Code expirado."


def test_company_can_create_core_program_assets():
    client = fresh_client()
    login = client.post("/business/auth/login", json={"email": "owner@studio.local", "name": "Owner Studio"})
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "owner@studio.local"

    org = client.post(
        "/organizations",
        json={
            "name": "Studio Teste",
            "slug": "studio-teste",
            "category": "Estética",
            "owner_email": "owner@studio.local",
            "owner_name": "Owner Studio",
        },
    )
    assert org.status_code == 200

    members = client.get("/admin/organization-members")
    assert members.status_code == 200
    assert len(members.json()) == 1
    assert members.json()[0]["organization_id"] == org.json()["id"]

    blocked_location = client.post(
        f"/organizations/{org.json()['id']}/locations",
        json={"name": "Unidade Bloqueada", "city": "Curitiba", "actor_email": "intruso@studio.local"},
    )
    assert blocked_location.status_code == 403

    organization_wallets = client.get("/admin/organization-wallets")
    assert organization_wallets.status_code == 200
    assert len(organization_wallets.json()) == 1
    assert organization_wallets.json()[0]["organization_id"] == org.json()["id"]

    location = client.post(
        f"/organizations/{org.json()['id']}/locations",
        json={"name": "Unidade Centro", "city": "Curitiba", "actor_email": "owner@studio.local"},
    )
    assert location.status_code == 200

    program = client.post(
        f"/organizations/{org.json()['id']}/programs",
        json={"name": "Clube Studio", "points_name": "Estrelas", "token_symbol": "STARS", "actor_email": "owner@studio.local"},
    )
    assert program.status_code == 200
    assert program.json()["status"] == "pending_blockchain"
    ReconciliationWorker().run_once()
    activated = client.get(f"/organizations/{org.json()['id']}/programs").json()[0]
    assert activated["mint_address"]
    assert activated["vault_token_account_address"]

    rule = client.post(
        f"/programs/{program.json()['id']}/rules",
        json={"name": "Compra padrão", "points_amount": 15, "actor_email": "owner@studio.local"},
    )
    assert rule.status_code == 200

    reward = client.post(
        f"/programs/{program.json()['id']}/rewards",
        json={"title": "Upgrade", "points_cost": 10, "stock_quantity": 5, "actor_email": "owner@studio.local"},
    )
    assert reward.status_code == 200

    templates = client.get("/campaign-templates")
    assert templates.status_code == 200

    campaign = client.post(
        f"/programs/{program.json()['id']}/campaigns",
        json={"template_key": templates.json()[0]["key"], "actor_email": "owner@studio.local"},
    )
    assert campaign.status_code == 200

    qr = client.post(
        f"/programs/{program.json()['id']}/qr/earn",
        json={"points_amount": 15, "max_uses": 1, "actor_email": "owner@studio.local"},
    )
    assert qr.status_code == 200

    joined = client.post(
        f"/wallet/programs/{program.json()['id']}/join",
        json={"email": "novo@cliente.local", "name": "Cliente Novo"},
    )
    assert joined.status_code == 200

    scan = client.post("/qr/scan", json={"nonce": qr.json()["nonce"], "email": "novo@cliente.local"})
    assert scan.status_code == 200

    redeem_qr = client.post(
        f"/programs/{program.json()['id']}/qr/redeem",
        json={"reward_id": reward.json()["id"], "max_uses": 1, "actor_email": "owner@studio.local"},
    )
    assert redeem_qr.status_code == 200
    assert redeem_qr.json()["qr_type"] == "redeem"

    qr_redemption = client.post("/qr/scan", json={"nonce": redeem_qr.json()["nonce"], "email": "novo@cliente.local"})
    assert qr_redemption.status_code == 200
    assert qr_redemption.json()["status"] == "confirmed"
    assert qr_redemption.json()["redemption_id"]

    dashboard = client.get(f"/business/programs/{program.json()['id']}/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.json()["metrics"]["points_emitted"] >= 15
    assert dashboard.json()["metrics"]["points_redeemed"] >= 10
    assert dashboard.json()["customers"]
    assert dashboard.json()["customers"][0]["email"] == "novo@cliente.local"
    assert dashboard.json()["redemptions"][0]["id"] == qr_redemption.json()["redemption_id"]

    fulfilled_qr_redemption = client.post(f"/redemptions/{qr_redemption.json()['redemption_id']}/fulfill", json={"status": "fulfilled"})
    assert fulfilled_qr_redemption.status_code == 200
    assert fulfilled_qr_redemption.json()["status"] == "fulfilled"

    wallet = client.get("/wallet/me", params={"email": "novo@cliente.local"})
    assert wallet.status_code == 200
    assert wallet.json()["programs"][0]["token_account_address"] is None


def test_worker_reprocesses_pending_webhook_event():
    client = fresh_client()
    seed = client.post("/dev/seed")
    assert seed.status_code == 200
    program_id = seed.json()["program_ids"][0]

    with SessionLocal() as db:
        tx = OnchainTransaction(transaction_type="mint_points", signature="sig-worker-test", status="pending")
        event = WebhookEvent(
            provider="helius",
            event_type="transaction",
            signature="sig-worker-test",
            payload='{"type":"transaction","signature":"sig-worker-test"}',
            processed=False,
        )
        db.add_all([tx, event])
        customer = db.query(Customer).filter(Customer.email == "cliente@demo.local").one()
        balance = (
            db.query(WalletBalance)
            .filter(WalletBalance.customer_id == customer.id, WalletBalance.loyalty_program_id == program_id)
            .one()
        )
        balance.balance = 999
        db.commit()

    result = ReconciliationWorker().run_once()
    assert result["webhooks_processed"] == 1
    assert result["balances_reconciled"] >= 1

    with SessionLocal() as db:
        tx = db.query(OnchainTransaction).filter(OnchainTransaction.signature == "sig-worker-test").one()
        event = db.query(WebhookEvent).filter(WebhookEvent.signature == "sig-worker-test").one()
        customer = db.query(Customer).filter(Customer.email == "cliente@demo.local").one()
        balance = (
            db.query(WalletBalance)
            .filter(WalletBalance.customer_id == customer.id, WalletBalance.loyalty_program_id == program_id)
            .one()
        )
        assert tx.status == "confirmed"
        assert tx.confirmed_at is not None
        assert event.processed is True
        assert event.processed_at is not None
        assert balance.balance == 60


def test_worker_can_reconcile_onchain_token_balance():
    client = fresh_client()
    seed = client.post("/dev/seed")
    assert seed.status_code == 200
    program_id = seed.json()["program_ids"][0]

    with SessionLocal() as db:
        customer = db.query(Customer).filter(Customer.email == "cliente@demo.local").one()
        balance = (
            db.query(WalletBalance)
            .filter(WalletBalance.customer_id == customer.id, WalletBalance.loyalty_program_id == program_id)
            .one()
        )
        balance.balance = 1
        balance.token_account_address = "ata-reconciliation-test"
        token_account = balance.token_account_address
        db.commit()

    class FakeBridge:
        def call(self, action, payload):
            assert action == "get_token_balance"
            return {"tokenBalance": "77" if payload["tokenAccountAddress"] == token_account else "60"}

    with SessionLocal() as db:
        checked = ReconciliationWorker.reconcile_onchain_balances(db, FakeBridge())
        db.commit()
        customer = db.query(Customer).filter(Customer.email == "cliente@demo.local").one()
        balance = (
            db.query(WalletBalance)
            .filter(WalletBalance.customer_id == customer.id, WalletBalance.loyalty_program_id == program_id)
            .one()
        )
        assert checked >= 1
        # On-chain mirrors never overwrite the authoritative ledger/cache.
        assert balance.balance == 1


def test_admin_can_fetch_helius_enhanced_transactions(monkeypatch):
    client = fresh_client()
    monkeypatch.setattr(get_settings(), "helius_rpc_url", "https://rpc.example.test")
    captured = {}

    def fake_urlopen(request, timeout):
        captured["timeout"] = timeout
        captured["body"] = json.loads(request.data.decode("utf-8"))
        return FakeHTTPResponse(
            {
                "jsonrpc": "2.0",
                "result": [
                    {
                        "signature": "sig-enhanced",
                        "type": "TOKEN_MINT",
                        "description": "Pontos emitidos para cliente.",
                    }
                ],
            }
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    response = client.get("/admin/blockchain/enhanced-transactions/AddressDemo1111111111111111111111111111111", params={"limit": 5})
    assert response.status_code == 200
    assert response.json()["transactions"][0]["signature"] == "sig-enhanced"
    assert captured["timeout"] == 20
    assert captured["body"]["method"] == "getTransactionsForAddress"
    assert captured["body"]["params"][1]["limit"] == 5


def test_solana_worker_keeps_onchain_balance_as_final_source(monkeypatch):
    client = fresh_client()
    seed = client.post("/dev/seed")
    assert seed.status_code == 200
    program_id = seed.json()["program_ids"][0]

    with SessionLocal() as db:
        customer = db.query(Customer).filter(Customer.email == "cliente@demo.local").one()
        balance = (
            db.query(WalletBalance)
            .filter(WalletBalance.customer_id == customer.id, WalletBalance.loyalty_program_id == program_id)
            .one()
        )
        balance.balance = 1
        balance.token_account_address = "ata-worker-test"
        token_account = balance.token_account_address
        db.commit()

    class FakeBridge:
        def call(self, action, payload):
            if action == "get_signature_status":
                return {"confirmationStatus": "finalized", "err": None, "slot": 1}
            assert action == "get_token_balance"
            return {"tokenBalance": "77" if payload["tokenAccountAddress"] == token_account else "60"}

    worker = ReconciliationWorker(bridge=FakeBridge())
    monkeypatch.setattr(worker.settings, "blockchain_mode", "solana")
    monkeypatch.setattr(worker.settings, "helius_rpc_url", "https://rpc.example.test")
    monkeypatch.setattr(worker.settings, "solana_fee_payer_keypair", "fake-bridge-test-payer")
    result = worker.run_once()
    assert result["balances_reconciled"] >= 1
    assert result["onchain_balances_checked"] >= 1

    with SessionLocal() as db:
        customer = db.query(Customer).filter(Customer.email == "cliente@demo.local").one()
        balance = (
            db.query(WalletBalance)
            .filter(WalletBalance.customer_id == customer.id, WalletBalance.loyalty_program_id == program_id)
            .one()
        )
        assert balance.balance == 60


def test_fiscal_qr_parser_and_ssrf_guards():
    key = fiscal_access_key()
    parsed = FiscalQRParser.parse(f"https://nfce.test/qrcode?p={key}|3|1")
    assert parsed.access_key == key
    assert parsed.issuer_cnpj == "12345678000195"
    assert parsed.uf == "PR"
    assert parsed.document_model == "65"
    assert parsed.environment == "production"

    invalid_digit = key[:-1] + ("0" if key[-1] != "0" else "1")
    for payload in (
        key,
        f"http://nfce.test/qrcode?p={key}|3|1",
        f"https://nfce.test/qrcode?p={invalid_digit}|3|1",
        f"https://nfce.test/qrcode?p={fiscal_access_key(model='55')}|3|1",
    ):
        try:
            FiscalQRParser.parse(payload)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Payload deveria ser rejeitado: {payload}")

    for unsafe_url in (
        f"https://localhost/qrcode?p={key}|3|1",
        f"https://127.0.0.1/qrcode?p={key}|3|1",
        f"https://evil.example/qrcode?p={key}|3|1",
    ):
        try:
            ParanaFiscalAdapter._assert_safe_url(unsafe_url)
        except ValueError:
            pass
        else:
            raise AssertionError(f"URL deveria ser bloqueada: {unsafe_url}")


def test_fiscal_claim_rejects_cancelled_duplicate_other_customer_and_homologation():
    client = fresh_client()
    client.post("/dev/seed")

    cancelled_key = fiscal_access_key(number=20)
    cancelled = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": fiscal_qr(key=cancelled_key, status="cancelled"), "email": "fiscal-a@demo.local", "device_id": "device-a"},
    )
    assert cancelled.status_code == 200
    ReconciliationWorker().run_once()
    cancelled_result = client.get(f"/fiscal-claims/{cancelled.json()['claim_id']}", params={"email": "fiscal-a@demo.local"})
    assert cancelled_result.json()["status"] == "rejected"
    assert cancelled_result.json()["points_amount"] is None

    duplicate_from_other_customer = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": fiscal_qr(key=cancelled_key, status="cancelled"), "email": "fiscal-b@demo.local", "device_id": "device-b"},
    )
    assert duplicate_from_other_customer.status_code == 409
    assert duplicate_from_other_customer.json()["detail"]["code"] == "already_claimed"

    homologation_key = fiscal_access_key(number=21)
    homologation = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": fiscal_qr(key=homologation_key, environment="2"), "email": "fiscal-a@demo.local"},
    )
    assert homologation.status_code == 200
    assert homologation.json()["status"] == "rejected"
    assert homologation.json()["rejection_code"] == "homologation"

    with SessionLocal() as db:
        cancelled_claim = db.query(FiscalClaim).filter(FiscalClaim.access_key == cancelled_key).one()
        assert cancelled_claim.ledger_id is None
        assert cancelled_claim.onchain_transaction_id is None


def test_fiscal_validation_error_review_audit_and_single_mint():
    client = fresh_client()
    client.post("/dev/seed")
    key = fiscal_access_key(number=30)
    scan = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": fiscal_qr(key=key, amount_cents=-1), "email": "review@demo.local", "device_id": "review-device"},
        headers={"x-forwarded-for": "203.0.113.55"},
    )
    assert scan.status_code == 200
    ReconciliationWorker().run_once()
    pending = client.get(f"/fiscal-claims/{scan.json()['claim_id']}", params={"email": "review@demo.local"})
    assert pending.json()["status"] == "pending_review"
    assert pending.json()["rejection_code"] == "missing_total_amount"

    decision = client.post(
        f"/admin/fiscal-claims/{scan.json()['claim_id']}/decision",
        json={"decision": "approved", "reason": "Nota conferida no portal fiscal.", "total_amount_cents": 2500},
    )
    assert decision.status_code == 200
    assert decision.json()["status"] == "confirmed"
    assert decision.json()["points_amount"] == 25

    attempts = client.get(f"/admin/fiscal-claims/{scan.json()['claim_id']}/attempts")
    assert attempts.status_code == 200
    assert [attempt["adapter"] for attempt in attempts.json()] == ["fixture", "admin_review"]
    assert all(attempt["evidence_hash"] for attempt in attempts.json())

    with SessionLocal() as db:
        claim = db.query(FiscalClaim).filter(FiscalClaim.access_key == key).one()
        assert claim.source_ip == "203.0.113.55"
        assert claim.device_fingerprint == "review-device"
        assert claim.encrypted_qr_payload is None
        assert claim.onchain_transaction_id is None
        assert db.get(PointsLedger, claim.ledger_id) is not None

    duplicate = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": fiscal_qr(key=key), "email": "review@demo.local", "device_id": "review-device"},
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["idempotent"] is True


def test_fiscal_cnpj_management_and_non_participant_rejection():
    client = fresh_client()
    seed = client.post("/dev/seed").json()
    fiscal_status = client.get("/admin/fiscal/status")
    assert fiscal_status.status_code == 200
    assert fiscal_status.json()["pilot_uf"] == "PR"
    assert fiscal_status.json()["adapter"] == "fixture"
    organizations = client.get("/admin/organizations").json()
    org = organizations[0]
    identities = client.get(f"/organizations/{org['id']}/fiscal-identities")
    assert identities.status_code == 200
    assert identities.json()
    assert identities.json()[0]["loyalty_program_id"] in seed["program_ids"]

    duplicate_identity = client.post(
        f"/organizations/{org['id']}/fiscal-identities",
        json={
            "loyalty_program_id": identities.json()[0]["loyalty_program_id"],
            "cnpj": identities.json()[0]["cnpj"],
            "legal_name": "Duplicada",
            "uf": "SP",
        },
    )
    assert duplicate_identity.status_code == 409

    foreign_key = fiscal_access_key(cnpj="11111111000191", number=40)
    foreign = client.post(
        "/fiscal-claims/scan",
        json={"qr_payload": fiscal_qr(key=foreign_key), "email": "foreign@demo.local"},
    )
    assert foreign.status_code == 200
    assert foreign.json()["status"] == "rejected"
    assert foreign.json()["rejection_code"] == "cnpj_not_participating"

    overview = client.get("/admin/overview")
    assert overview.status_code == 200
    assert overview.json()["fiscal_claims"] == 1
    assert overview.json()["fiscal_claims_confirmed"] == 0
    metrics = client.get("/admin/fiscal/metrics")
    assert metrics.status_code == 200
    assert metrics.json()["by_uf"]["PR"] == 1


def test_fiscal_mint_kill_switch_keeps_approved_claim_offchain():
    client = fresh_client()
    client.post("/dev/seed")
    settings = get_settings()
    previous = settings.fiscal_mint_enabled
    settings.fiscal_mint_enabled = False
    try:
        scan = client.post(
            "/fiscal-claims/scan",
            json={"qr_payload": fiscal_qr(key=fiscal_access_key(number=45)), "email": "paused@demo.local"},
        )
        assert scan.status_code == 200
        ReconciliationWorker().run_once()
        claim = client.get(f"/fiscal-claims/{scan.json()['claim_id']}", params={"email": "paused@demo.local"})
        assert claim.json()["status"] == "approved"
        assert claim.json()["rejection_code"] == "mint_paused"
        with SessionLocal() as db:
            stored = db.get(FiscalClaim, scan.json()["claim_id"])
            assert stored.ledger_id is None
            assert stored.onchain_transaction_id is None
    finally:
        settings.fiscal_mint_enabled = previous


def test_concurrent_fiscal_claim_has_one_global_winner():
    client = fresh_client()
    client.post("/dev/seed")
    client.post("/auth/login", json={"email": "race-a@demo.local"})
    client.post("/auth/login", json={"email": "race-b@demo.local"})
    qr_payload = fiscal_qr(key=fiscal_access_key(number=50))

    def submit(email: str):
        with TestClient(app) as concurrent_client:
            return concurrent_client.post(
                "/fiscal-claims/scan",
                json={"qr_payload": qr_payload, "email": email, "device_id": f"device-{email}"},
            )

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(submit, ["race-a@demo.local", "race-b@demo.local"]))

    assert sorted(response.status_code for response in responses) == [200, 409]
    with SessionLocal() as db:
        claims = db.query(FiscalClaim).filter(FiscalClaim.access_key == fiscal_access_key(number=50)).all()
        assert len(claims) == 1
