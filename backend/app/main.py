import json
import logging
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router
from app.api.v1 import router as v1_router
from app.api.ledger_v1 import router as ledger_v1_router
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import engine
from app.models import entities  # noqa: F401


settings = get_settings()

app = FastAPI(title=settings.app_name, version="0.1.0")
logger = logging.getLogger("ito.api")

local_origin_regex = (
    r"^http://(localhost|127\.0\.0\.1|192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3})(:\d+)?$"
    if settings.environment.lower() in {"local", "test", "development"}
    else None
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ],
    allow_origin_regex=local_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid4())
    correlation_id = request.headers.get("x-correlation-id") or request_id
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = request_id
    response.headers["x-correlation-id"] = correlation_id
    logger.info(
        json.dumps(
            {
                "request_id": request_id,
                "correlation_id": correlation_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            }
        )
    )
    return response


@app.on_event("startup")
def on_startup() -> None:
    if settings.environment.lower() in {"production", "staging"}:
        if settings.auth_secret == "change-me-in-production" or settings.qr_signing_secret == "change-me-in-production":
            raise RuntimeError("Configure AUTH_SECRET e QR_SIGNING_SECRET fora do ambiente local.")
        if settings.helius_webhook_secret == "local-helius-secret":
            raise RuntimeError("Configure HELIUS_WEBHOOK_SECRET fora do ambiente local.")
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)


app.include_router(router)
app.include_router(v1_router)
app.include_router(ledger_v1_router)
