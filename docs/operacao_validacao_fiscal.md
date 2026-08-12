# Operacao da validacao fiscal - piloto Curitiba

## Escopo

Este procedimento cobre solicitacoes de pontos por QR Code de NFC-e modelo 65 emitidas no Parana por CNPJs participantes do piloto em Curitiba.

## Configuracao

- `FISCAL_PILOT_UF=PR`
- `FISCAL_VALIDATION_MODE=remote`
- `FISCAL_MINT_ENABLED=true` apenas durante a operacao autorizada
- `FISCAL_PAYLOAD_ENCRYPTION_KEY` obrigatoria em producao
- backend e worker fiscal executando como processos separados

O endpoint `GET /admin/fiscal/status` confirma UF, modo, adaptador e chave de mint. O endpoint `GET /admin/fiscal/metrics` informa volume, estados, taxa de erro, tempo medio e alerta do adaptador.

## Revisao manual

1. Filtrar `pending_review` e `validation_error` em `/admin/fiscal-claims`.
2. Conferir chave mascarada, CNPJ, UF, tentativas e motivo.
3. Consultar a nota no portal oficial da SEFA-PR.
4. Comparar CNPJ, situacao, data e valor.
5. Aprovar somente quando a nota estiver autorizada e a evidencia for conclusiva.
6. Registrar uma justificativa objetiva; ela gera tentativa de auditoria com hash.
7. Recusar nota cancelada, inexistente, divergente, duplicada ou fora da regra.

O operador nunca deve registrar CPF completo, HTML integral ou dados de pagamento na justificativa.

## Incidentes e pausa

Pausar o mint fiscal quando ocorrer qualquer uma destas condicoes:

- alerta do adaptador ativo;
- mudanca inesperada no HTML oficial;
- aumento de `unrecognized_response`;
- suspeita de emissao duplicada;
- divergencia entre ledger e saldo on-chain;
- indisponibilidade prolongada da SEFA-PR.

Para pausar, definir `FISCAL_MINT_ENABLED=false` e reiniciar backend e worker. Solicitacoes aprovadas permanecem sem mint e podem ser retomadas depois. Tambem e possivel desativar um CNPJ pela API B2B sem deploy.

## Retencao e acesso

- O QR bruto permanece criptografado apenas enquanto a validacao precisa ser reprocessada.
- Depois de aprovacao ou rejeicao definitiva, o QR bruto e removido.
- Nao armazenar HTML integral do portal.
- Manter somente campos normalizados, hashes de evidencia e trilha de decisao.
- Restringir painel fiscal a operadores autorizados antes do piloto externo.
- Definir prazo de retencao contratual e rotina de exclusao antes de producao.

## Expansao

Nao habilitar outra UF reaproveitando o adaptador do Parana. Cada estado exige allowlist, fixture, teste vivo opt-in e decisao operacional proprios.

