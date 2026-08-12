import base64
import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AuthSession


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def code_digest(code: str) -> str:
    return hmac.new(get_settings().auth_secret.encode(), code.encode(), hashlib.sha256).hexdigest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def access_token(customer_id: str) -> str:
    settings = get_settings()
    payload = json.dumps(
        {
            "sub": customer_id,
            "exp": int((datetime.now(timezone.utc) + timedelta(minutes=settings.access_token_minutes)).timestamp()),
            "typ": "access",
        },
        separators=(",", ":"),
        sort_keys=True,
    ).encode()
    encoded = _b64(payload)
    signature = hmac.new(settings.auth_secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}"


def verify_access_token(token: str) -> str:
    try:
        encoded, signature = token.split(".", 1)
        expected = hmac.new(get_settings().auth_secret.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        payload = json.loads(_unb64(encoded))
        if payload.get("typ") != "access" or int(payload["exp"]) <= int(datetime.now(timezone.utc).timestamp()):
            raise ValueError
        return str(payload["sub"])
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=401, detail={"code": "AUTH_INVALID", "message": "Sessão inválida ou expirada."}) from exc


def issue_session(db: Session, customer_id: str, device_id: str | None = None) -> dict:
    settings = get_settings()
    refresh = secrets.token_urlsafe(48)
    session = AuthSession(
        customer_id=customer_id,
        refresh_token_hash=digest(refresh),
        device_id=device_id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_days),
    )
    db.add(session)
    db.flush()
    return {
        "access_token": access_token(customer_id),
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
    }


def rotate_session(db: Session, refresh_token: str, device_id: str | None = None) -> dict:
    session = db.scalar(select(AuthSession).where(AuthSession.refresh_token_hash == digest(refresh_token)))
    now = datetime.now(timezone.utc)
    if session is None or session.revoked_at is not None or aware(session.expires_at) <= now:
        raise HTTPException(status_code=401, detail={"code": "REFRESH_INVALID", "message": "Refresh token inválido ou expirado."})
    session.revoked_at = now
    return issue_session(db, session.customer_id, device_id or session.device_id)


def revoke_session(db: Session, refresh_token: str) -> None:
    session = db.scalar(select(AuthSession).where(AuthSession.refresh_token_hash == digest(refresh_token)))
    if session and session.revoked_at is None:
        session.revoked_at = datetime.now(timezone.utc)
