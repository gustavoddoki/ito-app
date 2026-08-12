# Auditoria de aceite: QR fiscal

Data: 10 de julho de 2026

Escopo auditado: `projeto_fidelidade_qr_fiscal_goal.md`, com Curitiba/Parana como UF piloto definida posteriormente pelo usuario.

## Resultado

**Implementacao tecnica concluida para o MVP piloto em Curitiba.**

O ambiente local esta configurado com `pilot_uf=PR`, `validation_mode=remote`, adaptador `sefa_pr_public_qr`, worker ativo e mint habilitado. Minutas juridicas ainda precisam de revisao profissional antes de um piloto externo com usuarios reais.

## Criterios de aceite

1. **Scan apenas do QR oficial:** atendido por `POST /fiscal-claims/scan` e pelo leitor mobile.
2. **Sem nonce promocional:** atendido; `FiscalQRParser` usa a chave fiscal do QR e o fluxo fiscal nao consulta `qr_codes`.
3. **Validacao local da chave:** atendido; formato, HTTPS, 44 digitos, digito verificador, UF, modelo 65 e ambiente sao validados antes da consulta.
4. **Associacao automatica do CNPJ:** atendido por `organization_fiscal_identities` e CNPJ extraido da chave.
5. **Unicidade global:** atendido por constraint unica, idempotencia e tratamento de corrida. Teste concorrente prova um unico vencedor.
6. **Bloqueios fiscais:** atendido para cancelada, denegada, inexistente, homologacao, fora do prazo, CNPJ divergente e limite excedido.
7. **Falha sem tokens:** atendido por `validation_error`, backoff, limite de tentativas e `pending_review`.
8. **Pontos em analise separados:** atendido por `fiscal_claims` e tela `Minhas notas`, sem alterar `wallet_balances` antes da confirmacao.
9. **Mint apenas apos aprovacao:** atendido por `FiscalClaimService.process` e `_mint`; kill switch testado.
10. **Sem duplicidade em retentativa/concorrencia:** atendido por chaves unicas de claim e ledger, constraints e testes.
11. **Adaptador real da UF piloto:** atendido por `ParanaFiscalAdapter`; teste vivo opt-in passou contra a consulta publica oficial da SEFA-PR.
12. **Revisao e auditoria administrativa:** atendido por listagem, filtros, tentativas, reprocessamento, decisao e hash de evidencia.
13. **Protecao contra destinos arbitrarios:** atendido por HTTPS, allowlist da SEFA-PR, DNS publico, bloqueio de redirect, timeout e limite de 1 MB.
14. **Camera e foto no mobile:** atendido com `@zxing/browser`; nao existe entrada manual de chave na carteira.
15. **Cobertura automatizada:** atendido por parser, antifraude, estados, duplicidade, concorrencia, revisao, kill switch, ledger, mint e contrato vivo.

## Evidencias executadas

- `python -m compileall backend/app`: passou.
- `python -m pytest backend/tests_smoke.py -q --disable-warnings`: 11 testes passaram.
- Testes adicionais de metricas e kill switch: 2 passaram.
- `RUN_FISCAL_LIVE_TESTS=1 python -m pytest backend/tests_fiscal_live.py -q`: 1 teste real da SEFA-PR passou.
- `python -m alembic upgrade head` em banco vazio: migration completa passou.
- `npx tsc --noEmit`: passou.
- `npm run build`: passou, incluindo `/wallet`, `/business` e `/admin`.
- Auditoria mobile em 375 px: sem overflow horizontal, scanner com largura util completa, botao principal com 52 px e nenhuma entrada manual de chave.
- Logs do navegador durante a auditoria mobile: nenhum erro ou warning.
- `GET /admin/fiscal/status`: PR, remoto, adaptador configurado e mint habilitado.
- `GET /admin/fiscal/metrics`: endpoint operacional ativo e sem alerta no estado inicial.

## Artefatos operacionais

- `projeto_fidelidade_uf_piloto_pr.md`
- `docs/operacao_validacao_fiscal.md`
- `docs/aviso_privacidade_notas_fiscais.md`
- `docs/termos_resgate_qr_fiscal.md`

## Risco residual

Sem CPF identificavel ou integracao com a venda, o QR nao prova sozinho que a pessoa foi a compradora. O MVP reduz esse risco por unicidade, prazo, limites, dispositivo, conta e revisao. Isso deve ser comunicado nos termos e acompanhado durante o piloto.

O portal publico da SEFA-PR nao e uma API contratual. Mudancas de HTML devem produzir erro ou revisao, nunca aprovacao silenciosa. A taxa de erro e o teste vivo precisam fazer parte da rotina operacional.
