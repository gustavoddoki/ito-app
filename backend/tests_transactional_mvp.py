import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import select

os.environ["DATABASE_URL"] = "sqlite:///./test_transactional_mvp.db"
os.environ["ENVIRONMENT"] = "test"
os.environ["BLOCKCHAIN_MODE"] = "simulated"

from app.db.base import Base
from app.db.session import SessionLocal, engine
from app.main import app
from app.models import OutboxEvent, TokenRedemption
from app.worker import ReconciliationWorker


ACTOR = "owner@cafeteria.test"


def fresh_client() -> TestClient:
    engine.dispose()
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestClient(app)


def auth(client: TestClient, email: str = "cliente@ito.test") -> dict:
    challenge = client.post("/v1/auth/register", json={"email": email, "name": "Cliente"})
    assert challenge.status_code == 201, challenge.text
    verified = client.post(
        "/v1/auth/verify",
        json={"challenge_id": challenge.json()["challenge_id"], "code": challenge.json()["dev_code"]},
    )
    assert verified.status_code == 200, verified.text
    return {"Authorization": f"Bearer {verified.json()['access_token']}"}


def merchant(client: TestClient) -> tuple[str, str]:
    created = client.post(
        "/v1/merchants",
        headers={"X-Actor-Email": ACTOR},
        json={
            "legal_name": "Cafeteria ITO Ltda",
            "trade_name": "Café ITO",
            "document_number": "12345678000195",
            "slug": "cafe-ito",
        },
    )
    assert created.status_code == 201, created.text
    merchant_id = created.json()["id"]
    approved = client.post(f"/v1/admin/merchants/{merchant_id}/approve", headers={"X-Admin-Key": "local-admin"})
    assert approved.status_code == 200, approved.text
    unit = client.post(
        "/v1/merchant/units",
        headers={"X-Actor-Email": ACTOR},
        json={"merchant_id": merchant_id, "name": "Centro", "address": "Rua ITO, 1"},
    )
    assert unit.status_code == 201, unit.text
    program = client.post(
        "/v1/merchant/program",
        headers={"X-Actor-Email": ACTOR},
        json={
            "merchant_id": merchant_id,
            "name": "Café Token",
            "token_symbol": "CAF",
            "cashback_rate_bps": 500,
            "tokens_per_real": 100,
            "max_redemption_bps": 3000,
            "minimum_purchase_amount": "5.00",
        },
    )
    assert program.status_code == 201, program.text
    activated = client.post(
        "/v1/merchant/program/activate",
        params={"merchant_id": merchant_id},
        headers={"X-Actor-Email": ACTOR},
    )
    assert activated.status_code == 200 and activated.json()["status"] == "pending_blockchain"
    result = ReconciliationWorker().run_once()
    assert result["outbox_events_processed"] == 1
    active = client.get(f"/v1/merchants/{merchant_id}/program")
    assert active.status_code == 200 and active.json()["status"] == "active"
    return merchant_id, unit.json()["id"]


def purchase_and_scan(
    client: TestClient,
    headers: dict,
    merchant_id: str,
    unit_id: str,
    *,
    reference: str,
    gross: str = "80.00",
    discount: str = "20.00",
    ineligible: str = "0.00",
) -> dict:
    purchase = client.post(
        "/v1/merchant/purchases",
        headers={"X-Actor-Email": ACTOR},
        json={
            "merchant_id": merchant_id,
            "unit_id": unit_id,
            "external_reference": reference,
            "gross_amount": gross,
            "token_discount_amount": discount,
            "ineligible_amount": ineligible,
        },
    )
    assert purchase.status_code == 201, purchase.text
    qr = client.post(
        f"/v1/merchant/purchases/{purchase.json()['id']}/qr",
        headers={"X-Actor-Email": ACTOR},
        json={"expires_in_seconds": 180},
    )
    assert qr.status_code == 201, qr.text
    scan_headers = {**headers, "Idempotency-Key": f"scan-{reference}"}
    scan = client.post("/v1/qr/scan", headers=scan_headers, json={"qr_payload": qr.json()["qr_payload"]})
    assert scan.status_code == 200, scan.text
    duplicate = client.post("/v1/qr/scan", headers=scan_headers, json={"qr_payload": qr.json()["qr_payload"]})
    assert duplicate.status_code == 200 and duplicate.json()["id"] == scan.json()["id"]
    return {"purchase": purchase.json(), "scan": scan.json(), "qr": qr.json()}


def test_auth_refresh_rotation_and_protected_endpoint():
    client = fresh_client()
    challenge = client.post("/v1/auth/login", json={"email": "auth@ito.test"}).json()
    verified = client.post(
        "/v1/auth/verify",
        json={"challenge_id": challenge["challenge_id"], "code": challenge["dev_code"]},
    )
    assert verified.status_code == 200
    tokens = verified.json()
    me = client.get("/v1/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "auth@ito.test"
    rotated = client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert rotated.status_code == 200
    reused = client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert reused.status_code == 401 and reused.json()["detail"]["code"] == "REFRESH_INVALID"


def test_cashback_reservation_redemption_and_idempotency():
    client = fresh_client()
    merchant_id, unit_id = merchant(client)
    headers = auth(client)
    flow = purchase_and_scan(client, headers, merchant_id, unit_id, reference="sale-1")
    assert flow["scan"]["token_amount"] == 300
    assert flow["scan"]["status"] == "pending_blockchain"

    worker = ReconciliationWorker().run_once()
    assert worker["outbox_events_processed"] >= 1
    cashback = client.get(f"/v1/cashback/{flow['scan']['id']}", headers=headers)
    assert cashback.status_code == 200 and cashback.json()["status"] == "confirmed"
    notices = client.get("/v1/me/notifications", headers=headers)
    assert notices.status_code == 200 and notices.json()[0]["event_type"] == "cashback.confirmed"
    read = client.post(f"/v1/me/notifications/{notices.json()[0]['id']}/read", headers=headers)
    assert read.status_code == 200 and read.json()["read_at"]
    balances = client.get("/v1/me/balances", headers=headers).json()
    assert balances[0]["available_balance"] == 300 and balances[0]["reserved_balance"] == 0

    quote = client.post(
        "/v1/redemptions/quote",
        headers=headers,
        json={"merchant_id": merchant_id, "purchase_amount": "50.00", "requested_token_amount": 2000},
    )
    assert quote.status_code == 200
    assert quote.json()["approved_token_amount"] == 300
    assert quote.json()["benefit_amount"] == "3.00"

    redemption_headers = {**headers, "Idempotency-Key": "redeem-sale-2"}
    payload = {"merchant_id": merchant_id, "purchase_amount": "50.00", "requested_token_amount": 2000}
    redemption = client.post("/v1/redemptions", headers=redemption_headers, json=payload)
    assert redemption.status_code == 201 and redemption.json()["status"] == "reserved"
    duplicate = client.post("/v1/redemptions", headers=redemption_headers, json=payload)
    assert duplicate.status_code == 201 and duplicate.json()["id"] == redemption.json()["id"]
    conflict = client.post(
        "/v1/redemptions",
        headers=redemption_headers,
        json={**payload, "requested_token_amount": 100},
    )
    assert conflict.status_code == 409 and conflict.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    balances = client.get("/v1/me/balances", headers=headers).json()
    assert balances[0]["available_balance"] == 0 and balances[0]["reserved_balance"] == 300
    ReconciliationWorker().run_once()
    balances = client.get("/v1/me/balances", headers=headers).json()
    assert balances[0]["available_balance"] == 0 and balances[0]["reserved_balance"] == 300

    tampered = client.post(
        f"/v1/redemptions/{redemption.json()['id']}/confirm",
        headers={"X-Actor-Email": ACTOR},
        json={"qr_payload": redemption.json()["qr_payload"] + "x"},
    )
    assert tampered.status_code == 422 and tampered.json()["detail"]["code"] == "QR_INVALID"
    confirmed = client.post(
        f"/v1/redemptions/{redemption.json()['id']}/confirm",
        headers={"X-Actor-Email": ACTOR},
        json={"qr_payload": redemption.json()["qr_payload"]},
    )
    assert confirmed.status_code == 200 and confirmed.json()["status"] == "pending_blockchain"
    worker = ReconciliationWorker().run_once()
    assert worker["outbox_events_processed"] >= 1
    result = client.get(f"/v1/redemptions/{redemption.json()['id']}", headers=headers)
    assert result.status_code == 200 and result.json()["status"] == "confirmed"
    balances = client.get("/v1/me/balances", headers=headers).json()
    assert balances[0]["total_balance"] == 0
    transactions = client.get("/v1/me/transactions", headers=headers).json()
    assert [item["type"] for item in transactions] == ["REDEMPTION_DEBIT", "CASHBACK_CREDIT"]
    exported = client.get("/v1/me/export", headers=headers)
    assert exported.status_code == 200 and len(exported.json()["transactions"]) == 2


def test_cashback_excludes_discount_and_ineligible_amounts():
    client = fresh_client()
    merchant_id, unit_id = merchant(client)
    headers = auth(client)
    flow = purchase_and_scan(
        client,
        headers,
        merchant_id,
        unit_id,
        reference="sale-ineligible",
        gross="100.00",
        discount="20.00",
        ineligible="20.00",
    )
    assert flow["purchase"]["eligible_cashback_amount"] == "60.00"
    assert flow["scan"]["token_amount"] == 300


def test_expiration_releases_reservation_and_spent_cashback_opens_recovery():
    client = fresh_client()
    merchant_id, unit_id = merchant(client)
    headers = auth(client)
    flow = purchase_and_scan(client, headers, merchant_id, unit_id, reference="sale-reversal", gross="100.00", discount="0.00")
    ReconciliationWorker().run_once()
    assert client.get("/v1/me/balances", headers=headers).json()[0]["available_balance"] == 500

    redemption = client.post(
        "/v1/redemptions",
        headers={**headers, "Idempotency-Key": "expiring-redemption"},
        json={"merchant_id": merchant_id, "purchase_amount": "10.00", "requested_token_amount": 100},
    )
    assert redemption.status_code == 201
    with SessionLocal() as db:
        model = db.get(TokenRedemption, redemption.json()["id"])
        model.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    expired = ReconciliationWorker().run_once()
    assert expired["redemptions_expired"] == 1
    assert client.get("/v1/me/balances", headers=headers).json()[0]["available_balance"] == 500

    spend = client.post(
        "/v1/redemptions",
        headers={**headers, "Idempotency-Key": "spend-before-reversal"},
        json={"merchant_id": merchant_id, "purchase_amount": "20.00", "requested_token_amount": 500},
    )
    assert spend.status_code == 201 and spend.json()["approved_token_amount"] == 500
    client.post(
        f"/v1/redemptions/{spend.json()['id']}/confirm",
        headers={"X-Actor-Email": ACTOR},
        json={"qr_payload": spend.json()["qr_payload"]},
    )
    ReconciliationWorker().run_once()
    assert client.get("/v1/me/balances", headers=headers).json()[0]["available_balance"] == 0

    reversed_purchase = client.post(
        f"/v1/merchant/purchases/{flow['purchase']['id']}/reverse",
        headers={"X-Actor-Email": ACTOR},
    )
    assert reversed_purchase.status_code == 200 and reversed_purchase.json()["status"] == "recovery_required"
    ReconciliationWorker().run_once()
    balance = client.get("/v1/me/balances", headers=headers).json()[0]
    assert balance["available_balance"] == 0 and balance["status"] == "active"

    purchase_and_scan(client, headers, merchant_id, unit_id, reference="sale-debt-offset", gross="20.00", discount="0.00")
    ReconciliationWorker().run_once()
    assert client.get("/v1/me/balances", headers=headers).json()[0]["available_balance"] == 100

    audit = client.get("/v1/admin/audit-logs", headers={"X-Admin-Key": "local-admin"})
    assert audit.status_code == 200
    assert {entry["action"] for entry in audit.json()} >= {
        "merchant.approved",
        "purchase.recovery_required",
        "cashback.created",
    }


def test_concurrent_redemptions_cannot_reserve_the_same_balance():
    client = fresh_client()
    merchant_id, unit_id = merchant(client)
    headers = auth(client)
    purchase_and_scan(client, headers, merchant_id, unit_id, reference="concurrent-balance", gross="100.00", discount="0.00")
    ReconciliationWorker().run_once()

    def reserve(key: str):
        return client.post(
            "/v1/redemptions",
            headers={**headers, "Idempotency-Key": key},
            json={"merchant_id": merchant_id, "purchase_amount": "20.00", "requested_token_amount": 400},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(reserve, ["concurrent-1", "concurrent-2"]))
    assert all(response.status_code in {201, 409} for response in responses)
    approved = sum(response.json().get("approved_token_amount", 0) for response in responses if response.status_code == 201)
    assert 0 < approved <= 500
    balance = client.get("/v1/me/balances", headers=headers).json()[0]
    assert balance["available_balance"] + balance["reserved_balance"] == 500
    assert balance["reserved_balance"] == approved
