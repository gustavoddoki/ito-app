# Goal do Agente: Carteira Universal de Benefícios

## Objetivo

Construir o MVP de uma **carteira universal de benefícios tokenizados em Solana** com duas faces:

1. **B2C:** carteira de benefícios onde consumidores veem pontos, recompensas, níveis e campanhas de várias empresas em um único lugar.
2. **B2B:** painel para empresas criarem programas de fidelidade, campanhas, recompensas e QR Codes de ganho/resgate.

A experiência deve parecer um produto simples de benefícios e fidelidade, não um app cripto. Solana deve ser infraestrutura invisível para emissão, saldo, auditoria e resgate de pontos tokenizados.

## Tese de produto

Empresas querem aumentar recompra, retenção e engajamento. Consumidores querem benefícios claros, fáceis de acompanhar e fáceis de usar.

A plataforma deve resolver os dois lados:

- empresas criam campanhas de fidelidade em poucos minutos;
- consumidores acessam todos os benefícios em uma carteira única;
- cada empresa pode ter seu próprio ponto/token;
- o usuário final nunca precisa entender wallet, gas, mint, seed phrase, DEX ou blockchain;
- no futuro, a rede permite campanhas e recompensas cruzadas entre marcas.

## Princípios obrigatórios

- Construir como **carteira universal de benefícios**, não como app cripto.
- Construir como **SaaS B2B de recompra**, não como experimento blockchain.
- Começar por um **cluster denso** de empresas, não por marcas espalhadas.
- Priorizar UX simples por QR Code, telefone/e-mail e PWA.
- Manter dados pessoais off-chain.
- Manter um ledger off-chain complementar ao on-chain.
- Não permitir negociação livre dos tokens.
- Não permitir conversão para dinheiro/Pix.
- Não prometer valorização ou retorno financeiro.
- Não expor termos cripto para o consumidor no fluxo comum.
- Toda operação de pontos deve ser idempotente e auditável.

## Escopo do MVP

### Consumidor

O consumidor deve conseguir:

- entrar por e-mail ou telefone;
- ter uma wallet invisível ou custodial;
- ver uma carteira com saldos por empresa;
- ver recompensas disponíveis por empresa;
- ver campanhas/missões ativas;
- escanear QR Code para ganhar pontos;
- resgatar recompensa;
- ver histórico de ganhos e resgates;
- descobrir empresas participantes do piloto.

### Empresa

A empresa deve conseguir:

- criar conta;
- criar organização;
- cadastrar localização/unidade;
- criar programa de fidelidade;
- definir nome dos pontos;
- criar token/mint da empresa em Solana;
- criar regras simples de pontuação;
- usar templates básicos de campanha;
- gerar QR Code de ganho/resgate;
- criar recompensas;
- confirmar resgates;
- ver dashboard com clientes, pontos emitidos, resgates e campanhas.

### Administrador

O administrador da plataforma deve conseguir:

- ver empresas cadastradas;
- ver programas criados;
- ver clientes e wallets;
- ver transações on-chain;
- ver eventos de webhook;
- ver eventos de erro;
- reprocessar eventos quando necessário.

## Stack alvo

### Frontend

- Next.js
- TypeScript
- Tailwind CSS
- shadcn/ui
- TanStack Query
- Recharts
- PWA mobile-first para o consumidor

### Backend

- Python
- FastAPI
- SQLAlchemy
- Alembic
- Pydantic
- PostgreSQL
- worker assíncrono para blockchain, webhooks e reconciliação

### Blockchain

- Solana
- Token-2022 preferencialmente
- SPL Token se Token-2022 atrasar o MVP
- Helius RPC
- Helius Webhooks
- Helius Enhanced Transactions API

## Entidades mínimas

Implementar ou preparar o modelo para:

- users
- organizations
- organization_members
- organization_locations
- customers
- customer_wallets
- loyalty_programs
- wallet_program_memberships
- wallet_balances
- reward_rules
- rewards
- campaigns
- campaign_templates
- partner_campaigns
- qr_codes
- points_ledger
- onchain_transactions
- redemptions
- webhook_events

## Serviços internos esperados

### BlockchainService

Responsável por:

- criar mint/token;
- criar token account;
- mintar pontos;
- queimar pontos;
- consultar saldo;
- enviar transações via Helius;
- verificar confirmação de transações.

### WalletService

Responsável por:

- criar ou localizar wallet invisível do consumidor;
- agregar saldos por empresa;
- exibir programas, recompensas e campanhas;
- reconciliar saldos indexados com dados on-chain;
- esconder complexidade cripto.

### LoyaltyService

Responsável por:

- calcular pontos;
- validar regras;
- criar registros no ledger;
- impedir emissão duplicada;
- aplicar limites;
- atualizar saldos indexados.

### RedemptionService

Responsável por:

- verificar saldo;
- reservar recompensa;
- iniciar burn/resgate;
- atualizar status;
- lidar com falha de transação;
- garantir idempotência.

### CampaignService

Responsável por:

- templates de campanha;
- missões;
- bônus;
- streaks;
- campanhas de retorno;
- campanhas cruzadas controladas.

### WebhookService

Responsável por:

- receber webhooks da Helius;
- salvar payload bruto;
- validar evento quando aplicável;
- reconciliar transações;
- atualizar status no banco;
- permitir reprocessamento.

### DiscoveryService

Responsável por:

- listar empresas participantes;
- exibir marcas do cluster;
- destacar recompensas disponíveis;
- sugerir benefícios relevantes.

## Fluxos principais

### Criar programa

Empresa cria conta -> cria organização -> cadastra localização -> cria programa -> backend cria mint/token -> salva mint address -> empresa configura regras e recompensas -> programa fica ativo.

### Ganhar pontos

Cliente compra -> cliente ou funcionário escaneia QR Code -> backend valida nonce, expiração e regra -> backend cria evento no ledger -> backend envia transação on-chain -> Helius confirma -> banco atualiza status -> carteira mostra saldo.

### Resgatar recompensa

Cliente escolhe recompensa -> backend verifica saldo -> backend reserva recompensa -> backend inicia burn/resgate -> Helius confirma -> banco marca resgate como confirmado -> empresa confirma entrega.

### Ver carteira multi-marcas

Cliente entra -> backend localiza/cria customer -> backend localiza/cria wallet -> backend busca saldos indexados -> reconcilia on-chain quando necessário -> cliente vê cartões por empresa com pontos, recompensas e campanhas.

## Antifraude mínimo

- QR Code com nonce único.
- Expiração de QR Code.
- Limite de uso por QR Code.
- Limite de pontos por cliente por dia.
- Limite de pontos por empresa por dia.
- Validação por funcionário ou empresa quando necessário.
- Bloqueio de QR reutilizado indevidamente.
- Detecção de múltiplas contas por telefone/e-mail.
- Logs de IP/device quando aplicável.
- Idempotência em emissão e resgate.
- Reconciliação entre ledger off-chain e eventos on-chain.

## Templates iniciais de campanha

Implementar pelo menos alguns destes:

- volte em até 7 dias;
- compre 3 e ganhe 1;
- pontos em dobro em dia fraco;
- indique um amigo;
- primeira compra do mês;
- recompensa para cliente sumido.

## Fora do escopo do MVP

- app nativo iOS/Android;
- marketplace aberto;
- DEX;
- DeFi;
- staking;
- conversão para dinheiro/Pix;
- negociação dos tokens;
- token com promessa financeira;
- transferência livre entre clientes;
- interoperabilidade aberta entre qualquer empresa;
- IA avançada;
- Anchor program customizado complexo;
- integrações profundas com PDV.

## Critérios de aceite

O MVP só deve ser considerado funcional quando:

1. Uma empresa conseguir criar organização, localização e programa.
2. O sistema conseguir criar token/mint para o programa.
3. Um cliente conseguir se cadastrar.
4. O cliente conseguir acessar uma carteira de benefícios.
5. A carteira conseguir mostrar saldos de pelo menos duas empresas.
6. A empresa conseguir criar recompensa.
7. A empresa conseguir criar campanha a partir de template.
8. O cliente conseguir ganhar pontos via QR Code.
9. O cliente conseguir resgatar recompensa.
10. O sistema conseguir registrar a transação on-chain.
11. O webhook da Helius conseguir atualizar o status da transação.
12. O dashboard da empresa mostrar clientes, pontos emitidos, campanhas e resgates.
13. QR Code expirado ou reutilizado indevidamente ser bloqueado.
14. O fluxo comum do consumidor não expor linguagem cripto.

## Ordem recomendada de implementação

1. Estrutura do projeto e Docker Compose.
2. Backend FastAPI, banco e migrations.
3. Modelos multi-tenant e autenticação simples.
4. Dashboard B2B básico.
5. Carteira B2C mobile-first.
6. Ledger off-chain.
7. QR Code de ganho/resgate.
8. Recompensas.
9. Templates de campanha.
10. Integração com Helius/Solana.
11. Webhooks e reconciliação.
12. Dashboard de métricas.
13. Discovery simples de empresas participantes.

## Métrica norte

A métrica norte do MVP é:

> Clientes retornando ou resgatando benefícios por causa de campanhas criadas na plataforma.

Métricas secundárias:

- empresas ativas;
- consumidores ativos;
- empresas por carteira;
- pontos emitidos;
- pontos resgatados;
- campanhas ativas;
- conversão por campanha;
- resgates por empresa;
- retenção de consumidores;
- clientes compartilhados entre empresas do cluster.

## Frase-guia

> Empresas querem clientes recorrentes. Clientes querem benefícios simples de acompanhar e usar. Solana é apenas a infraestrutura invisível que torna os pontos programáveis, auditáveis, baratos e preparados para interoperabilidade entre marcas.
