# Projeto: Carteira Universal de Benefícios Tokenizados em Solana

## 1. Visão geral

Construir uma plataforma com duas faces:

1. **B2B:** um SaaS onde empresas possam criar programas de fidelidade, campanhas, pontos e recompensas em poucos minutos.
2. **B2C:** uma carteira universal de benefícios onde consumidores veem, em um único lugar, os pontos, níveis, recompensas e missões de várias empresas.

A experiência para empresas e clientes deve ser simples e não parecer um produto cripto. A blockchain deve funcionar como infraestrutura invisível para registro, emissão, saldo, auditoria e resgate de recompensas.

A tese central evolui de "programa de fidelidade tokenizado" para **rede de benefícios multi-marcas**: cada empresa pode emitir seu próprio ponto/token, mas o consumidor enxerga tudo em uma carteira única, simples e sem fricção.

## 2. Tese do produto

Empresas querem aumentar retenção, recompra e engajamento de clientes. Consumidores querem benefícios claros, fáceis de acompanhar e fáceis de usar.

Hoje, criar um programa de fidelidade costuma ser complexo, caro ou pouco flexível. Para o consumidor, os benefícios ficam espalhados entre cartões físicos, apps diferentes, cupons, WhatsApp, e-mails e sistemas que ele esquece de consultar.

A plataforma resolve isso permitindo que uma empresa crie rapidamente:

- programa de pontos;
- campanhas;
- missões;
- níveis de fidelidade;
- recompensas;
- QR Codes de ganho/resgate;
- dashboard de clientes e performance;
- tokens on-chain representando os pontos/recompensas.

E permitindo que o consumidor tenha:

- uma carteira única de benefícios;
- saldos por empresa;
- recompensas disponíveis;
- missões e campanhas ativas;
- níveis/status por marca;
- histórico de ganhos e resgates;
- descoberta de empresas parceiras.

O potencial maior está na formação de uma rede: quanto mais empresas entram, mais útil a carteira fica para consumidores; quanto mais consumidores usam a carteira, mais atraente a plataforma fica para empresas.

## 3. Posicionamento

### Posicionamento externo para consumidores

> Todos os seus pontos, recompensas e benefícios em uma só carteira.

### Posicionamento externo para empresas

> Crie campanhas de fidelidade e faça seus clientes voltarem.

### Posicionamento interno/técnico

> Plataforma de loyalty infrastructure on-chain para emissão, rastreio e resgate de pontos tokenizados multi-marcas, usando Solana e Helius como infraestrutura invisível.

### O que evitar no marketing inicial

Evitar vender como:

- cripto;
- DeFi;
- token financeiro;
- investimento;
- moeda negociável;
- promessa de valorização.

O usuário final deve entender apenas que ganhou pontos, benefícios ou recompensas.

## 4. Público-alvo inicial

Começar por um **cluster denso**, não por empresas espalhadas. O produto ganha mais força quando o consumidor vê várias marcas úteis na mesma carteira.

Opções de cluster inicial:

- uma rua ou bairro com comércio local;
- shopping pequeno ou galeria;
- universidade;
- condomínio ou comunidade fechada;
- comunidade de corrida, ciclismo, bem-estar ou eventos;
- nicho de beleza/estética;
- rede de cafeterias, restaurantes e serviços próximos.

Empresas-alvo com recorrência de compra:

- cafeterias;
- restaurantes;
- barbearias;
- clínicas de estética;
- academias;
- lojas locais;
- e-commerces pequenos;
- comunidades e clubes.

Recomendação inicial: escolher **um nicho ou região** e buscar 5 a 20 empresas para validar a carteira multi-marcas em um ambiente concentrado.

## 5. Diferencial

A plataforma deve se diferenciar de programas tradicionais e soluções enterprise por:

1. **Self-service**
   - Empresa cria o programa sem falar com vendedor.
   - Setup em poucos minutos.

2. **Carteira universal**
   - Consumidor vê benefícios de várias empresas em um só lugar.
   - A experiência se parece com uma carteira de benefícios, não com uma wallet cripto.
   - Cada empresa pode ter seu próprio ponto/token, mas o usuário vê nomes simples como "pontos", "grãos", "estrelas" ou "créditos".

3. **Gamificação**
   - Missões.
   - Níveis.
   - Badges.
   - Recompensas por frequência.
   - Recompensas por indicação.

4. **Campanhas prontas para recompra**
   - Templates como "volte em 7 dias", "compre 3 e ganhe 1", "pontos em dobro em dia fraco" e "indique um amigo".
   - Empresa não precisa desenhar regras complexas do zero.

5. **Blockchain invisível**
   - Tokens em Solana representam pontos.
   - Usuário não precisa instalar carteira.
   - Não há mercado secundário no MVP.
   - A infraestrutura permite auditoria e prepara interoperabilidade futura entre marcas.

6. **Baixo custo operacional**
   - Solana permite transações de baixo custo.
   - Helius simplifica RPC, webhooks e indexação.

7. **Futuro uso de IA**
   - IA para sugerir campanhas.
   - IA para prever churn.
   - IA para sugerir recompensas.
   - IA para simular custo de campanhas.

8. **Rede local de parceiros**
   - No futuro, empresas podem criar campanhas cruzadas.
   - Exemplo: ganhar pontos na cafeteria e usar benefício na livraria parceira.
   - Esse é o principal motivo estratégico para a camada multi-marcas.

## 6. Escopo do MVP

### Objetivo do MVP

Validar se empresas pagariam por uma plataforma simples de campanhas de fidelidade e se consumidores usariam uma carteira única para acompanhar benefícios de várias marcas.

O MVP deve provar três hipóteses:

1. Empresas conseguem criar campanhas e recompensas sem suporte pesado.
2. Clientes entendem e usam a carteira de benefícios.
3. A presença de várias empresas no mesmo ambiente aumenta o valor percebido.

### O MVP deve permitir

#### Para empresas

- Criar conta.
- Criar organização/empresa.
- Criar programa de fidelidade.
- Definir nome dos pontos.
- Criar token/ponto da empresa em Solana.
- Criar regras básicas de pontuação.
- Gerar QR Code para conceder pontos.
- Criar recompensas resgatáveis.
- Confirmar resgates.
- Ver dashboard básico.
- Usar templates de campanha simples.
- Ver clientes ativos, recompra e resgates.

#### Para clientes

- Entrar por e-mail ou telefone.
- Ter uma wallet invisível ou custodial.
- Ver uma carteira com saldos de pontos por empresa.
- Ver recompensas e benefícios disponíveis por empresa.
- Ver missões e campanhas ativas.
- Escanear QR Code para ganhar pontos.
- Resgatar recompensa.
- Ver histórico de ganhos e resgates.
- Descobrir empresas participantes do piloto.

#### Para administrador da plataforma

- Ver empresas cadastradas.
- Ver programas criados.
- Ver transações on-chain.
- Ver eventos de erro.
- Reprocessar eventos se necessário.

## 7. Fora do escopo do MVP

Não incluir no primeiro MVP:

- app nativo iOS/Android;
- marketplace aberto entre marcas;
- negociação dos tokens;
- conversão para dinheiro/Pix;
- DEX;
- DeFi;
- staking;
- token com valor financeiro livre;
- programa Anchor customizado complexo;
- integrações profundas com PDV;
- IA avançada;
- campanhas com segmentação complexa.
- transferência livre entre clientes;
- interoperabilidade aberta entre qualquer empresa;
- resgate cruzado financeiro entre empresas sem regras controladas.

Permitido no piloto: uma vitrine simples de empresas participantes e, se necessário, uma campanha cruzada manual e controlada entre poucas marcas parceiras.

## 8. Decisão de arquitetura

O sistema deve ser **on-chain no core de pontos**, mas não 100% on-chain.

O produto deve ter dois frontends ou duas áreas claramente separadas:

1. **App/carteira do consumidor**
   - PWA mobile-first.
   - Login por telefone/e-mail.
   - Visão agregada de benefícios multi-marcas.
   - QR Code para ganhar/resgatar.

2. **Dashboard da empresa**
   - Criação de programa.
   - Campanhas e recompensas.
   - Clientes, resgates e métricas.
   - Operação de QR Code e confirmação de benefícios.

### On-chain

Registrar na Solana:

- criação do token da empresa;
- emissão/mint de pontos;
- burn/resgate de pontos;
- saldos tokenizados;
- eventos principais de transferência, emissão e resgate.

### Off-chain

Manter no banco de dados:

- dados pessoais;
- empresas;
- clientes;
- e-mails;
- telefones;
- campanhas;
- regras de negócio;
- recompensas;
- permissões;
- dashboards;
- antifraude;
- logs;
- integrações;
- mensagens;
- configurações.

Motivo: dados pessoais e regras comerciais complexas não devem ficar em blockchain pública, por privacidade, LGPD e flexibilidade.

## 9. Stack recomendada

### Frontend

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui
- React Query ou TanStack Query
- Recharts para dashboards simples
- PWA para experiência mobile inicial

### Backend

- Python
- FastAPI
- SQLAlchemy
- Alembic
- Pydantic
- PostgreSQL
- Redis opcional
- Workers assíncronos para blockchain/events

### Blockchain

- Solana
- Token-2022 preferencialmente
- Helius RPC
- Helius Webhooks
- Helius Enhanced Transactions API
- Helius DAS API, se necessário

### Wallet

Escolher uma das opções:

1. **Embedded wallet**
   - Privy, Dynamic, Turnkey ou similar.
   - Melhor UX.
   - Pode ter custo maior.

2. **Wallet custodial controlada pela plataforma**
   - Mais simples para piloto fechado.
   - Exige muito cuidado de segurança.

3. **Wallet externa**
   - Phantom/Solflare.
   - Não recomendado para consumidor comum no MVP.

Recomendação inicial: usar embedded wallet ou custodial no piloto, mantendo a blockchain invisível.

### Infraestrutura

Opção recomendada para MVP:

- Frontend na Vercel.
- Backend FastAPI em Render, Fly.io, Railway, ECS Fargate ou Lambda.
- PostgreSQL em Supabase, Neon, RDS ou similar.
- Helius para Solana.
- S3 ou equivalente para arquivos.
- Sentry para erros.
- PostHog para analytics.

Como o fundador já tem experiência com AWS, uma versão AWS também faz sentido:

- ECS Fargate ou Lambda para API.
- RDS Postgres.
- SQS para filas.
- Lambda workers.
- CloudWatch logs.
- S3.
- Secrets Manager.

## 10. Arquitetura geral

```text
[Empresa / Dashboard]
        ↓
[Next.js Frontend]
        ↓
[FastAPI Backend]
        ↓
[PostgreSQL]
        ↓
[Blockchain Service]
        ↓
[Helius RPC]
        ↓
[Solana Token-2022]

[Helius Webhooks]
        ↓
[Webhook Receiver FastAPI]
        ↓
[PostgreSQL / Event Log]
        ↓
[Dashboard atualizado]

[Cliente / Carteira de Benefícios PWA]
        ↓
[Next.js Frontend]
        ↓
[FastAPI Backend]
        ↓
[PostgreSQL + saldos indexados]
        ↓
[Solana / Helius para saldos e eventos]
```

## 11. Fluxo principal: criação de programa

```text
Empresa cria conta
↓
Empresa cria organização
↓
Empresa cria programa de fidelidade
↓
Backend cria token/mint na Solana
↓
Backend salva mint address no banco
↓
Empresa configura regras de pontos
↓
Programa fica ativo
```

## 12. Fluxo principal: cliente ganha pontos

```text
Cliente compra na empresa
↓
Empresa gera ou escaneia QR Code
↓
Cliente se identifica
↓
Backend valida regra de pontuação
↓
Backend envia transação via Helius
↓
Tokens são mintados para wallet do cliente
↓
Helius confirma evento via webhook
↓
Banco atualiza status da transação
↓
Cliente vê saldo no app
```

## 13. Fluxo principal: cliente resgata recompensa

```text
Cliente escolhe recompensa
↓
Backend verifica saldo
↓
Backend cria transação de burn ou transferência controlada
↓
Tokens são queimados/resgatados
↓
Helius confirma evento
↓
Banco marca recompensa como resgatada
↓
Empresa confirma entrega do benefício
```

## 14. Fluxo principal: cliente vê carteira multi-marcas

```text
Cliente entra por telefone/e-mail
↓
Backend localiza ou cria customer
↓
Backend localiza ou cria wallet invisível
↓
Backend consulta saldos indexados no banco
↓
Backend reconcilia saldos on-chain quando necessário
↓
Cliente vê cartões de benefícios por empresa
↓
Cliente abre uma empresa e vê recompensas, missões e histórico
```

## 15. Modelo de token

### Recomendação inicial

Usar **Token-2022** quando possível, com restrições para evitar livre negociação. Cada empresa deve poder ter seu próprio mint/token, mas o consumidor deve ver apenas uma representação amigável no app.

Possíveis extensões úteis:

- NonTransferable;
- Transfer Hook;
- Metadata Pointer;
- Permanent Delegate.

### MVP mais simples

Se Token-2022 adicionar complexidade demais, começar com SPL Token padrão ou Token-2022 básico, mas manter:

- mint authority controlada pelo backend/plataforma;
- sem listagem em DEX;
- sem UI para transferência;
- sem promessa de valor financeiro;
- regras e bloqueios no backend.

### Decisão de produto

No MVP, os tokens devem representar **pontos de fidelidade não financeiros**. A interface não deve exibir termos como token, mint, wallet address, gas, DEX ou blockchain para o consumidor final.

## 16. Modelo de dados sugerido

### organizations

Representa a empresa cliente.

Campos:

- id
- name
- slug
- document_number opcional
- category
- description
- logo_url
- primary_color
- owner_user_id
- created_at
- updated_at

### organization_locations

Representa unidades físicas ou locais participantes do piloto.

Campos:

- id
- organization_id
- name
- address
- city
- neighborhood
- latitude
- longitude
- active
- created_at
- updated_at

### users

Usuários da plataforma.

Campos:

- id
- email
- phone
- name
- role
- created_at
- updated_at

### organization_members

Relaciona usuários com empresas.

Campos:

- id
- organization_id
- user_id
- role
- created_at

### customers

Clientes finais.

Campos:

- id
- name
- email
- phone
- created_at
- updated_at

### customer_wallets

Wallets dos clientes.

Campos:

- id
- customer_id
- wallet_address
- provider
- custody_type
- created_at

### loyalty_programs

Programa de fidelidade de uma empresa.

Campos:

- id
- organization_id
- name
- points_name
- token_symbol
- mint_address
- visible_in_wallet
- terms_url
- points_expire_days
- status
- created_at
- updated_at

### wallet_program_memberships

Relação entre cliente e programa exibido na carteira.

Campos:

- id
- customer_id
- loyalty_program_id
- customer_wallet_id
- status
- joined_at
- last_activity_at

### wallet_balances

Saldo indexado para experiência rápida no app. Deve ser reconciliado com o on-chain.

Campos:

- id
- customer_id
- loyalty_program_id
- mint_address
- wallet_address
- balance
- last_onchain_signature
- last_synced_at
- updated_at

### reward_rules

Regras de pontuação.

Campos:

- id
- loyalty_program_id
- name
- rule_type
- points_amount
- spend_amount
- active
- created_at
- updated_at

Exemplos de rule_type:

- points_per_purchase
- points_per_currency
- bonus_on_weekday
- referral_bonus
- manual_grant
- return_within_days
- visit_streak

### rewards

Recompensas que podem ser resgatadas.

Campos:

- id
- loyalty_program_id
- title
- description
- points_cost
- stock_quantity
- active
- created_at
- updated_at

### points_ledger

Ledger off-chain complementar ao on-chain.

Campos:

- id
- loyalty_program_id
- customer_id
- event_type
- points_amount
- status
- related_transaction_id
- created_at

event_type:

- earn
- redeem
- burn
- adjustment
- refund

### onchain_transactions

Transações enviadas para Solana.

Campos:

- id
- loyalty_program_id
- customer_id
- transaction_type
- signature
- status
- error_message
- raw_payload
- created_at
- confirmed_at

transaction_type:

- create_mint
- mint_points
- burn_points
- transfer_points
- create_token_account

### redemptions

Resgates de recompensas.

Campos:

- id
- reward_id
- customer_id
- loyalty_program_id
- points_cost
- status
- onchain_transaction_id
- created_at
- fulfilled_at

status:

- pending
- confirmed
- cancelled
- fulfilled

### campaigns

Campanhas gamificadas.

Campos:

- id
- loyalty_program_id
- name
- description
- campaign_type
- template_key
- target_description
- points_reward
- reward_id opcional
- min_visits
- return_within_days
- location_id opcional
- start_date
- end_date
- active
- created_at

campaign_type:

- mission
- streak
- referral
- bonus_day
- tier_challenge
- return_campaign
- partner_campaign

### campaign_templates

Templates prontos para empresas criarem campanhas sem configurar regras complexas.

Campos:

- id
- key
- name
- description
- campaign_type
- default_config
- active
- created_at

Exemplos de templates:

- volte_em_7_dias
- compre_3_ganhe_1
- pontos_em_dobro_dia_fraco
- indique_um_amigo
- primeira_compra_do_mes

### partner_campaigns

Campanhas cruzadas entre empresas. No MVP, usar apenas de forma manual e controlada.

Campos:

- id
- primary_organization_id
- partner_organization_id
- campaign_id
- title
- description
- status
- created_at
- updated_at

### qr_codes

QR Codes de ganho e resgate.

Campos:

- id
- loyalty_program_id
- organization_id
- location_id opcional
- qr_type
- nonce
- max_uses
- used_count
- expires_at
- active
- created_by_user_id
- created_at

qr_type:

- earn
- redeem
- checkin
- referral

### webhook_events

Eventos recebidos da Helius.

Campos:

- id
- provider
- event_type
- signature
- payload
- processed
- error_message
- created_at
- processed_at

## 17. Endpoints sugeridos

### Auth

```http
POST /auth/login
POST /auth/logout
GET /auth/me
```

### Organizations

```http
POST /organizations
GET /organizations
GET /organizations/{organization_id}
PATCH /organizations/{organization_id}
POST /organizations/{organization_id}/locations
GET /organizations/{organization_id}/locations
```

### Loyalty programs

```http
POST /organizations/{organization_id}/programs
GET /organizations/{organization_id}/programs
GET /programs/{program_id}
PATCH /programs/{program_id}
POST /programs/{program_id}/activate
```

### Token / Blockchain

```http
POST /programs/{program_id}/token/create
POST /programs/{program_id}/points/mint
POST /programs/{program_id}/points/burn
GET /programs/{program_id}/token/balance/{customer_id}
GET /onchain/transactions/{signature}
```

### Customers

```http
POST /customers
GET /customers/{customer_id}
GET /customers/{customer_id}/balances
GET /customers/{customer_id}/history
```

### Consumer wallet

```http
GET /wallet/me
GET /wallet/balances
GET /wallet/programs
GET /wallet/programs/{program_id}
GET /wallet/rewards
GET /wallet/campaigns
GET /wallet/history
GET /wallet/discover
POST /wallet/programs/{program_id}/join
```

### QR Code

```http
POST /programs/{program_id}/qr/earn
POST /qr/scan
POST /qr/redeem
POST /qr/checkin
```

### Rewards

```http
POST /programs/{program_id}/rewards
GET /programs/{program_id}/rewards
PATCH /rewards/{reward_id}
POST /rewards/{reward_id}/redeem
```

### Campaigns

```http
POST /programs/{program_id}/campaigns
GET /programs/{program_id}/campaigns
PATCH /campaigns/{campaign_id}
GET /campaign-templates
POST /campaigns/{campaign_id}/activate
POST /campaigns/{campaign_id}/pause
POST /partner-campaigns
GET /organizations/{organization_id}/partner-campaigns
```

### Webhooks

```http
POST /webhooks/helius
```

## 18. Serviços internos

### BlockchainService

Responsável por:

- criar mint;
- criar token account;
- mintar tokens;
- queimar tokens;
- consultar saldo;
- enviar transações via Helius;
- verificar confirmação de transações.

### LoyaltyService

Responsável por:

- calcular pontos;
- validar regras;
- criar registros no ledger;
- impedir emissões duplicadas;
- aplicar limites;
- controlar status do programa.
- atualizar saldos indexados da carteira.

### RedemptionService

Responsável por:

- verificar saldo;
- reservar recompensa;
- iniciar burn/resgate;
- atualizar status;
- lidar com falha de transação.

### WebhookService

Responsável por:

- receber webhooks da Helius;
- validar assinatura/evento se aplicável;
- salvar payload bruto;
- reconciliar transações;
- atualizar status no banco.

### CampaignService

Responsável por:

- missões;
- campanhas;
- bônus;
- regras temporárias;
- gamificação.
- templates de campanha.
- campanhas cruzadas controladas.

### WalletService

Responsável por:

- criar ou localizar wallet invisível do consumidor;
- agregar saldos por empresa;
- exibir programas, recompensas e campanhas na carteira;
- reconciliar saldos indexados com dados on-chain;
- esconder complexidade cripto da experiência do usuário.

### DiscoveryService

Responsável por:

- listar empresas participantes;
- ordenar benefícios por proximidade, popularidade ou relevância;
- destacar recompensas disponíveis;
- sugerir marcas do mesmo cluster.

## 19. Segurança e compliance

### Princípios

- Não armazenar dados pessoais on-chain.
- Não prometer valorização dos tokens.
- Não permitir negociação livre no MVP.
- Não chamar os pontos de investimento.
- Não permitir conversão para dinheiro no MVP.
- Tratar tokens como pontos de fidelidade.
- Manter termos de uso claros.
- Registrar consentimento do usuário.
- Proteger chaves privadas e secrets.
- Exibir termos específicos por empresa/programa.
- Deixar claro que benefícios podem expirar conforme regra da empresa.
- Evitar linguagem de carteira cripto na experiência do consumidor.
- Não exibir endereço de wallet, seed phrase ou termos técnicos no fluxo comum.

### Chaves e wallets

Se usar wallet custodial:

- nunca salvar private key em texto puro;
- usar KMS ou solução especializada;
- separar chaves por ambiente;
- ter logs de auditoria;
- limitar permissões;
- usar rotação quando possível.

### LGPD e privacidade

- Coletar o mínimo de dados pessoais necessário.
- Permitir opt-out de comunicações.
- Registrar consentimento para participar de programas.
- Manter dados pessoais off-chain.
- Separar identificadores internos de endereços on-chain sempre que possível.
- Definir política de retenção e exclusão de dados.

## 20. Antifraude inicial

Regras simples:

- limite de pontos por cliente por dia;
- limite de pontos por empresa por dia;
- impedir QR Code reutilizado indevidamente;
- expiração de QR Code;
- QR Code com nonce único e assinatura/validação no backend;
- QR Code dinâmico para operações sensíveis;
- validação por funcionário/empresa;
- confirmação de resgate pelo estabelecimento;
- detecção de múltiplas contas com mesmo telefone/e-mail;
- logs de IP e device quando aplicável.
- limite por localização/unidade;
- bloqueio de campanhas com uso anormal;
- idempotência obrigatória em emissão e resgate;
- reconciliação entre ledger off-chain e eventos on-chain.

## 21. Gamificação inicial

Começar com mecânicas simples:

### Missões

Exemplos:

- compre 3 vezes no mês e ganhe bônus;
- visite em dias diferentes;
- indique um amigo;
- compre em dia fraco;
- desbloqueie recompensa após certa frequência.

### Templates de campanha

Começar com campanhas prontas, porque pequenas empresas não devem configurar regras complexas:

- volte em até 7 dias;
- compre 3 e ganhe 1;
- pontos em dobro em dia fraco;
- indique um amigo;
- primeira compra do mês;
- recompensa para cliente sumido;
- campanha cruzada com parceiro.

### Níveis

Exemplos:

- Bronze;
- Prata;
- Ouro;
- Diamante.

Critério:

- pontos acumulados;
- número de compras;
- frequência;
- campanhas concluídas.

### Badges

Podem ser off-chain no MVP ou NFTs futuramente.

Exemplos:

- cliente fundador;
- cliente recorrente;
- embaixador;
- top cliente do mês.

## 22. Roadmap

### Fase 0 — Protótipo

- Landing page B2B.
- Mock da carteira do consumidor.
- Dashboard mockado para empresas.
- Fluxo básico de criar programa e campanha.
- Simulação de pontos sem blockchain.
- Testar com empresas reais de um mesmo cluster.
- Validar se consumidores entendem a carteira multi-marcas.

### Fase 1 — MVP operacional com carteira

- Autenticação.
- Empresa cria programa.
- Cliente tem carteira de benefícios.
- Cliente vê saldos por empresa.
- Cliente ganha pontos.
- Cliente resgata pontos.
- QR Code de ganho/resgate.
- Dashboard básico.
- Ledger off-chain robusto.

Observação: nesta fase, a blockchain pode ser simulada ou usada parcialmente se isso acelerar a validação comercial.

### Fase 2 — MVP on-chain

- Criação de token em Solana.
- Mint de pontos.
- Burn/resgate de pontos.
- Helius webhooks.
- Reconciliação entre eventos on-chain e ledger off-chain.
- Saldos indexados na carteira.

### Fase 3 — Piloto fechado em cluster

- 5 a 20 empresas.
- QR Code de ganho/resgate.
- Regras de campanha.
- Níveis simples.
- Antifraude básico.
- Relatórios.
- Carteira com múltiplas marcas reais.
- Descoberta de empresas participantes.

### Fase 4 — Gamificação avançada

- Missões configuráveis.
- Badges.
- Ranking.
- Segmentação.
- Campanhas recorrentes.
- Templates mais inteligentes.

### Fase 5 — IA

- Gerador de campanhas.
- Sugestão de recompensas.
- Simulação de custo.
- Previsão de churn.
- Mensagens automáticas.

### Fase 6 — Ecossistema entre marcas

- Parcerias entre empresas.
- Recompensas cruzadas.
- Marketplace de benefícios.
- Interoperabilidade controlada.
- Liquidação/regras entre marcas parceiras.

## 23. Métricas principais

### Para empresas

- clientes cadastrados;
- clientes ativos;
- taxa de recompra;
- frequência média;
- pontos emitidos;
- pontos resgatados;
- breakage;
- custo de recompensas;
- receita incremental estimada;
- campanhas ativas;
- conversão por campanha.
- clientes que voltaram após campanha;
- receita incremental estimada por campanha;
- custo por cliente reativado.

### Para consumidores

- usuários cadastrados;
- usuários ativos mensais;
- empresas por carteira;
- recompensas visualizadas;
- recompensas resgatadas;
- campanhas concluídas;
- frequência de abertura da carteira;
- benefícios próximos de expirar usados.

### Para a plataforma

- empresas cadastradas;
- empresas ativas;
- MRR;
- churn de empresas;
- número de clientes finais;
- transações on-chain por mês;
- custo por transação;
- volume de pontos emitidos;
- volume de pontos queimados/resgatados.
- densidade do cluster: empresas por região/nicho;
- clientes compartilhados entre empresas;
- conversão de descoberta para visita;
- campanhas cruzadas ativas;
- retenção de consumidores.

## 24. Modelo de receita possível

### Plano mensal por empresa

Exemplo:

- Free/Piloto;
- Starter;
- Growth;
- Pro.

### Cobrança variável

Possibilidades:

- por cliente ativo;
- por transação;
- por volume de pontos;
- por campanha;
- por unidade/loja.

### Recomendação inicial

Começar simples:

- plano mensal baixo;
- limite de clientes/transações;
- upgrade conforme uso.
- plano piloto por cluster ou associação local;
- eventual taxa por campanha avançada;
- eventual taxa por unidade/loja.

### Possível modelo futuro

- plano B2B para empresas;
- plano para redes/associações comerciais;
- taxa por campanha cruzada;
- taxa por volume de clientes ativos;
- produtos premium de analytics e IA.

## 25. Estimativa de custo operacional

Para MVP/piloto:

- Helius Developer: aproximadamente US$ 49/mês.
- Infra web/backend/banco: aproximadamente US$ 80 a US$ 250/mês.
- Solana fees: baixo custo, depende do volume.
- Wallet embedded: pode ser grátis no começo ou custar algumas centenas de dólares conforme MAU.
- Monitoramento/logs: aproximadamente US$ 20 a US$ 50/mês.

Estimativa total inicial:

```text
US$ 150 a US$ 650/mês
```

Não inclui:

- desenvolvimento;
- jurídico;
- design;
- aquisição de clientes;
- suporte;
- custos de eventual app nativo.

## 26. Perguntas em aberto

Antes de implementar, decidir:

1. O nome da plataforma.
2. Se a marca consumer será a principal e o B2B será "Empresas", "Business" ou "OS".
3. Qual será o cluster inicial: bairro, nicho, comunidade, universidade, shopping ou rede local.
4. Se o MVP usará Token-2022, SPL Token padrão ou simulação off-chain na primeira fase.
5. Se as wallets serão embedded, custodiais ou externas.
6. Se a empresa paga taxa fixa, por uso ou por campanha.
7. Se cada empresa terá seu próprio token desde o início.
8. Se os pontos expiram.
9. Se haverá transferência entre clientes.
10. Se os pontos podem ser usados entre empresas parceiras e sob quais regras.
11. Quais templates de campanha entram primeiro.
12. Como será a operação no ponto de venda: funcionário escaneia, cliente escaneia ou ambos.

## 27. Recomendação de implementação para agente

Implementar primeiro uma versão funcional com:

1. Next.js com duas áreas: carteira do consumidor e dashboard da empresa.
2. FastAPI backend.
3. PostgreSQL.
4. Modelo multi-tenant.
5. Criação de organização, localização e programa de fidelidade.
6. Carteira do consumidor com saldos por empresa.
7. Cadastro de cliente e wallet invisível/custodial.
8. QR Code de ganho/resgate com nonce e expiração.
9. Templates básicos de campanha.
10. Recompensas e resgates.
11. Ledger off-chain idempotente.
12. Integração inicial com Helius.
13. Criação de token/mint na Solana.
14. Emissão de pontos para cliente.
15. Burn/resgate de pontos.
16. Webhook receiver da Helius.
17. Dashboard com clientes, campanhas, pontos emitidos e resgates.

Evitar no primeiro ciclo:

- smart contract Anchor customizado;
- app nativo;
- marketplace aberto;
- IA complexa;
- regras avançadas;
- token negociável.
- transferência livre entre clientes;
- interoperabilidade ampla entre marcas.

## 28. Prompt sugerido para agente de desenvolvimento

```text
Você é um agente de desenvolvimento full-stack. Construa um MVP para uma carteira universal de benefícios tokenizados em Solana, com painel B2B para empresas e app/carteira B2C para consumidores.

Objetivo:
Permitir que empresas criem programas de fidelidade, campanhas e recompensas, enquanto consumidores veem pontos e benefícios de várias empresas em uma única carteira. A blockchain deve ser invisível para o usuário final.

Stack:
- Frontend: Next.js, TypeScript, Tailwind, shadcn/ui.
- Backend: Python, FastAPI, SQLAlchemy, Alembic.
- Banco: PostgreSQL.
- Blockchain: Solana, Helius RPC/Webhooks.
- Token: Token-2022 se viável; caso contrário SPL Token no primeiro protótipo.
- Infra local: Docker Compose.

Escopo inicial:
1. Criar autenticação simples.
2. Criar organização.
3. Criar localização/unidade da empresa.
4. Criar programa de fidelidade.
5. Criar token/mint na Solana via backend.
6. Cadastrar cliente.
7. Criar wallet invisível ou salvar wallet address do cliente.
8. Exibir carteira do consumidor com saldos por empresa.
9. Emitir pontos/token para o cliente via QR Code.
10. Criar templates básicos de campanha.
11. Criar recompensas.
12. Resgatar recompensa queimando tokens ou registrando burn.
13. Receber webhook da Helius e reconciliar transações.
14. Mostrar dashboard básico para empresas.
15. Mostrar descoberta simples de empresas participantes.

Requisitos:
- Não armazenar dados pessoais on-chain.
- Não permitir negociação livre dos tokens.
- Manter ledger off-chain complementar.
- Toda transação on-chain deve ser salva em onchain_transactions.
- Todo evento recebido da Helius deve ser salvo em webhook_events.
- A carteira do consumidor não deve expor termos cripto na experiência comum.
- QR Codes devem ter nonce, expiração e idempotência.
- O MVP deve suportar múltiplas empresas na mesma carteira de consumidor.
- Código modular e pronto para expansão.

Entregáveis:
- Estrutura de pastas.
- Backend FastAPI funcional.
- Migrations Alembic.
- Frontend com dashboard mínimo.
- Docker Compose para ambiente local.
- README com instruções de instalação.
- Arquivo .env.example.
```

## 29. Critérios de aceite do MVP

O MVP será considerado funcional quando:

1. Uma empresa conseguir criar um programa de fidelidade.
2. O sistema conseguir criar um token/mint para esse programa.
3. Um cliente conseguir ser cadastrado.
4. O cliente conseguir acessar uma carteira de benefícios.
5. O cliente conseguir ver saldos de pelo menos duas empresas na mesma carteira.
6. Uma recompensa conseguir ser cadastrada.
7. O cliente conseguir resgatar uma recompensa.
8. O sistema conseguir registrar a transação on-chain.
9. O webhook da Helius conseguir atualizar o status da transação.
10. O dashboard da empresa mostrar clientes, pontos emitidos e resgates.
11. Um QR Code expirado ou reutilizado indevidamente ser bloqueado.
12. Um template simples de campanha conseguir gerar uma campanha ativa.

## 30. Princípio final

A plataforma deve ser construída como uma carteira universal de benefícios e um SaaS de fidelidade para empresas, não como um app cripto.

A tese é:

> Empresas querem clientes recorrentes. Clientes querem benefícios simples de acompanhar e usar. Solana é apenas a infraestrutura invisível que torna os pontos programáveis, auditáveis, baratos e preparados para interoperabilidade entre marcas.
