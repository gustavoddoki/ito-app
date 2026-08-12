"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, RefreshCw, X } from "lucide-react";
import { useState } from "react";
import { apiGet, apiPost } from "@/lib/api";

type Overview = Record<string, number>;
type WalletRecord = {
  id: string;
  organization_id?: string;
  customer_id?: string;
  wallet_address: string;
  provider: string;
  custody_status: string;
};
type OnchainTransaction = {
  id: string;
  transaction_type: string;
  signature: string;
  status: string;
  error_message?: string | null;
};
type WebhookEvent = {
  id: string;
  provider: string;
  event_type: string;
  signature: string | null;
  processed: boolean;
  error_message: string | null;
};
type PartnerCampaign = {
  id: string;
  title: string;
  status: string;
  primary_organization_id: string;
  partner_organization_id: string;
};
type FiscalClaim = {
  claim_id: string;
  access_key_masked: string;
  issuer_cnpj_masked: string;
  uf: string;
  status: string;
  status_label: string;
  points_amount: number | null;
  rejection_reason: string | null;
  submitted_at: string;
};

export function AdminClient() {
  const [status, setStatus] = useState("Carregando visao operacional...");
  const queryClient = useQueryClient();

  const overviewQuery = useQuery({
    queryKey: ["admin-overview"],
    queryFn: async () => {
      const data = await apiGet<Overview>("/admin/overview");
      setStatus("Admin atualizado.");
      return data;
    }
  });

  const organizationWalletsQuery = useQuery({
    queryKey: ["admin-organization-wallets"],
    queryFn: () => apiGet<WalletRecord[]>("/admin/organization-wallets")
  });

  const customerWalletsQuery = useQuery({
    queryKey: ["admin-customer-wallets"],
    queryFn: () => apiGet<WalletRecord[]>("/admin/customer-wallets")
  });

  const transactionsQuery = useQuery({
    queryKey: ["admin-onchain-transactions"],
    queryFn: () => apiGet<OnchainTransaction[]>("/admin/onchain-transactions")
  });

  const webhooksQuery = useQuery({
    queryKey: ["admin-webhook-events"],
    queryFn: () => apiGet<WebhookEvent[]>("/admin/webhook-events")
  });

  const partnerCampaignsQuery = useQuery({
    queryKey: ["admin-partner-campaigns"],
    queryFn: () => apiGet<PartnerCampaign[]>("/admin/partner-campaigns")
  });

  const fiscalClaimsQuery = useQuery({
    queryKey: ["admin-fiscal-claims"],
    queryFn: () => apiGet<FiscalClaim[]>("/admin/fiscal-claims")
  });

  async function refreshAdmin() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["admin-overview"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-organization-wallets"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-customer-wallets"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-onchain-transactions"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-webhook-events"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-partner-campaigns"] }),
      queryClient.invalidateQueries({ queryKey: ["admin-fiscal-claims"] })
    ]);
  }

  const reprocessWebhookMutation = useMutation({
    mutationFn: (eventId: string) => apiPost(`/admin/webhook-events/${eventId}/reprocess`),
    onSuccess: async () => {
      await refreshAdmin();
      setStatus("Webhook reprocessado.");
    },
    onError: () => setStatus("Nao foi possivel reprocessar o webhook.")
  });

  const seedMutation = useMutation({
    mutationFn: () => apiPost("/dev/seed"),
    onSuccess: async () => {
      await refreshAdmin();
      setStatus("Demo criada.");
    },
    onError: () => setStatus("Nao foi possivel criar a demo.")
  });

  const reprocessFiscalMutation = useMutation({
    mutationFn: (claimId: string) => apiPost(`/admin/fiscal-claims/${claimId}/reprocess`),
    onSuccess: async () => {
      await refreshAdmin();
      setStatus("Nota reprocessada.");
    },
    onError: () => setStatus("Esta nota nao pode ser reprocessada automaticamente.")
  });

  const decideFiscalMutation = useMutation({
    mutationFn: ({ claimId, decision }: { claimId: string; decision: "approved" | "rejected" }) =>
      apiPost(`/admin/fiscal-claims/${claimId}/decision`, {
        decision,
        reason: decision === "approved" ? "Aprovacao manual apos conferencia fiscal." : "Nota recusada na revisao manual.",
        points_amount: decision === "approved" ? 10 : undefined
      }),
    onSuccess: async () => {
      await refreshAdmin();
      setStatus("Decisao registrada na trilha de auditoria.");
    },
    onError: () => setStatus("Nao foi possivel registrar a decisao.")
  });

  const overview = overviewQuery.data ?? null;
  const cards = overview
    ? [
        ["Empresas", overview.organizations],
        ["Wallets empresa", overview.organization_wallets],
        ["Programas", overview.programs],
        ["Campanhas parceiras", overview.partner_campaigns],
        ["Clientes", overview.customers],
        ["Transacoes", overview.onchain_transactions],
        ["Webhooks", overview.webhook_events],
        ["Erros webhook", overview.webhook_errors],
        ["Erros transacao", overview.transaction_errors],
        ["Resgates", overview.redemptions],
        ["Notas fiscais", overview.fiscal_claims],
        ["Notas pendentes", overview.fiscal_claims_pending]
      ]
    : [
        ["Empresas", 12],
        ["Wallets empresa", 12],
        ["Programas", 18],
        ["Campanhas parceiras", 0],
        ["Clientes", 1284],
        ["Transacoes", 8420],
        ["Webhooks", 8417],
        ["Erros webhook", 0],
        ["Erros transacao", 0],
        ["Resgates", 73]
      ];

  return (
    <>
      <h1>Admin da plataforma</h1>
      <p className="muted">Visao operacional para acompanhar empresas, programas, transacoes, webhooks e erros.</p>
      <div className="nav" style={{ justifyContent: "flex-start" }}>
        <button className="button primary" onClick={() => seedMutation.mutate()} disabled={seedMutation.isPending}>
          Criar demo
        </button>
        <button className="button" onClick={refreshAdmin}>
          Atualizar
        </button>
      </div>
      <p className="muted">{overviewQuery.isError ? "Backend indisponivel. Exibindo valores de referencia." : status}</p>

      <section className="grid cols-3" style={{ marginTop: 20 }}>
        {cards.map(([label, value]) => (
          <article className="card" key={label}>
            <div className="metric">{value}</div>
            <div className="muted">{label}</div>
          </article>
        ))}
      </section>

      <h2 className="section-title">Wallets empresariais</h2>
      <section className="panel">
        {(organizationWalletsQuery.data ?? []).slice(0, 6).map((wallet) => (
          <div className="benefit-row" key={wallet.id}>
            <strong className="address-line">{wallet.wallet_address}</strong>
            <span className="badge blue">{wallet.provider}</span>
          </div>
        ))}
        {!organizationWalletsQuery.data?.length ? <p className="muted">Nenhuma wallet empresarial carregada.</p> : null}
      </section>

      <h2 className="section-title">Analise de notas fiscais</h2>
      <section className="panel">
        {(fiscalClaimsQuery.data ?? []).slice(0, 20).map((claim) => (
          <div className="benefit-row" key={claim.claim_id}>
            <div>
              <strong>{claim.access_key_masked}</strong>
              <p className="muted">{claim.issuer_cnpj_masked} · {claim.uf} · {new Date(claim.submitted_at).toLocaleString("pt-BR")}</p>
              {claim.rejection_reason ? <p className="claim-reason">{claim.rejection_reason}</p> : null}
            </div>
            <div className="admin-claim-actions">
              <span className={`badge ${claim.status === "confirmed" ? "green" : claim.status === "rejected" ? "coral" : "blue"}`}>{claim.status_label}</span>
              {["validation_error", "pending_review"].includes(claim.status) ? (
                <>
                  <button className="icon-action" title="Reprocessar" aria-label="Reprocessar nota" onClick={() => reprocessFiscalMutation.mutate(claim.claim_id)}><RefreshCw size={17} /></button>
                  <button className="icon-action approve" title="Aprovar" aria-label="Aprovar nota" onClick={() => decideFiscalMutation.mutate({ claimId: claim.claim_id, decision: "approved" })}><Check size={17} /></button>
                  <button className="icon-action reject" title="Recusar" aria-label="Recusar nota" onClick={() => decideFiscalMutation.mutate({ claimId: claim.claim_id, decision: "rejected" })}><X size={17} /></button>
                </>
              ) : null}
            </div>
          </div>
        ))}
        {!fiscalClaimsQuery.data?.length ? <p className="muted">Nenhuma nota aguardando analise.</p> : null}
      </section>

      <h2 className="section-title">Wallets de clientes</h2>
      <section className="panel">
        {(customerWalletsQuery.data ?? []).slice(0, 6).map((wallet) => (
          <div className="benefit-row" key={wallet.id}>
            <strong className="address-line">{wallet.wallet_address}</strong>
            <span className="badge">{wallet.custody_status}</span>
          </div>
        ))}
        {!customerWalletsQuery.data?.length ? <p className="muted">Nenhuma wallet de cliente carregada.</p> : null}
      </section>

      <h2 className="section-title">Transacoes recentes</h2>
      <section className="panel">
        {(transactionsQuery.data ?? []).slice(0, 8).map((tx) => (
          <div className="benefit-row" key={tx.id}>
            <div>
              <strong>{tx.transaction_type}</strong>
              <p className="address-line">{tx.signature}</p>
              {tx.error_message ? <p className="muted">{tx.error_message}</p> : null}
            </div>
            <span className={`badge ${tx.status === "failed" ? "coral" : "blue"}`}>{tx.status}</span>
          </div>
        ))}
        {!transactionsQuery.data?.length ? <p className="muted">Nenhuma transacao carregada.</p> : null}
      </section>

      <h2 className="section-title">Campanhas parceiras</h2>
      <section className="panel">
        {(partnerCampaignsQuery.data ?? []).slice(0, 8).map((campaign) => (
          <div className="benefit-row" key={campaign.id}>
            <div>
              <strong>{campaign.title}</strong>
              <p className="address-line">
                {campaign.primary_organization_id} + {campaign.partner_organization_id}
              </p>
            </div>
            <span className={`badge ${campaign.status === "active" ? "green" : "blue"}`}>{campaign.status}</span>
          </div>
        ))}
        {!partnerCampaignsQuery.data?.length ? <p className="muted">Nenhuma campanha parceira carregada.</p> : null}
      </section>

      <h2 className="section-title">Webhooks</h2>
      <section className="panel">
        {(webhooksQuery.data ?? []).slice(0, 8).map((event) => (
          <div className="benefit-row" key={event.id}>
            <div>
              <strong>{event.event_type}</strong>
              <p className="address-line">{event.signature ?? "sem assinatura"}</p>
              {event.error_message ? <p className="muted">{event.error_message}</p> : null}
            </div>
            <div className="nav" style={{ justifyContent: "flex-end" }}>
              <span className={`badge ${event.error_message ? "coral" : "green"}`}>{event.processed ? "processado" : "pendente"}</span>
              <button className="button" onClick={() => reprocessWebhookMutation.mutate(event.id)} disabled={reprocessWebhookMutation.isPending}>
                Reprocessar
              </button>
            </div>
          </div>
        ))}
        {!webhooksQuery.data?.length ? <p className="muted">Nenhum webhook carregado.</p> : null}
      </section>
    </>
  );
}
