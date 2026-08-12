# Auditoria de aceite — Ledger e Solana do MVP ITO

Data: 2026-07-16

| # | Critério | Estado | Evidência principal |
|---|---|---|---|
| 1 | Nenhuma operação altera saldo diretamente | Aprovado | `LedgerService.post`; caches `account_balances` e `wallet_balances` são derivados. |
| 2 | Lançamentos balanceados | Aprovado | Validação no serviço, trigger PostgreSQL deferred e testes por entry/asset. |
| 3 | Cashback duplicado não duplica saldo | Aprovado | `business_operations.idempotency_key` + request hash. |
| 4 | Resgates concorrentes sem saldo negativo | Aprovado | Lock do programa, cache protegido e `postgres_ledger_smoke.py`. |
| 5 | Crédito pago e bônus separados | Aprovado | `credit_lots` com tipos `paid` e `promotional`. |
| 6 | Resgate identifica lotes | Aprovado | `lot_consumptions` referencia operação de resgate e lote. |
| 7 | Estorno preserva histórico | Aprovado | Nova entry ligada por `reversal_of_entry_id`; original imutável. |
| 8 | Opera sem Solana | Aprovado | Ledger confirma antes da integração; teste `rpc down`. |
| 9 | Outbox retoma processamento | Aprovado | Backoff, retry, dead-letter e teste de recuperação. |
| 10 | Ledger agregado reconcilia com vault | Aprovado | `SettlementBatch.ledger_closing_balance` e `reconcile_settlements`. |
| 11 | Transação Solana possui intent | Aprovado | Settlement/auditoria persistem `solana_transaction_intents` antes da outbox. |
| 12 | Webhook duplicado não duplica efeito | Aprovado | Unique por assinatura/instrução/tipo e worker idempotente. |
| 13 | Audit batch gera e valida prova Merkle | Aprovado | Canonicalização versionada, root, proof e verificação testada. |
| 14 | Nenhum dado pessoal on-chain | Aprovado | Payloads contêm endereços, IDs opacos, valores e hashes; documento de empresa é HMAC no cadastro novo. |
| 15 | ATA criada sob demanda | Aprovado | `join_program` não cria ATA; `activate_onchain` cria explicitamente. |
| 16 | Fee payer limitado e monitorado | Aprovado | Saldo mínimo, orçamento diário, fee por intent e métrica acumulada. |
| 17 | Ledger reconstruível | Aprovado | Teste apaga `account_balances` e recompõe exatamente por journal lines. |
| 18 | Divergência bloqueia settlement | Aprovado | Reconciliação marca programa com `settlement_paused`. |
| 19 | Ações administrativas críticas auditadas | Aprovado | Criação/configuração/pausa, emissão ITO, reversão, reconciliação, retry e audit batch geram `AuditLog`. |
| 20 | Testes de concorrência passam | Aprovado | PostgreSQL real: resgate/resgate, conversão/conversão, refund/resgate e expiração/resgate. |

## Verificações executadas

- `tests_ledger_architecture.py`: 5 aprovados.
- `tests_transactional_mvp.py`: 5 aprovados.
- `tests_smoke.py`: 12 aprovados.
- Alembic do zero em SQLite e PostgreSQL 16: revisão `b9d4c6f71a20`.
- `tools/postgres_ledger_smoke.py`: invariantes, concorrência, rebuild, settlement e Merkle aprovados.
- `tools/postgres_concurrency_suite.py`: todos os pares concorrentes obrigatórios aprovados.
- Bridge TypeScript: typecheck aprovado.
- Frontend Next.js: build de produção aprovado.

## Dependências externas antes de produção

- Executar o mesmo fluxo contra local validator/devnet com credenciais do ambiente.
- Substituir keypairs locais por signer KMS/HSM e validar rotação/multisig.
- Integrar OTP real e configurar alertas na plataforma de observabilidade escolhida.
- Validar tratamento jurídico, contábil, tributário e política de reserva do crédito pago.
