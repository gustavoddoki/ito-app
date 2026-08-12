import base64
import hashlib
import html
import ipaddress
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from typing import Protocol
from urllib.parse import parse_qs, urlparse

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import (
    Customer,
    FiscalClaim,
    FiscalValidationAttempt,
    LoyaltyProgram,
    OnchainTransaction,
    OrganizationFiscalIdentity,
    PointsLedger,
    RewardRule,
    WalletBalance,
)
from app.services.blockchain import BlockchainService
from app.services.loyalty import LoyaltyService
from app.services.wallet import WalletService


UF_BY_CODE = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}

FINAL_CLAIM_STATUSES = {"confirmed", "rejected"}
REPROCESSABLE_CLAIM_STATUSES = {"received", "validation_error", "approved"}


class FiscalClaimError(ValueError):
    def __init__(self, message: str, *, code: str = "invalid_fiscal_claim", status_code: int = 422):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


@dataclass(frozen=True)
class ParsedFiscalQR:
    raw_payload: str
    access_key: str
    issuer_cnpj: str
    uf: str
    document_model: str
    environment: str
    source_url_host: str


@dataclass(frozen=True)
class FiscalValidationResult:
    status: str
    issuer_cnpj: str | None = None
    total_amount_cents: int | None = None
    issued_at: datetime | None = None
    consumer_cpf: str | None = None
    http_status: int | None = None
    error_code: str | None = None
    evidence: str | None = None


class StateFiscalAdapter(Protocol):
    name: str

    def supports(self, uf: str) -> bool: ...

    def validate(self, parsed: ParsedFiscalQR, qr_payload: str) -> FiscalValidationResult: ...


def only_digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def access_key_digit(access_key_without_digit: str) -> str:
    weight = 2
    total = 0
    for character in reversed(access_key_without_digit):
        total += int(character) * weight
        weight = 2 if weight == 9 else weight + 1
    remainder = total % 11
    digit = 11 - remainder
    return "0" if digit >= 10 else str(digit)


def valid_access_key(access_key: str) -> bool:
    return len(access_key) == 44 and access_key.isdigit() and access_key_digit(access_key[:43]) == access_key[43]


class FiscalQRParser:
    ACCESS_KEY_NAMES = {"chnfe", "chave", "access_key", "invoice_key"}

    @classmethod
    def parse(cls, payload: str) -> ParsedFiscalQR:
        raw = (payload or "").strip()
        if not raw:
            raise FiscalClaimError("QR fiscal vazio.", code="empty_qr")
        if len(raw) > 4096:
            raise FiscalClaimError("QR fiscal excede o tamanho permitido.", code="oversized_qr")

        parsed_url = urlparse(raw)
        if parsed_url.scheme.lower() != "https" or not parsed_url.hostname:
            raise FiscalClaimError("O QR deve conter uma URL fiscal HTTPS valida.", code="invalid_qr_url")
        if parsed_url.username or parsed_url.password:
            raise FiscalClaimError("URL fiscal com credenciais nao e permitida.", code="invalid_qr_url")

        query = parse_qs(parsed_url.query, keep_blank_values=False)
        lowered = {key.lower(): value for key, value in query.items()}
        access_key = None
        for key in cls.ACCESS_KEY_NAMES:
            values = lowered.get(key)
            if values:
                access_key = only_digits(values[0])
                break
        p_values = lowered.get("p")
        if access_key is None and p_values:
            access_key = only_digits(p_values[0].split("|")[0])
        if not access_key or not valid_access_key(access_key):
            raise FiscalClaimError("Chave fiscal invalida.", code="invalid_access_key")

        uf = UF_BY_CODE.get(access_key[:2])
        if not uf:
            raise FiscalClaimError("UF da chave fiscal nao reconhecida.", code="invalid_uf")
        model = access_key[20:22]
        if model != "65":
            raise FiscalClaimError("Somente NFC-e modelo 65 e aceita.", code="unsupported_document_model")

        environment = "production"
        if p_values:
            parts = p_values[0].split("|")
            if len(parts) >= 3 and parts[2] == "2":
                environment = "homologation"
        tp_amb = (lowered.get("tpamb") or [None])[0]
        if tp_amb == "2":
            environment = "homologation"

        return ParsedFiscalQR(
            raw_payload=raw,
            access_key=access_key,
            issuer_cnpj=access_key[6:20],
            uf=uf,
            document_model=model,
            environment=environment,
            source_url_host=(parsed_url.hostname or "").lower().rstrip("."),
        )


class FiscalPayloadCipher:
    def __init__(self) -> None:
        settings = get_settings()
        secret = settings.fiscal_payload_encryption_key
        if not secret:
            if settings.environment.lower() in {"production", "prod"}:
                raise RuntimeError("Configure FISCAL_PAYLOAD_ENCRYPTION_KEY em producao.")
            secret = "local-development-fiscal-payload-key"
        key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
        self.fernet = Fernet(key)
        self.personal_id_salt = hashlib.sha256((secret + ":personal-id").encode("utf-8")).digest()

    def encrypt(self, value: str) -> str:
        return self.fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, value: str | None) -> str:
        if not value:
            raise FiscalClaimError("Payload fiscal indisponivel para validacao.", code="missing_qr_payload")
        try:
            return self.fernet.decrypt(value.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise FiscalClaimError("Payload fiscal nao pode ser decifrado.", code="invalid_qr_payload") from exc

    def hash_personal_id(self, value: str) -> str:
        return hashlib.sha256(self.personal_id_salt + only_digits(value).encode("ascii")).hexdigest()


class FixtureFiscalAdapter:
    """Deterministic local adapter. It is refused outside local/test environments."""

    name = "fixture"

    def __init__(self) -> None:
        settings = get_settings()
        if settings.environment.lower() in {"production", "prod"}:
            raise RuntimeError("O adaptador fixture nao pode ser usado em producao.")

    def supports(self, uf: str) -> bool:
        return uf == get_settings().fiscal_pilot_uf.upper()

    def validate(self, parsed: ParsedFiscalQR, qr_payload: str) -> FiscalValidationResult:
        query = {key.lower(): values for key, values in parse_qs(urlparse(qr_payload).query).items()}
        status = (query.get("fixturestatus") or ["authorized"])[0].lower()
        if status == "error":
            return FiscalValidationResult(status="error", error_code="fixture_unavailable", evidence="fixture:error")
        if status in {"cancelled", "not_found", "denied"}:
            return FiscalValidationResult(status=status, issuer_cnpj=parsed.issuer_cnpj, evidence=f"fixture:{status}")

        amount_raw = (query.get("fixtureamount") or ["1000"])[0]
        try:
            amount_cents = int(amount_raw)
        except ValueError:
            return FiscalValidationResult(status="error", error_code="invalid_fixture_amount")
        issued_raw = (query.get("fixtureissuedat") or [datetime.now(timezone.utc).isoformat()])[0]
        try:
            issued_at = datetime.fromisoformat(issued_raw.replace("Z", "+00:00"))
        except ValueError:
            issued_at = datetime.now(timezone.utc)
        return FiscalValidationResult(
            status="authorized",
            issuer_cnpj=(query.get("fixturecnpj") or [parsed.issuer_cnpj])[0],
            total_amount_cents=amount_cents,
            issued_at=issued_at,
            consumer_cpf=(query.get("fixturecpf") or [None])[0],
            http_status=200,
            evidence=f"fixture:authorized:{amount_cents}",
        )


class NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class PublicNFCePortalAdapter:
    name = "public_nfce_portal"
    allowed_hosts: set[str] = set()
    supported_uf = ""

    def supports(self, uf: str) -> bool:
        return uf == self.supported_uf

    @classmethod
    def _assert_safe_url(cls, qr_payload: str) -> None:
        parsed = urlparse(qr_payload)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme.lower() != "https" or host not in cls.allowed_hosts or parsed.port not in {None, 443}:
            raise FiscalClaimError("Host fiscal nao permitido para SP.", code="unsafe_fiscal_host")
        addresses = {item[4][0] for item in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
        if not addresses:
            raise FiscalClaimError("Host fiscal sem endereco valido.", code="unsafe_fiscal_host")
        for address in addresses:
            ip = ipaddress.ip_address(address)
            if not ip.is_global:
                raise FiscalClaimError("Host fiscal resolveu para rede nao publica.", code="unsafe_fiscal_host")

    @staticmethod
    def _plain_text(payload: str) -> str:
        text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", payload)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        return re.sub(r"\s+", " ", html.unescape(text)).strip()

    def validate(self, parsed: ParsedFiscalQR, qr_payload: str) -> FiscalValidationResult:
        try:
            self._assert_safe_url(qr_payload)
            request = urllib.request.Request(
                qr_payload,
                headers={"User-Agent": "Mozilla/5.0 fiscal-validation/1.0", "Accept": "text/html"},
                method="GET",
            )
            opener = urllib.request.build_opener(NoRedirectHandler())
            with opener.open(request, timeout=get_settings().fiscal_validation_timeout_seconds) as response:
                if response.status != 200:
                    return FiscalValidationResult(status="error", http_status=response.status, error_code="unexpected_http_status")
                body = response.read(1_000_001)
                if len(body) > 1_000_000:
                    return FiscalValidationResult(status="error", http_status=200, error_code="response_too_large")
        except FiscalClaimError:
            raise
        except urllib.error.HTTPError as exc:
            return FiscalValidationResult(status="error", http_status=exc.code, error_code="http_error")
        except (urllib.error.URLError, TimeoutError, socket.timeout, OSError):
            return FiscalValidationResult(status="error", error_code="source_unavailable")

        text = self._plain_text(body.decode("utf-8", errors="replace"))
        lowered = text.lower()
        evidence = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if "cancelada" in lowered or "documento cancelado" in lowered:
            return FiscalValidationResult(status="cancelled", http_status=200, evidence=evidence)
        if "não encontrada" in lowered or "nao encontrada" in lowered or "documento inexistente" in lowered:
            return FiscalValidationResult(status="not_found", http_status=200, evidence=evidence)
        if "autorizada" not in lowered and "protocolo de autorização" not in lowered and "protocolo de autorizacao" not in lowered:
            return FiscalValidationResult(status="error", http_status=200, error_code="unrecognized_response", evidence=evidence)

        cnpj_match = re.search(r"CNPJ\s*:?\s*([0-9./-]{14,18})", text, re.IGNORECASE)
        cpf_match = re.search(r"CPF\s*:?\s*([0-9.-]{11,14})", text, re.IGNORECASE)
        amount_match = re.search(r"Valor\s+(?:total|a pagar)\s*(?:R\$)?\s*:?\s*([0-9.]+,[0-9]{2})", text, re.IGNORECASE)
        issued_match = re.search(r"(?:Emiss[aã]o|Data de emiss[aã]o)\s*:?\s*(\d{2}/\d{2}/\d{4})(?:\s+(\d{2}:\d{2}:\d{2}))?", text, re.IGNORECASE)
        amount_cents = None
        if amount_match:
            try:
                amount_cents = int(Decimal(amount_match.group(1).replace(".", "").replace(",", ".")) * 100)
            except (InvalidOperation, ValueError):
                amount_cents = None
        issued_at = None
        if issued_match:
            value = f"{issued_match.group(1)} {issued_match.group(2) or '00:00:00'}"
            issued_at = datetime.strptime(value, "%d/%m/%Y %H:%M:%S").replace(tzinfo=timezone(timedelta(hours=-3)))
        return FiscalValidationResult(
            status="authorized",
            issuer_cnpj=only_digits(cnpj_match.group(1)) if cnpj_match else parsed.issuer_cnpj,
            total_amount_cents=amount_cents,
            issued_at=issued_at,
            consumer_cpf=only_digits(cpf_match.group(1)) if cpf_match else None,
            http_status=200,
            evidence=evidence,
        )


class SaoPauloFiscalAdapter(PublicNFCePortalAdapter):
    name = "sefaz_sp_public_qr"
    allowed_hosts = {"www.nfce.fazenda.sp.gov.br", "nfce.fazenda.sp.gov.br"}
    supported_uf = "SP"


class ParanaFiscalAdapter(PublicNFCePortalAdapter):
    name = "sefa_pr_public_qr"
    allowed_hosts = {"www.fazenda.pr.gov.br", "fazenda.pr.gov.br"}
    supported_uf = "PR"


def default_adapter_for(uf: str) -> StateFiscalAdapter | None:
    settings = get_settings()
    if uf != settings.fiscal_pilot_uf.upper():
        return None
    if settings.fiscal_validation_mode.lower() == "fixture":
        return FixtureFiscalAdapter()
    if settings.fiscal_validation_mode.lower() == "remote" and uf == "PR":
        return ParanaFiscalAdapter()
    if settings.fiscal_validation_mode.lower() == "remote" and uf == "SP":
        return SaoPauloFiscalAdapter()
    return None


def aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class FiscalClaimService:
    def __init__(self, db: Session, adapter: StateFiscalAdapter | None = None):
        self.db = db
        self.settings = get_settings()
        self.cipher = FiscalPayloadCipher()
        self.adapter = adapter

    @staticmethod
    def public_claim(claim: FiscalClaim, *, idempotent: bool = False) -> dict:
        masked_key = f"{claim.access_key[:4]}...{claim.access_key[-4:]}"
        labels = {
            "received": "Em analise",
            "validating": "Em analise",
            "validation_error": "Em analise",
            "pending_review": "Precisa de revisao",
            "approved": "Aprovada",
            "mint_pending": "Aprovada",
            "confirmed": "Pontos disponiveis",
            "rejected": "Nao aprovada",
        }
        return {
            "claim_id": claim.id,
            "status": claim.status,
            "status_label": labels.get(claim.status, claim.status),
            "access_key_masked": masked_key,
            "organization_id": claim.organization_id,
            "loyalty_program_id": claim.loyalty_program_id,
            "issuer_cnpj_masked": f"{claim.issuer_cnpj[:2]}.***.***/****-{claim.issuer_cnpj[-2:]}",
            "uf": claim.uf,
            "total_amount_cents": claim.total_amount_cents,
            "issued_at": claim.issued_at,
            "points_amount": claim.points_amount,
            "rejection_code": claim.rejection_code,
            "rejection_reason": claim.rejection_reason,
            "submitted_at": claim.submitted_at,
            "confirmed_at": claim.confirmed_at,
            "idempotent": idempotent,
        }

    def submit(
        self,
        *,
        customer: Customer,
        qr_payload: str,
        source_ip: str | None,
        device_fingerprint: str | None,
    ) -> tuple[FiscalClaim, bool]:
        parsed = FiscalQRParser.parse(qr_payload)
        existing = self.db.scalar(select(FiscalClaim).where(FiscalClaim.access_key == parsed.access_key))
        if existing:
            if existing.customer_id != customer.id:
                raise FiscalClaimError("Esta nota ja foi enviada por outra conta.", code="already_claimed", status_code=409)
            return existing, True

        identity = self.db.scalar(
            select(OrganizationFiscalIdentity).where(
                OrganizationFiscalIdentity.cnpj == parsed.issuer_cnpj,
                OrganizationFiscalIdentity.active.is_(True),
            )
        )
        status = "received"
        rejection_code = None
        rejection_reason = None
        if parsed.environment != "production":
            status, rejection_code, rejection_reason = "rejected", "homologation", "Nota emitida em ambiente de homologacao."
        elif identity is None:
            status, rejection_code, rejection_reason = "rejected", "cnpj_not_participating", "Empresa ainda nao participa deste programa."

        today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        month = today.replace(day=1)
        daily_count = self.db.scalar(select(func.count(FiscalClaim.id)).where(FiscalClaim.customer_id == customer.id, FiscalClaim.submitted_at >= today)) or 0
        monthly_count = self.db.scalar(select(func.count(FiscalClaim.id)).where(FiscalClaim.customer_id == customer.id, FiscalClaim.submitted_at >= month)) or 0
        device_count = 0
        if device_fingerprint:
            device_count = self.db.scalar(
                select(func.count(FiscalClaim.id)).where(
                    FiscalClaim.device_fingerprint == device_fingerprint,
                    FiscalClaim.submitted_at >= today,
                )
            ) or 0

        risk_score = min(int(daily_count) * 5 + int(device_count) * 3, 100)
        if status == "received" and int(daily_count) >= self.settings.fiscal_daily_claim_limit:
            status, rejection_code, rejection_reason = "rejected", "daily_limit", "Limite diario de notas atingido."
        elif status == "received" and int(monthly_count) >= self.settings.fiscal_monthly_claim_limit:
            status, rejection_code, rejection_reason = "rejected", "monthly_limit", "Limite mensal de notas atingido."
        elif status == "received" and int(device_count) >= self.settings.fiscal_device_daily_limit:
            status, rejection_code, rejection_reason = "pending_review", "device_limit", "Nota enviada para revisao de seguranca."

        claim = FiscalClaim(
            access_key=parsed.access_key,
            access_key_hash=hashlib.sha256(parsed.access_key.encode("ascii")).hexdigest(),
            encrypted_qr_payload=self.cipher.encrypt(parsed.raw_payload),
            customer_id=customer.id,
            organization_id=identity.organization_id if identity else None,
            loyalty_program_id=identity.loyalty_program_id if identity else None,
            issuer_cnpj=parsed.issuer_cnpj,
            uf=parsed.uf,
            document_model=parsed.document_model,
            environment=parsed.environment,
            source_url_host=parsed.source_url_host,
            status=status,
            risk_score=risk_score,
            rejection_code=rejection_code,
            rejection_reason=rejection_reason,
            device_fingerprint=device_fingerprint,
            source_ip=source_ip,
        )
        self.db.add(claim)
        self.db.flush()
        return claim, False

    def _record_attempt(self, claim: FiscalClaim, adapter_name: str, result: FiscalValidationResult) -> None:
        claim.validation_attempts += 1
        evidence_hash = hashlib.sha256((result.evidence or "").encode("utf-8")).hexdigest() if result.evidence else None
        self.db.add(
            FiscalValidationAttempt(
                fiscal_claim_id=claim.id,
                adapter=adapter_name,
                attempt_number=claim.validation_attempts,
                result=result.status,
                http_status=result.http_status,
                error_code=result.error_code,
                evidence_hash=evidence_hash,
                finished_at=datetime.now(timezone.utc),
            )
        )

    def _reject(self, claim: FiscalClaim, code: str, reason: str, fiscal_status: str | None = None) -> FiscalClaim:
        claim.status = "rejected"
        claim.fiscal_status = fiscal_status
        claim.rejection_code = code
        claim.rejection_reason = reason
        claim.validated_at = datetime.now(timezone.utc)
        claim.encrypted_qr_payload = None
        return claim

    def _active_rule(self, program_id: str) -> RewardRule | None:
        rules = self.db.scalars(
            select(RewardRule).where(RewardRule.loyalty_program_id == program_id, RewardRule.active.is_(True)).order_by(RewardRule.created_at)
        ).all()
        for rule in rules:
            if rule.rule_type in {"fiscal_fixed", "fiscal_proportional", "fiscal_tier"}:
                return rule
        return None

    @staticmethod
    def _calculate_points(rule: RewardRule, total_amount_cents: int) -> int:
        if rule.min_spend_amount_cents is not None and total_amount_cents < rule.min_spend_amount_cents:
            return 0
        if rule.rule_type == "fiscal_proportional":
            if not rule.spend_amount or rule.spend_amount <= 0:
                raise FiscalClaimError("Regra fiscal proporcional invalida.", code="invalid_reward_rule")
            points = (total_amount_cents // rule.spend_amount) * rule.points_amount
        else:
            points = rule.points_amount
        if rule.max_points_per_invoice is not None:
            points = min(points, rule.max_points_per_invoice)
        return max(points, 0)

    def process(self, claim: FiscalClaim) -> FiscalClaim:
        if claim.status not in REPROCESSABLE_CLAIM_STATUSES:
            return claim
        if claim.status == "approved":
            return self._mint(claim)

        claim.status = "validating"
        qr_payload = self.cipher.decrypt(claim.encrypted_qr_payload)
        parsed = FiscalQRParser.parse(qr_payload)
        adapter = self.adapter or default_adapter_for(claim.uf)
        if adapter is None or not adapter.supports(claim.uf):
            claim.status = "pending_review"
            claim.rejection_code = "unsupported_state"
            claim.rejection_reason = "UF ainda nao suportada automaticamente."
            return claim

        try:
            result = adapter.validate(parsed, qr_payload)
        except FiscalClaimError as exc:
            result = FiscalValidationResult(status="error", error_code=exc.code, evidence=str(exc))
        self._record_attempt(claim, adapter.name, result)

        if result.status == "error":
            claim.status = "validation_error" if claim.validation_attempts < self.settings.fiscal_validation_max_attempts else "pending_review"
            claim.rejection_code = result.error_code or "validation_error"
            claim.rejection_reason = "Consulta fiscal indisponivel; a nota sera reprocessada." if claim.status == "validation_error" else "Consulta fiscal inconclusiva; revisao necessaria."
            claim.next_attempt_at = (
                datetime.now(timezone.utc) + timedelta(seconds=min(30 * (2 ** (claim.validation_attempts - 1)), 900))
                if claim.status == "validation_error"
                else None
            )
            return claim
        if result.status in {"cancelled", "denied", "not_found"}:
            return self._reject(claim, result.status, "Nota cancelada, denegada ou nao encontrada.", result.status)
        if result.status != "authorized":
            return self._reject(claim, "invalid_fiscal_status", "Situacao fiscal nao autorizada.", result.status)
        if only_digits(result.issuer_cnpj) != claim.issuer_cnpj:
            return self._reject(claim, "issuer_mismatch", "CNPJ consultado diverge da chave fiscal.", result.status)
        if result.total_amount_cents is None or result.total_amount_cents < 0:
            claim.status = "pending_review"
            claim.rejection_code = "missing_total_amount"
            claim.rejection_reason = "Valor da nota nao pode ser confirmado automaticamente."
            return claim
        if result.issued_at is None:
            claim.status = "pending_review"
            claim.rejection_code = "missing_issue_date"
            claim.rejection_reason = "Data da nota nao pode ser confirmada automaticamente."
            return claim

        rule = self._active_rule(claim.loyalty_program_id or "")
        if rule is None:
            return self._reject(claim, "missing_reward_rule", "Programa sem regra fiscal ativa.", result.status)
        if aware(result.issued_at) > datetime.now(timezone.utc) + timedelta(minutes=5):
            return self._reject(claim, "future_invoice", "Data da nota esta no futuro.", result.status)
        if aware(result.issued_at) < datetime.now(timezone.utc) - timedelta(days=rule.submission_window_days):
            return self._reject(claim, "expired_invoice", "Prazo para enviar esta nota terminou.", result.status)

        customer = self.db.get(Customer, claim.customer_id)
        if rule.requires_cpf:
            fiscal_cpf_hash = self.cipher.hash_personal_id(result.consumer_cpf) if result.consumer_cpf else None
            if not customer or not customer.cpf_hash or fiscal_cpf_hash != customer.cpf_hash:
                return self._reject(claim, "cpf_mismatch", "CPF da nota nao corresponde a conta.", result.status)

        points = self._calculate_points(rule, result.total_amount_cents)
        if points <= 0:
            return self._reject(claim, "minimum_amount", "Nota abaixo do valor minimo da campanha.", result.status)

        claim.total_amount_cents = result.total_amount_cents
        claim.issued_at = result.issued_at
        claim.fiscal_status = result.status
        claim.points_amount = points
        claim.status = "approved"
        claim.validated_at = datetime.now(timezone.utc)
        claim.rejection_code = None
        claim.rejection_reason = None
        claim.next_attempt_at = None
        claim.encrypted_qr_payload = None
        return self._mint(claim)

    def _mint(self, claim: FiscalClaim) -> FiscalClaim:
        if claim.ledger_id:
            ledger = self.db.get(PointsLedger, claim.ledger_id)
            if ledger and ledger.status == "confirmed":
                claim.status = "confirmed"
                claim.confirmed_at = ledger.created_at
            return claim
        if not claim.loyalty_program_id or not claim.points_amount:
            return self._reject(claim, "invalid_approval", "Aprovacao sem programa ou pontuacao.")
        if not self.settings.fiscal_mint_enabled:
            claim.status = "approved"
            claim.rejection_code = "mint_paused"
            claim.rejection_reason = "Emissao de pontos pausada pela operacao."
            return claim

        program = self.db.get(LoyaltyProgram, claim.loyalty_program_id)
        customer = self.db.get(Customer, claim.customer_id)
        if not program or not customer:
            return self._reject(claim, "missing_relationship", "Cliente ou programa nao encontrado.")
        claim.rejection_code = None
        claim.rejection_reason = None
        LoyaltyService(self.db).enforce_daily_limits(
            program_id=program.id,
            customer_id=customer.id,
            points_amount=claim.points_amount,
        )
        wallets = WalletService(self.db)
        wallets.join_program(customer, program)
        from app.services.economy import EconomyService

        operation = EconomyService(self.db).issue_credit(
            program=program,
            customer=customer,
            amount=claim.points_amount,
            lot_type="cashback",
            external_reference=claim.access_key_hash,
            idempotency_key=f"fiscal:{claim.access_key_hash}",
        )
        ledger = PointsLedger(
            loyalty_program_id=program.id,
            customer_id=customer.id,
            event_type="earn",
            points_amount=claim.points_amount,
            status="confirmed",
            idempotency_key=f"fiscal-ledger:{claim.access_key_hash}",
            transaction_type="CASHBACK_CREDIT",
            reference_type="fiscal_claim",
            reference_id=claim.id,
            direction="credit",
            source_ip=claim.source_ip,
            device_fingerprint=claim.device_fingerprint,
        )
        self.db.add(ledger)
        self.db.flush()
        claim.ledger_id = ledger.id
        claim.onchain_transaction_id = None
        claim.status = "confirmed"
        claim.confirmed_at = datetime.now(timezone.utc)
        return claim

    def sync_mint(self, claim: FiscalClaim) -> FiscalClaim:
        if claim.status != "mint_pending" or not claim.onchain_transaction_id or not claim.ledger_id:
            return claim
        tx = self.db.get(OnchainTransaction, claim.onchain_transaction_id)
        ledger = self.db.get(PointsLedger, claim.ledger_id)
        if not tx or not ledger:
            return claim
        if tx.status == "failed":
            ledger.status = "failed"
            claim.status = "pending_review"
            claim.rejection_code = "mint_failed"
            claim.rejection_reason = "Falha ao emitir os pontos; revisao necessaria."
        elif tx.status == "confirmed":
            program = self.db.get(LoyaltyProgram, claim.loyalty_program_id)
            customer = self.db.get(Customer, claim.customer_id)
            if program and customer:
                WalletService(self.db).add_balance(customer, program, claim.points_amount or 0, tx.signature)
                ledger.status = "confirmed"
                claim.status = "confirmed"
                claim.confirmed_at = datetime.now(timezone.utc)
        return claim

    def admin_decide(
        self,
        claim: FiscalClaim,
        *,
        decision: str,
        reason: str,
        total_amount_cents: int | None = None,
        points_amount: int | None = None,
    ) -> FiscalClaim:
        result = FiscalValidationResult(status=f"admin_{decision}", evidence=reason)
        self._record_attempt(claim, "admin_review", result)
        if decision == "rejected":
            return self._reject(claim, "admin_rejected", reason, claim.fiscal_status)
        if decision != "approved":
            raise FiscalClaimError("Decisao administrativa invalida.", code="invalid_admin_decision")
        if not claim.loyalty_program_id:
            raise FiscalClaimError("Nota sem programa participante.", code="missing_program")
        rule = self._active_rule(claim.loyalty_program_id)
        if points_amount is None:
            if total_amount_cents is None or rule is None:
                raise FiscalClaimError("Informe valor ou pontos para aprovar a nota.", code="missing_review_values")
            points_amount = self._calculate_points(rule, total_amount_cents)
        if points_amount <= 0:
            raise FiscalClaimError("Pontos da aprovacao devem ser positivos.", code="invalid_review_points")
        claim.total_amount_cents = total_amount_cents if total_amount_cents is not None else claim.total_amount_cents
        claim.points_amount = points_amount
        claim.fiscal_status = "authorized_by_review"
        claim.status = "approved"
        claim.validated_at = datetime.now(timezone.utc)
        claim.rejection_code = None
        claim.rejection_reason = None
        claim.encrypted_qr_payload = None
        return self._mint(claim)
