import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import OnchainTransaction, WebhookEvent


class WebhookService:
    def __init__(self, db: Session):
        self.db = db

    def ingest_helius(self, payload: dict) -> WebhookEvent:
        signature = self._signature_from_payload(payload)
        event = WebhookEvent(
            provider="helius",
            event_type=payload.get("type") or payload.get("transactionType") or "transaction",
            signature=signature,
            payload=json.dumps(payload),
            processed=False,
        )
        self.db.add(event)
        self.db.flush()
        self.process_event(event)
        return event

    def process_event(self, event: WebhookEvent) -> None:
        event.error_message = None
        if event.signature:
            tx = self.db.scalar(select(OnchainTransaction).where(OnchainTransaction.signature == event.signature))
            if tx:
                tx.status = "confirmed"
                tx.confirmed_at = datetime.now(timezone.utc)
            else:
                event.error_message = "Transacao on-chain nao encontrada para a assinatura."
        else:
            event.error_message = "Webhook sem assinatura de transacao."
        event.processed = True
        event.processed_at = datetime.now(timezone.utc)

    @staticmethod
    def _signature_from_payload(payload: dict) -> str | None:
        signature = payload.get("signature") or payload.get("transactionSignature")
        transaction = payload.get("transaction")
        if signature is None and isinstance(transaction, dict):
            signature = transaction.get("signature")
        return signature
