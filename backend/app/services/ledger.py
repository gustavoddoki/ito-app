import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    AccountBalance,
    Asset,
    AuditBatch,
    BusinessOperation,
    CreditLot,
    JournalEntry,
    JournalLine,
    LedgerAccount,
    LotConsumption,
    LoyaltyProgram,
    ReconciliationRun,
    WalletBalance,
)
from app.core.config import get_settings


def ledger_fail(code: str, message: str, status: int = 409) -> None:
    raise HTTPException(status_code=status, detail={"code": code, "message": message})


def stable_hash(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, separators=(",", ":"), sort_keys=True, default=str).encode()).hexdigest()


class LedgerService:
    """The only writer for journal lines and their derived balance cache."""

    def __init__(self, db: Session):
        self.db = db

    def ensure_asset(
        self,
        code: str,
        asset_type: str,
        *,
        decimals: int = 0,
        token_program: str | None = None,
        mint_address: str | None = None,
        status: str = "active",
    ) -> Asset:
        if not 0 <= decimals <= 18:
            ledger_fail("ASSET_DECIMALS_INVALID", "A quantidade de casas decimais deve estar entre 0 e 18.", 422)
        asset = self.db.scalar(select(Asset).where(Asset.code == code))
        if asset:
            if asset.decimals != decimals or asset.asset_type != asset_type:
                ledger_fail("ASSET_IMMUTABLE", "Tipo e casas decimais do ativo não podem ser alterados.")
            if mint_address and not asset.solana_mint_address:
                asset.solana_mint_address = mint_address
            return asset
        asset = Asset(
            code=code,
            asset_type=asset_type,
            decimals=decimals,
            token_program=token_program,
            solana_mint_address=mint_address,
            status=status,
        )
        self.db.add(asset)
        self.db.flush()
        return asset

    def ensure_program(self, program: LoyaltyProgram) -> Asset:
        asset = self.db.get(Asset, program.asset_id) if program.asset_id else None
        if asset is None:
            asset = self.ensure_asset(
                f"{program.token_symbol}:{program.id[:8]}",
                "merchant_token",
                token_program="token_2022",
                mint_address=program.mint_address,
                status="active" if program.status == "active" else "draft",
            )
            program.asset_id = asset.id
        for account_type in (
            "program_promotional_pool",
            "program_paid_credit_liability",
            "program_redemption_clearing",
            "program_redeemed",
            "program_expired",
            "program_refund_clearing",
            "program_conversion_pool",
            "program_treasury",
        ):
            self.account(
                asset,
                account_type,
                organization_id=program.organization_id,
                loyalty_program_id=program.id,
                allow_negative=account_type in {
                    "program_promotional_pool",
                    "program_paid_credit_liability",
                    "program_conversion_pool",
                },
            )
        return asset

    def account(
        self,
        asset: Asset,
        account_type: str,
        *,
        organization_id: str | None = None,
        loyalty_program_id: str | None = None,
        customer_id: str | None = None,
        allow_negative: bool = False,
    ) -> LedgerAccount:
        scope_key = ":".join(
            [organization_id or "-", loyalty_program_id or "-", customer_id or "-", asset.id, account_type]
        )
        account = self.db.scalar(select(LedgerAccount).where(LedgerAccount.scope_key == scope_key))
        if account:
            return account
        account = LedgerAccount(
            scope_key=scope_key,
            organization_id=organization_id,
            loyalty_program_id=loyalty_program_id,
            customer_id=customer_id,
            asset_id=asset.id,
            account_type=account_type,
            allow_negative=allow_negative,
        )
        self.db.add(account)
        self.db.flush()
        self.db.add(AccountBalance(account_id=account.id, balance=0))
        self.db.flush()
        return account

    def user_account(self, program: LoyaltyProgram, customer_id: str, account_type: str = "user_available") -> LedgerAccount:
        asset = self.ensure_program(program)
        return self.account(
            asset,
            account_type,
            organization_id=program.organization_id,
            loyalty_program_id=program.id,
            customer_id=customer_id,
        )

    def balance(self, account: LedgerAccount) -> int:
        value = self.db.scalar(select(AccountBalance.balance).where(AccountBalance.account_id == account.id))
        return int(value or 0)

    def user_balance(self, program: LoyaltyProgram, customer_id: str, account_type: str = "user_available") -> int:
        return self.balance(self.user_account(program, customer_id, account_type))

    def sync_wallet_cache(self, program: LoyaltyProgram, customer_id: str) -> None:
        legacy = self.db.scalar(
            select(WalletBalance).where(
                WalletBalance.customer_id == customer_id,
                WalletBalance.loyalty_program_id == program.id,
            )
        )
        if legacy is None:
            return
        legacy.balance = self.user_balance(program, customer_id)
        legacy.reserved_balance = self.user_balance(program, customer_id, "user_pending")
        legacy.version += 1

    def operation(
        self,
        *,
        operation_type: str,
        idempotency_key: str,
        request: dict,
        organization_id: str | None = None,
        loyalty_program_id: str | None = None,
        customer_id: str | None = None,
        external_reference: str | None = None,
        status: str = "pending",
    ) -> tuple[BusinessOperation, bool]:
        digest = stable_hash(request)
        if loyalty_program_id:
            self.db.scalar(
                select(LoyaltyProgram.id)
                .where(LoyaltyProgram.id == loyalty_program_id)
                .with_for_update()
            )
        existing = self.db.scalar(
            select(BusinessOperation).where(
                BusinessOperation.organization_id == organization_id,
                BusinessOperation.idempotency_key == idempotency_key,
            )
        )
        if existing:
            if existing.request_hash != digest:
                ledger_fail(
                    "IDEMPOTENCY_KEY_REUSED_WITH_DIFFERENT_PAYLOAD",
                    "A chave de idempotência já foi usada com outro conteúdo.",
                )
            return existing, False
        operation = BusinessOperation(
            operation_type=operation_type,
            organization_id=organization_id,
            loyalty_program_id=loyalty_program_id,
            customer_id=customer_id,
            external_reference=external_reference,
            idempotency_key=idempotency_key,
            request_hash=digest,
            status=status,
            metadata_json=json.dumps(request, separators=(",", ":"), sort_keys=True, default=str),
        )
        self.db.add(operation)
        self.db.flush()
        return operation, True

    def post(
        self,
        operation: BusinessOperation,
        entry_type: str,
        lines: list[tuple[LedgerAccount, int]],
        *,
        description: str | None = None,
        reversal_of: JournalEntry | None = None,
        complete: bool = True,
    ) -> JournalEntry:
        if len(lines) < 2 or any(not isinstance(amount, int) or amount == 0 for _, amount in lines):
            ledger_fail("LEDGER_LINES_INVALID", "Um lançamento exige ao menos duas linhas inteiras não nulas.", 422)
        totals: dict[str, int] = {}
        for account, amount in lines:
            totals[account.asset_id] = totals.get(account.asset_id, 0) + amount
        if any(total != 0 for total in totals.values()):
            ledger_fail("LEDGER_UNBALANCED", "O lançamento não está balanceado por ativo.", 422)
        if reversal_of and reversal_of.reversal_of_entry_id:
            ledger_fail("REVERSAL_INVALID", "Um lançamento de reversão não pode ser revertido novamente.")
        if reversal_of and self.db.scalar(
            select(JournalEntry.id).where(JournalEntry.reversal_of_entry_id == reversal_of.id)
        ):
            ledger_fail("ALREADY_REVERSED", "O lançamento já foi revertido.")

        sequence = int(self.db.scalar(select(func.coalesce(func.max(JournalEntry.sequence), 0))) or 0) + 1
        entry = JournalEntry(
            sequence=sequence,
            operation_id=operation.id,
            entry_type=entry_type,
            description=description,
            reversal_of_entry_id=reversal_of.id if reversal_of else None,
        )
        self.db.add(entry)
        self.db.flush()

        for account, amount in lines:
            cached = self.db.scalar(
                select(AccountBalance).where(AccountBalance.account_id == account.id).with_for_update()
            )
            if cached is None:
                cached = AccountBalance(account_id=account.id, balance=0)
                self.db.add(cached)
                self.db.flush()
            new_balance = int(cached.balance) + amount
            if new_balance < 0 and not account.allow_negative:
                ledger_fail("INSUFFICIENT_BALANCE", "Saldo insuficiente para concluir a operação.")
            self.db.add(
                JournalLine(
                    journal_entry_id=entry.id,
                    account_id=account.id,
                    asset_id=account.asset_id,
                    amount=amount,
                )
            )
            cached.balance = new_balance
            cached.version += 1
        if complete:
            operation.status = "completed"
            operation.completed_at = datetime.now(timezone.utc)
        self.db.flush()
        return entry

    def issue_lot(
        self,
        operation: BusinessOperation,
        program: LoyaltyProgram,
        customer_id: str,
        amount: int,
        lot_type: str,
        *,
        expires_at: datetime | None = None,
        refund_policy: str = "non_refundable",
        priority: int = 100,
        metadata: dict | None = None,
    ) -> CreditLot:
        if amount <= 0:
            ledger_fail("LOT_AMOUNT_INVALID", "O lote deve possuir valor positivo.", 422)
        asset = self.ensure_program(program)
        lot = CreditLot(
            operation_id=operation.id,
            loyalty_program_id=program.id,
            customer_id=customer_id,
            asset_id=asset.id,
            lot_type=lot_type,
            original_amount=amount,
            remaining_amount=amount,
            expires_at=expires_at,
            refund_policy=refund_policy,
            priority=priority,
            metadata_json=json.dumps(metadata or {"config_version": program.config_version}, separators=(",", ":")),
        )
        self.db.add(lot)
        self.db.flush()
        return lot

    def consume_lots(
        self,
        operation: BusinessOperation,
        program: LoyaltyProgram,
        customer_id: str,
        amount: int,
        *,
        refundable_only: bool = False,
    ) -> list[LotConsumption]:
        query = (
            select(CreditLot)
            .where(
                CreditLot.loyalty_program_id == program.id,
                CreditLot.customer_id == customer_id,
                CreditLot.status == "active",
                CreditLot.remaining_amount > 0,
                (CreditLot.expires_at.is_(None)) | (CreditLot.expires_at > datetime.now(timezone.utc)),
            )
            .order_by(CreditLot.priority, CreditLot.expires_at.asc().nullslast(), CreditLot.issued_at, CreditLot.id)
            .with_for_update()
        )
        if refundable_only:
            query = query.where(CreditLot.lot_type == "paid", CreditLot.refund_policy == "refundable")
        lots = self.db.scalars(query).all()
        remaining = amount
        consumptions: list[LotConsumption] = []
        for lot in lots:
            if remaining <= 0:
                break
            used = min(remaining, int(lot.remaining_amount))
            lot.remaining_amount = int(lot.remaining_amount) - used
            if not lot.remaining_amount:
                lot.status = "consumed"
            consumption = LotConsumption(
                redemption_operation_id=operation.id,
                credit_lot_id=lot.id,
                amount=used,
            )
            self.db.add(consumption)
            consumptions.append(consumption)
            remaining -= used
        if remaining:
            ledger_fail("LOT_BALANCE_MISMATCH", "Os lotes não cobrem o saldo solicitado.")
        self.db.flush()
        return consumptions

    def reverse_operation(self, original: BusinessOperation, *, idempotency_key: str) -> BusinessOperation:
        if original.status == "reversed":
            ledger_fail("ALREADY_REVERSED", "A operação já foi revertida.")
        reversal, created = self.operation(
            operation_type="reversal",
            idempotency_key=idempotency_key,
            request={"original_operation_id": original.id},
            organization_id=original.organization_id,
            loyalty_program_id=original.loyalty_program_id,
            customer_id=original.customer_id,
            external_reference=original.id,
        )
        if not created:
            return reversal
        entries = self.db.scalars(select(JournalEntry).where(JournalEntry.operation_id == original.id)).all()
        for entry in entries:
            lines = self.db.execute(
                select(LedgerAccount, JournalLine.amount)
                .join(JournalLine, JournalLine.account_id == LedgerAccount.id)
                .where(JournalLine.journal_entry_id == entry.id)
            ).all()
            self.post(
                reversal,
                "reversal",
                [(account, -int(amount)) for account, amount in lines],
                reversal_of=entry,
                complete=False,
            )
        reversal.status = "completed"
        reversal.completed_at = datetime.now(timezone.utc)
        original.status = "reversed"
        return reversal

    def rebuild_balances(self) -> dict[str, int]:
        calculated = {
            account_id: int(total)
            for account_id, total in self.db.execute(
                select(JournalLine.account_id, func.sum(JournalLine.amount)).group_by(JournalLine.account_id)
            ).all()
        }
        accounts = self.db.scalars(select(LedgerAccount)).all()
        for account in accounts:
            calculated.setdefault(account.id, 0)
            cached = self.db.get(AccountBalance, account.id)
            if cached is None:
                cached = AccountBalance(account_id=account.id)
                self.db.add(cached)
            cached.balance = calculated.get(account.id, 0)
            cached.version = (cached.version or 0) + 1
        self.db.flush()
        return calculated

    @staticmethod
    def canonical_entry(entry: JournalEntry, lines: list[tuple[LedgerAccount, JournalLine]]) -> str:
        payload = {
            "effective_at": entry.effective_at.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
            "entry_id": entry.id,
            "lines": sorted(
                [
                    {"account_ref": account.id, "amount": str(int(line.amount)), "asset_ref": line.asset_id}
                    for account, line in lines
                ],
                key=lambda item: (item["account_ref"], item["asset_ref"], item["amount"]),
            ),
            "operation_id": entry.operation_id,
            "sequence": entry.sequence,
        }
        return json.dumps(payload, separators=(",", ":"), sort_keys=True)

    @staticmethod
    def merkle_root(leaves: list[str]) -> str:
        if not leaves:
            ledger_fail("AUDIT_BATCH_EMPTY", "Não há lançamentos para auditar.", 422)
        level = [bytes.fromhex(leaf) for leaf in leaves]
        while len(level) > 1:
            if len(level) % 2:
                level.append(level[-1])
            level = [hashlib.sha256(level[i] + level[i + 1]).digest() for i in range(0, len(level), 2)]
        return level[0].hex()

    def build_audit_batch(self, first_sequence: int, last_sequence: int, program_id: str | None = None) -> AuditBatch:
        query = select(JournalEntry).where(
            JournalEntry.sequence >= first_sequence,
            JournalEntry.sequence <= last_sequence,
        )
        if program_id:
            query = query.join(BusinessOperation).where(BusinessOperation.loyalty_program_id == program_id)
        entries = self.db.scalars(query.order_by(JournalEntry.sequence)).all()
        leaves: list[str] = []
        for entry in entries:
            lines = self.db.execute(
                select(LedgerAccount, JournalLine)
                .join(JournalLine, JournalLine.account_id == LedgerAccount.id)
                .where(JournalLine.journal_entry_id == entry.id)
            ).all()
            leaves.append(hashlib.sha256(self.canonical_entry(entry, list(lines)).encode()).hexdigest())
        batch = AuditBatch(
            loyalty_program_id=program_id,
            first_sequence=entries[0].sequence if entries else first_sequence,
            last_sequence=entries[-1].sequence if entries else last_sequence,
            entry_count=len(entries),
            merkle_root=self.merkle_root(leaves),
            leaves_json=json.dumps(leaves, separators=(",", ":")),
            canonicalization_version=get_settings().canonicalization_version,
        )
        self.db.add(batch)
        self.db.flush()
        return batch

    @staticmethod
    def merkle_proof(leaves: list[str], index: int) -> list[dict[str, str]]:
        if index < 0 or index >= len(leaves):
            ledger_fail("AUDIT_LEAF_NOT_FOUND", "Folha não encontrada no lote.", 404)
        proof: list[dict[str, str]] = []
        level = [bytes.fromhex(leaf) for leaf in leaves]
        position = index
        while len(level) > 1:
            if len(level) % 2:
                level.append(level[-1])
            sibling = position - 1 if position % 2 else position + 1
            proof.append({"side": "left" if sibling < position else "right", "hash": level[sibling].hex()})
            level = [hashlib.sha256(level[i] + level[i + 1]).digest() for i in range(0, len(level), 2)]
            position //= 2
        return proof

    @staticmethod
    def verify_merkle_proof(leaf: str, proof: list[dict[str, str]], root: str) -> bool:
        digest = bytes.fromhex(leaf)
        for item in proof:
            sibling = bytes.fromhex(item["hash"])
            digest = hashlib.sha256(sibling + digest if item["side"] == "left" else digest + sibling).digest()
        return digest.hex() == root

    def reconcile_cache(self, program_id: str | None = None) -> ReconciliationRun:
        query = (
            select(LedgerAccount.id, AccountBalance.balance, func.coalesce(func.sum(JournalLine.amount), 0))
            .join(AccountBalance, AccountBalance.account_id == LedgerAccount.id)
            .outerjoin(JournalLine, JournalLine.account_id == LedgerAccount.id)
            .group_by(LedgerAccount.id, AccountBalance.balance)
        )
        if program_id:
            query = query.where(LedgerAccount.loyalty_program_id == program_id)
        differences = [
            {"account_id": account_id, "cached": int(cached), "journal": int(journal)}
            for account_id, cached, journal in self.db.execute(query).all()
            if int(cached) != int(journal)
        ]
        run = ReconciliationRun(
            reconciliation_type="ledger_cache",
            loyalty_program_id=program_id,
            completed_at=datetime.now(timezone.utc),
            status="mismatch" if differences else "matched",
            expected_value=0,
            actual_value=len(differences),
            difference=len(differences),
            details_json=json.dumps({"differences": differences}, separators=(",", ":")),
        )
        self.db.add(run)
        if differences and program_id:
            program = self.db.get(LoyaltyProgram, program_id)
            if program:
                program.settlement_paused = True
        self.db.flush()
        return run
