# Goal do Agente: Resgate de Tokens por QR Code Fiscal

## Objetivo

Implementar o fluxo em que o cliente ganha tokens exclusivamente ao escanear o QR Code oficial de uma NFC-e, sem integracao com PDV, ERP ou sistema fiscal da empresa.

O QR Code fiscal deve ser a unica entrada do cliente para solicitar os pontos da compra. A plataforma extrai e valida a chave de acesso, identifica a empresa pelo CNPJ emitente, aplica as regras antifraude e somente emite os tokens na Solana depois da aprovacao da nota.

## Decisoes de produto obrigatorias

- Nao exigir integracao com PDV, ERP ou emissor fiscal.
- Nao alterar nem complementar o QR Code oficial da nota.
- Nao depender de `nonce` promocional criado pela plataforma para ganhar pontos.
- Nao oferecer digitacao manual da chave no fluxo comum do MVP.
- Permitir leitura do QR pela camera e, como contingencia, por uma foto da nota que contenha o QR.
- Mostrar os pontos como `em analise` antes da validacao fiscal.
- Mintar tokens apenas depois da aprovacao da nota.
- Uma chave fiscal pode gerar beneficio apenas uma vez em toda a plataforma.
- Manter Solana invisivel para o consumidor.
- Comecar com uma UF piloto e ampliar por adaptadores estaduais.

## Hipotese do produto

Uma empresa deve conseguir participar do programa cadastrando seus CNPJs e sua regra de pontos, sem alterar o caixa. O cliente compra normalmente, abre a carteira mobile, escaneia o QR da NFC-e e acompanha a analise ate a confirmacao dos tokens.

O modelo reduz fortemente a complexidade de entrada para a empresa. Em contrapartida, a plataforma passa a ser responsavel pela consulta fiscal, normalizacao entre UFs, prevencao de duplicidade e analise de risco.

## Limite conhecido do modelo

O QR fiscal comprova que uma nota existe, mas nao comprova sozinho que a pessoa que o escaneou foi quem realizou a compra. Uma nota sem CPF pode ser encontrada ou compartilhada.

No MVP, esse risco deve ser reduzido por unicidade da chave, prazo curto, limites de uso, sinais de conta/dispositivo e revisao. Quando o CPF do consumidor estiver disponivel de forma legal e confiavel, ele pode ser comparado com o CPF verificado da conta. Nao prometer eliminacao completa dessa fraude no modelo sem PDV.

## Fluxo principal

1. Cliente autenticado abre `Escanear nota` no app mobile.
2. App le o QR Code oficial usando a camera ou uma foto.
3. Frontend envia o conteudo bruto do QR para o backend.
4. Backend extrai a URL, a chave de acesso de 44 digitos e os campos locais da chave.
5. Backend valida formato, digito verificador, modelo, UF e ambiente.
6. Backend identifica o CNPJ emitente e procura um CNPJ participante.
7. Backend cria uma solicitacao idempotente de resgate da nota.
8. Motor antifraude faz verificacoes locais imediatas.
9. Worker consulta a fonte fiscal da UF por meio de um adaptador.
10. Nota valida e autorizada tem valor, data, emitente e situacao confirmados.
11. Backend calcula os pontos conforme a regra do programa.
12. Ledger registra o ganho aprovado e inicia o mint.
13. Apos confirmacao on-chain, a carteira mostra os tokens como disponiveis.
14. Nota invalida, cancelada, duplicada ou suspeita e recusada ou enviada para revisao.

## Estados da solicitacao

- `received`: QR recebido e ainda nao processado.
- `validating`: validacao local ou fiscal em andamento.
- `pending_review`: precisa de revisao interna.
- `approved`: nota aprovada e pontuacao calculada.
- `mint_pending`: transacao Solana enviada.
- `confirmed`: tokens confirmados e disponiveis.
- `rejected`: nota recusada de forma definitiva.
- `validation_error`: consulta indisponivel; deve ser reprocessada sem criar outra solicitacao.

O frontend deve traduzir esses estados para linguagem simples: `Em analise`, `Aprovada`, `Pontos disponiveis`, `Precisa de revisao` e `Nao aprovada`.

## Arquitetura esperada

### FiscalQRParser

Responsavel por:

- receber somente texto proveniente de QR;
- normalizar o payload sem executar ou abrir a URL no frontend;
- extrair chave dos formatos atuais do QR NFC-e, incluindo o parametro `p`;
- aceitar apenas chave numerica de 44 digitos;
- validar o digito verificador da chave;
- extrair UF, ano/mes, CNPJ, modelo e ambiente quando presentes;
- rejeitar modelo ou ambiente nao permitido;
- nunca tratar uma URL arbitraria do QR como destino confiavel.

### FiscalValidationService

Responsavel por:

- selecionar o adaptador pela UF;
- consultar a nota em fonte fiscal permitida;
- normalizar situacao, CNPJ, data, valor total e identificacao do consumidor quando disponivel;
- diferenciar nota rejeitada de indisponibilidade temporaria;
- guardar evidencia minima da validacao;
- reconsultar notas pendentes e cancelamentos quando necessario.

### StateFiscalAdapter

Definir uma interface comum, por exemplo:

```python
class StateFiscalAdapter(Protocol):
    def supports(self, uf: str) -> bool: ...
    def validate(self, access_key: str) -> FiscalValidationResult: ...
```

Cada implementacao estadual deve ficar isolada. Mudancas em um portal nao podem quebrar as demais UFs.

O primeiro adaptador real deve ser da UF escolhida para o piloto. As outras UFs devem retornar um estado controlado de `unsupported_state`, sem tentar consultas genericas inseguras.

### FiscalClaimService

Responsavel por:

- criar ou localizar a solicitacao pela chave fiscal;
- impedir resgate global duplicado;
- associar cliente, empresa e programa;
- executar regras antifraude;
- calcular pontos usando valores em centavos;
- aprovar, rejeitar ou encaminhar para revisao;
- criar o evento idempotente no ledger;
- iniciar o mint apenas uma vez;
- expor o historico de status ao cliente e ao administrador.

### FiscalClaimWorker

Responsavel por:

- processar solicitacoes `received` e `validation_error`;
- aplicar retentativas com backoff;
- respeitar limite de requisicoes por fonte fiscal;
- impedir processamento concorrente da mesma chave;
- enviar casos inconclusivos para revisao depois do limite de tentativas;
- iniciar o mint somente depois de `approved`;
- reconciliar `mint_pending` com a transacao on-chain.

## Seguranca obrigatoria

- Nunca fazer `fetch` direto para qualquer URL recebida no QR.
- Usar allowlist de dominios oficiais por UF ou construir o endpoint dentro do adaptador.
- Bloquear localhost, IP privado, redirecionamento externo e protocolos diferentes de HTTPS quando houver requisicao remota.
- Aplicar timeout, limite de resposta e limite de redirecionamentos.
- Nao armazenar HTML ou payload fiscal completo sem necessidade.
- Mascarar CPF e outros dados pessoais nos logs.
- Criptografar dados fiscais sensiveis mantidos para auditoria.
- Aplicar rate limit por cliente, dispositivo, IP, CNPJ e chave.
- Toda mudanca de status deve ser auditavel.
- Toda emissao deve ter uma chave de idempotencia derivada da chave fiscal.

## Antifraude do MVP

### Regras bloqueantes

- chave invalida ou com digito verificador incorreto;
- documento diferente de NFC-e modelo 65, salvo suporte explicitamente adicionado;
- ambiente de homologacao;
- CNPJ nao participante;
- nota inexistente, denegada ou cancelada;
- nota ja solicitada ou recompensada;
- nota fora do prazo configurado;
- valor abaixo do minimo do programa;
- limite diario ou mensal excedido;
- divergencia entre CNPJ da chave e CNPJ retornado pela consulta;
- divergencia entre UF, valor, data ou situacao fiscal;
- CPF divergente quando a comparacao estiver disponivel e for exigida pela campanha.

### Sinais de risco

- muitas notas em pouco tempo;
- varias contas no mesmo dispositivo;
- muitos dispositivos para a mesma conta;
- sequencia incomum de chaves do mesmo estabelecimento;
- repetidas tentativas com notas invalidas;
- nota sem CPF em campanha de valor elevado;
- volume de pontos fora do comportamento normal do cliente ou da empresa.

O MVP deve usar regras deterministicas e uma pontuacao simples de risco. Inteligencia artificial nao e necessaria nesta fase.

## Modelo de dados

Adicionar, no minimo:

### organization_fiscal_identities

- `id`
- `organization_id`
- `loyalty_program_id`
- `cnpj`
- `legal_name`
- `uf`
- `active`
- `created_at`

Restricoes:

- CNPJ normalizado e unico dentro do escopo definido pela plataforma.
- Apenas CNPJ ativo pode gerar pontos.

### fiscal_claims

- `id`
- `access_key`
- `access_key_hash`
- `customer_id`
- `organization_id`
- `loyalty_program_id`
- `issuer_cnpj`
- `uf`
- `document_model`
- `environment`
- `source_url_host`
- `total_amount_cents`
- `issued_at`
- `fiscal_status`
- `status`
- `risk_score`
- `rejection_code`
- `rejection_reason`
- `points_amount`
- `ledger_id`
- `onchain_transaction_id`
- `device_fingerprint`
- `source_ip`
- `submitted_at`
- `validated_at`
- `confirmed_at`
- `updated_at`

Restricoes:

- `access_key` deve ser unica globalmente.
- `ledger_id` e `onchain_transaction_id` nao podem ser reutilizados.
- valores monetarios devem ser inteiros em centavos, nunca `float`.

### fiscal_validation_attempts

- `id`
- `fiscal_claim_id`
- `adapter`
- `attempt_number`
- `result`
- `http_status`
- `error_code`
- `evidence_hash`
- `started_at`
- `finished_at`

Nao salvar segredos, CPF completo ou HTML fiscal integral nessa tabela.

### Ajustes em reward_rules

Preparar regras de compra baseadas em:

- pontos fixos por nota;
- pontos por faixa de valor;
- proporcao entre valor em centavos e pontos;
- valor minimo da nota;
- limite de pontos por nota;
- prazo maximo para envio;
- exigencia opcional de CPF;
- multiplicador de campanha ativa.

## APIs esperadas

### Consumidor

- `POST /fiscal-claims/scan`
  - recebe `qr_payload`, identidade do cliente e `device_id`;
  - retorna imediatamente `claim_id`, estado e mensagem amigavel;
  - nunca recebe pontos escolhidos pelo cliente.
- `GET /fiscal-claims/{claim_id}`
  - retorna estado atual, empresa, data, valor mascarado quando disponivel e pontos.
- `GET /wallet/fiscal-claims`
  - lista notas em analise, aprovadas e recusadas do cliente.

### Empresa

- `POST /organizations/{organization_id}/fiscal-identities`
- `GET /organizations/{organization_id}/fiscal-identities`
- `PATCH /organizations/{organization_id}/fiscal-identities/{identity_id}`
- configuracao da regra fiscal no programa de fidelidade.

### Administrador

- listar solicitacoes por estado, UF, CNPJ e risco;
- ver tentativas de validacao e motivo da decisao;
- aprovar ou rejeitar revisao com trilha de auditoria;
- reprocessar apenas estados tecnicamente reprocessaveis;
- acompanhar taxa de aprovacao, duplicidade, erro por UF e tempo de validacao.

## Mudancas no fluxo existente

- Substituir o ramo atual de `invoice_qr_payload` que exige `nonce` por uma solicitacao fiscal real.
- Descontinuar a geracao de QR proprio para ganhar pontos no produto final.
- Manter o QR de resgate de recompensa somente se ainda fizer sentido para confirmacao na empresa; ele nao deve ser confundido com o QR fiscal de ganho.
- Preservar o endpoint antigo durante a migracao apenas se necessario para testes ou compatibilidade, sem expo-lo na interface do cliente.
- Usar o ledger e os servicos Solana ja existentes depois da aprovacao fiscal.
- Nao creditar saldo nem criar mint durante `received`, `validating`, `pending_review` ou `validation_error`.

## Experiencia mobile

A tela principal deve oferecer uma acao clara: `Escanear nota`.

O leitor deve:

- abrir a camera traseira;
- mostrar enquadramento do QR;
- permitir flash quando o aparelho suportar;
- permitir selecionar foto com QR como contingencia;
- impedir envio repetido enquanto processa;
- informar QR ilegivel ou documento nao suportado;
- funcionar em PWA mobile e navegadores moveis suportados;
- usar uma biblioteca de leitura de QR confiavel quando `BarcodeDetector` nao estiver disponivel.

Depois do scan, mostrar o acompanhamento da nota, nao uma confirmacao falsa de pontos imediatos.

## Fases de implementacao

### Fase 0 - Spike fiscal e decisao da UF piloto

- escolher a UF do primeiro piloto;
- documentar o formato atual do QR dessa UF;
- confirmar a fonte de consulta permitida e suas limitacoes tecnicas;
- verificar CAPTCHA, bloqueios, termos, estabilidade e dados retornados;
- criar fixtures anonimizadas de notas autorizada, cancelada e invalida;
- definir quando o sistema envia para revisao em vez de automatizar.

Saida obrigatoria: decisao documentada de `go`, `go com revisao` ou `no-go` para automacao da UF.

### Fase 1 - Dominio fiscal e parser

- migrations e modelos;
- parser da chave e digito verificador;
- cadastro de CNPJ por organizacao;
- endpoints de scan e consulta de status;
- unicidade e idempotencia;
- testes unitarios com formatos reais anonimizados.

### Fase 2 - Antifraude local

- prazo, limites, duplicidade e CNPJ participante;
- pontuacao de risco;
- trilha de auditoria;
- estados de revisao e rejeicao;
- protecao contra SSRF e abuso.

### Fase 3 - Adaptador da UF piloto

- contrato `StateFiscalAdapter`;
- implementacao real da UF piloto;
- retentativas e tratamento de indisponibilidade;
- normalizacao de autorizada, cancelada e desconhecida;
- testes de contrato com fixtures e teste controlado de integracao.

### Fase 4 - Pontuacao e Solana

- calculo por valor e campanha;
- criacao idempotente no ledger;
- mint somente apos aprovacao;
- reconciliacao de transacao;
- exibicao separada de pontos em analise e disponiveis.

### Fase 5 - UX mobile e operacao

- leitor de QR robusto;
- historico de notas;
- mensagens de status e erros;
- painel de revisao administrativa;
- metricas e alertas operacionais;
- teste end-to-end mobile.

### Fase 6 - Expansao

- adicionar UFs uma por vez;
- executar a mesma avaliacao da Fase 0 para cada UF;
- monitorar alteracoes nos portais;
- criar alertas para aumento de falhas por adaptador.

## Testes obrigatorios

- chave valida, invalida e digito verificador incorreto;
- formatos online e offline do QR NFC-e suportado;
- QR que aponta para host malicioso;
- URL com localhost, IP privado ou redirecionamento externo;
- ambiente de homologacao;
- CNPJ participante e nao participante;
- nota autorizada, cancelada, inexistente e indisponivel;
- mesma nota enviada pelo mesmo cliente duas vezes;
- mesma nota enviada por clientes diferentes;
- concorrencia simultanea para a mesma chave;
- limite por cliente, dispositivo e empresa;
- calculo de pontos por valor sem erro de arredondamento;
- falha fiscal sem mint;
- revisao sem mint;
- aprovacao com apenas um ledger e um mint;
- retentativa depois de erro sem duplicar pontos;
- reconciliacao on-chain;
- camera, foto e navegador sem `BarcodeDetector`;
- fluxo mobile completo em viewport real.

## Criterios de aceite

A feature so deve ser considerada concluida quando:

1. O cliente conseguir solicitar pontos escaneando apenas o QR oficial de uma NFC-e.
2. O QR nao precisar conter `nonce` ou codigo criado pela plataforma.
3. A chave de acesso for validada localmente antes de qualquer consulta externa.
4. O CNPJ emitente for associado automaticamente a uma empresa participante.
5. Uma chave fiscal nao puder beneficiar mais de uma conta.
6. Nota cancelada, invalida, de homologacao ou fora do prazo nao gerar tokens.
7. Falha ou indisponibilidade da consulta deixar a nota pendente, sem gerar tokens.
8. Pontos em analise aparecerem separados do saldo disponivel.
9. O mint acontecer somente depois da aprovacao fiscal.
10. Retentativas e concorrencia nao criarem ledger ou mint duplicado.
11. O adaptador real da UF piloto passar por teste controlado de integracao.
12. O administrador conseguir revisar e auditar decisoes.
13. O backend nao fizer requisicoes para destinos arbitrarios recebidos pelo QR.
14. O fluxo funcionar no app mobile pela camera e por foto com QR.
15. Testes automatizados cobrirem parser, antifraude, estados, idempotencia e Solana.

## Fora do escopo inicial

- integracao com PDV, ERP ou emissor fiscal;
- suporte nacional imediato a todas as UFs;
- digitacao manual da chave pelo consumidor;
- leitura completa da nota por OCR;
- recompensa por item/SKU quando a consulta publica nao disponibilizar itens;
- aprovacao instantanea quando a fonte fiscal estiver indisponivel;
- garantia de autoria da compra para nota sem CPF;
- modelo de IA antifraude;
- mint antes da validacao;
- scraping generico de qualquer URL recebida no QR;
- suporte a NF-e modelo 55 sem decisao explicita posterior.

## Metricas da feature

- percentual de scans com chave extraida;
- percentual de CNPJs participantes reconhecidos;
- taxa de aprovacao, rejeicao e revisao;
- taxa de notas duplicadas;
- tempo medio entre scan e decisao;
- tempo medio entre aprovacao e mint confirmado;
- erros e indisponibilidade por UF/adaptador;
- pontos pendentes e confirmados;
- recorrencia de clientes apos o primeiro resgate fiscal;
- custo operacional por nota validada.

## Definicao de pronto operacional

Antes do piloto real, deve existir:

- uma UF oficialmente escolhida;
- pelo menos uma empresa piloto com CNPJ cadastrado;
- politica de prazo e limite de notas;
- regra de pontuacao aprovada pela empresa;
- procedimento de revisao manual;
- termos de uso e aviso de privacidade adequados ao tratamento fiscal;
- monitoramento do adaptador;
- chave de desligamento do fluxo de mint;
- capacidade de pausar um CNPJ ou programa sem deploy.

## Ordem recomendada para o proximo agente

1. Executar a Fase 0 e registrar a decisao da UF piloto.
2. Implementar parser, modelos, migrations e testes sem consulta externa.
3. Implementar solicitacao, estados, idempotencia e antifraude local.
4. Criar o contrato de adaptadores e um adaptador falso deterministico para testes.
5. Implementar e validar o adaptador real da UF piloto.
6. Conectar aprovacao ao ledger e ao mint Solana existente.
7. Atualizar a carteira mobile e o painel administrativo.
8. Executar testes unitarios, integracao, concorrencia, build frontend e fluxo mobile end-to-end.

## Frase-guia

> O cliente escaneia a nota. A plataforma comprova, protege e recompensa. O token so nasce depois que a compra foi aprovada.
