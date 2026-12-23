# ITO

[![CI](https://github.com/gustavoddoki/ito-app/actions/workflows/ci.yml/badge.svg)](https://github.com/gustavoddoki/ito-app/actions/workflows/ci.yml)

**[Experimentar a demo da carteira ITO](https://ito-wallet-demo.pages.dev/)**

MVP full-stack de fidelidade multiempresa. O backend usa PostgreSQL como fonte de verdade financeira e Solana Token-2022 como camada assíncrona de liquidação e auditoria; o frontend Next.js oferece as experiências B2C, B2B e administrativa.

A rota `/wallet` demonstra a experiência do consumidor com dados locais. Ela permite consultar benefícios por loja, simular cashback e resgate e conferir o extrato da sessão. A integração Solana fica no backend e tem um roteiro separado para demonstração na Devnet.

### Build da carteira para Cloudflare

Com Node.js 22 atualizado:

```bash
npm --prefix frontend ci
ITO_WALLET_DEMO=1 npm --prefix frontend run build
node frontend/scripts/stage-wallet-demo.mjs
```

No PowerShell, use `$env:ITO_WALLET_DEMO = "1"` antes de executar o build. O painel do Cloudflare Pages recebe a pasta `frontend/.next/ito-wallet-demo` por Direct Upload.

## Arquitetura financeira

- Ledger imutável de partida dobrada em `journal_entries` e `journal_lines`.
- Valores inteiros, ativos com decimais imutáveis e cache reconstruível em `account_balances`.
- Operações idempotentes com hash do request e bloqueio por programa.
- Créditos separados em lotes pagos, promocionais, cashback e conversão; consumo por prioridade/validade.
- Saldo disponível, reservado e materializado on-chain em contas distintas.
- Uma vault agregada por programa; ATA do cliente criada apenas sob demanda.
- Intents Solana persistidas antes do envio, outbox com retry/dead-letter e webhook Helius deduplicado.
- Settlement periódico preservando emissão/resgate/expiração/reembolso brutos e variação líquida.
- Raiz Merkle versionada para auditoria e prova por lançamento.
- Conciliação nunca sobrescreve o ledger com dados on-chain e pausa settlement em divergências.

`points_ledger` e `wallet_balances` permanecem somente como compatibilidade de leitura para as telas legadas. Escritas financeiras passam por `LedgerService`.

## Executar

Com Docker:

```bash
docker compose up --build
```

- App: `http://localhost:3000/wallet`
- API/OpenAPI: `http://localhost:8000/docs`
- PostgreSQL: `localhost:5432`

Backend local:

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Worker:

```bash
cd backend
python -m app.worker --once
python -m app.worker --interval 15
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

## API ledger-first

Os contratos novos ficam em `/v1`:

- empresas e programas: `/companies`, `/companies/{id}/programs`, `/programs/{id}/activate`;
- cashback: `/programs/{id}/cashback/issue`;
- pré-pago: `/programs/{id}/prepaid/purchase`, `/prepaid/refund`, `/prepaid/reserve-status`;
- conversão ITO: `/conversion-rules`, `/conversions/quote`, `/conversions/confirm`;
- resgate: `/redemptions`, `/{id}/confirm`, `/{id}/cancel`;
- carteira e lotes: `/me/balances`, `/users/{id}/programs/{id}/lots`;
- materialização lazy: `/users/{id}/programs/{id}/activate-onchain`;
- Solana: `/admin/solana-intents/{id}`, `/webhooks/helius/solana`;
- operação: `/admin/settlements`, `/admin/reconciliations`, `/admin/dead-letter`;
- auditoria: `/admin/audit-batches` e prova por entry.

Chamadas monetárias exigem `Idempotency-Key`. Consumidores usam Bearer token. Rotas de empresa validam o ator e o vínculo multi-tenant; rotas administrativas exigem `X-Admin-Key`.

## Solana e Helius

O padrão é `BLOCKCHAIN_MODE=simulated`. O modo real usa o bridge em `tools/solana-backend-bridge.ts` para Token-2022, vault, ATA lazy, settlement agregado, status de assinatura, saldo do fee payer e publicação da raiz de auditoria.

Variáveis principais:

```env
BLOCKCHAIN_MODE=solana
SOLANA_CLUSTER=devnet
HELIUS_RPC_URL=https://devnet.helius-rpc.com/
HELIUS_API_KEY=...
HELIUS_WEBHOOK_SECRET=...
SOLANA_FEE_PAYER_KEYPAIR=...
SETTLEMENT_INTERVAL_SECONDS=3600
FEE_PAYER_DAILY_LAMPORTS_LIMIT=10000000
FEE_PAYER_MINIMUM_BALANCE_LAMPORTS=50000000
SOLANA_ESTIMATED_FEE_LAMPORTS=5000
CANONICALIZATION_VERSION=1
OUTBOX_MAX_ATTEMPTS=10
```

Em staging/produção, a aplicação rejeita segredos default. Chaves reais devem ficar em KMS/HSM ou provedor de custódia; `backend/.keys` é somente para desenvolvimento.

## Verificação

Para demonstrar o ciclo de benefícios em Token-2022 na Devnet, use Node.js 22 atualizado e um keypair de teste com saldo de SOL da Devnet. O [faucet oficial](https://faucet.solana.com/) fornece SOL de teste.

```bash
npm --prefix tools ci
npm --prefix tools run demo:devnet -- /caminho/para/keypair-devnet.json
```

O roteiro cria um mint com precisão de zero casas decimais. Cada unidade equivale a um centavo de desconto. O cenário emite 750 unidades, queima 250 no resgate e verifica o saldo e a oferta final de 500 unidades diretamente na rede. A saída contém o endereço do mint e links das transações no Solana Explorer. A demonstração roda pelo terminal e a carteira web continua usando sua sessão de exemplo.

```bash
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest -q tests_ledger_architecture.py
python -m pytest -q tests_transactional_mvp.py
python -m pytest -q tests_smoke.py

cd ../frontend
npm run build

cd ../tools
npx tsc --noEmit --module nodenext --moduleResolution nodenext --target es2022 solana-backend-bridge.ts
```

`tests_ledger_architecture.py` cobre invariantes, rebuild do cache, idempotência, lotes pagos/promocionais, reembolso, conversão, expiração, concorrência, settlement, indisponibilidade da Solana, webhook, ATA lazy e prova Merkle. `tools/postgres_ledger_smoke.py` valida concorrência e settlement em PostgreSQL real; os triggers PostgreSQL rejeitam lançamentos desbalanceados e saldo protegido negativo no commit.

## Limites operacionais do piloto

- OTP ainda é local; integrar provedor de e-mail/SMS antes de produção.
- Custódia real e rotação de chaves dependem do provedor KMS/HSM escolhido.
- SQS/Kafka não são necessários no volume do piloto; a outbox PostgreSQL já mantém atomicidade e retry.
- Anchor, compressão e transferências livres entre usuários ficam fora do MVP.
