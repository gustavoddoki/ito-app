# Decisao da UF Piloto: Parana (Curitiba)

## Decisao

**GO COM REVISAO** para um piloto controlado em Curitiba e, tecnicamente, em todo o Estado do Parana.

Data da avaliacao: 10 de julho de 2026.

Curitiba nao possui um sistema municipal separado para NFC-e. A autorizacao e a consulta da nota de varejo sao mantidas pela Secretaria da Fazenda do Estado do Parana (SEFA-PR). A plataforma deve reconhecer a UF `PR` na chave e usar o adaptador estadual do Parana.

Fontes oficiais consultadas:

- [QR Code NFC-e no Parana](https://sped.fazenda.pr.gov.br/NFCe/Pagina/QR-Code)
- [Web Services e URL oficial da consulta NFC-e](https://sped.fazenda.pr.gov.br/NFCe/Pagina/Web-Services-NFC-e)
- [Servico oficial de consulta de NFC-e](https://sgt.fazenda.pr.gov.br/servicos/Economia-e-Financas/Documentos-fiscais-eletronicos/Consultar-NFC-e-nota-fiscal-do-consumidor-eletronica-gzNEE1NO)
- [Consulta publica oficial usada no teste controlado](https://www.fazenda.pr.gov.br/nfce/qrcode?p=41240908403159000169650010000208571548369433%7C2%7C1%7C1%7C22B41AC94FACCFAD76931B4DD7A72CF312D73B26)

## O que permanece nacional

- chave de acesso com 44 digitos;
- digito verificador;
- modelo NFC-e 65;
- identificacao da UF e do CNPJ dentro da chave;
- QR Code nas versoes padronizadas;
- separacao entre producao e homologacao.

## O que muda por estado

- dominio e URL da consulta publica;
- HTML e mensagens retornadas;
- disponibilidade e limites do portal;
- tratamento de erro, cancelamento e contingencia;
- monitoramento de alteracoes no portal.

## Evidencia tecnica esperada

O teste vivo opt-in `backend/tests_fiscal_live.py` consulta uma NFC-e publica do Parana e deve normalizar:

```text
status: authorized
cnpj: 08403159000169
amount_cents: 7165
issued_at: 2024-09-20 12:59:14-03:00
http_status: 200
```

O adaptador nao armazena o HTML integral. Mantem apenas resultado normalizado, codigo da tentativa e hash da evidencia.

## Limites confirmados

- A consulta publica e uma pagina para o consumidor, nao uma API contratual.
- Os WebServices fiscais SOAP sao voltados ao contribuinte e nao eliminam a necessidade do adaptador publico no modelo sem PDV.
- Mudancas no HTML podem exigir atualizacao do adaptador.
- Indisponibilidade, CAPTCHA, resposta desconhecida ou ausencia de valor/data nunca aprovam tokens.
- Nota de outra UF deve ir para `unsupported_state` enquanto o respectivo adaptador nao estiver homologado.

## Regra operacional do piloto

- Configurar `FISCAL_PILOT_UF=PR`.
- Ativar `FISCAL_VALIDATION_MODE=remote` somente no ambiente controlado do piloto.
- Aceitar apenas NFC-e modelo 65 em producao.
- Comecar por CNPJs de empresas localizadas em Curitiba.
- Manter limites conservadores por conta, dispositivo e CNPJ.
- Enviar resposta inconclusiva para revisao, sem mint.
- Monitorar taxa de extracao e desligar o mint fiscal se o portal mudar.
- Confirmar termos operacionais e tratamento de dados antes de escalar o volume.

## Criterio para sair do piloto

O adaptador pode ser considerado estavel depois de pelo menos 30 dias com:

- taxa de extracao valida acima de 98%;
- nenhuma emissao duplicada;
- nenhuma aprovacao de nota cancelada conhecida;
- alertas ativos para mudanca de resposta;
- procedimento de revisao com prazo definido;
- confirmacao juridica para o volume de consultas planejado.
