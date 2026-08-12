"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiGet, apiPost } from "@/lib/api";
import { businessMetrics, campaignTemplates } from "@/lib/mock-data";

type Template = { key: string; name: string; description: string };
type DiscoverCompany = { organization_name: string; program_id: string; rewards: { title: string; points_cost: number }[] };
type SeedResponse = { program_ids: string[] };
type OrganizationResponse = { id: string; name: string; slug: string };
type ProgramResponse = { id: string; mint_address: string | null };
type Dashboard = {
  program: { id: string; organization_id: string; name: string; mint_address: string | null; token_symbol: string };
  organization_wallet: { wallet_address: string; provider: string; custody_status: string } | null;
  metrics: { points_emitted: number; points_redeemed: number; active_customers: number };
  campaigns: { id: string; name: string }[];
  rewards: { id: string; title: string; points_cost: number }[];
  qr_codes: { id: string; nonce: string; qr_type: string; points_amount: number; used_count: number; max_uses: number }[];
  redemptions: { id: string; reward_id: string; customer_id: string; points_cost: number; status: string; fulfilled_at: string | null }[];
  customers: { id: string; name: string | null; email: string | null; phone: string | null; balance: number; last_activity_at: string | null }[];
  recent_transactions: { id: string; transaction_type: string; signature: string; status: string }[];
  fiscal_identities: { id: string; cnpj: string; legal_name: string; uf: string; active: boolean }[];
  fiscal_claims: { claim_id: string; access_key_masked: string; status: string; status_label: string; points_amount: number | null; submitted_at: string }[];
};

function eventLabel(type: string) {
  const labels: Record<string, string> = {
    create_mint: "Programa registrado",
    create_token_account: "Cliente habilitado",
    mint_points: "Pontos adicionados",
    burn_points: "Resgate confirmado"
  };
  return labels[type] ?? type.replaceAll("_", " ");
}

export function BusinessClient() {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [companies, setCompanies] = useState<DiscoverCompany[]>([]);
  const [programId, setProgramId] = useState("");
  const [status, setStatus] = useState("Carregue a demo para ver dados reais.");
  const [ownerEmail, setOwnerEmail] = useState("owner@piloto.local");
  const [ownerName, setOwnerName] = useState("Dono Piloto");
  const [businessName, setBusinessName] = useState("Loja Piloto");
  const [businessSlug, setBusinessSlug] = useState("loja-piloto");
  const [businessCategory, setBusinessCategory] = useState("Varejo");
  const [locationName, setLocationName] = useState("Unidade Centro");
  const [programName, setProgramName] = useState("Clube Piloto");
  const [pointsName, setPointsName] = useState("Pontos");
  const [tokenSymbol, setTokenSymbol] = useState("PILOT");
  const [ruleName, setRuleName] = useState("Compra padrao");
  const [rulePoints, setRulePoints] = useState("10");
  const [fiscalCnpj, setFiscalCnpj] = useState("12345678000195");
  const [fiscalLegalName, setFiscalLegalName] = useState("Loja Piloto LTDA");
  const [fiscalUf, setFiscalUf] = useState("PR");
  const [rewardTitle, setRewardTitle] = useState("Cafe gratis");
  const [rewardCost, setRewardCost] = useState("50");
  const [rewardStock, setRewardStock] = useState("20");
  const queryClient = useQueryClient();

  const baseQuery = useQuery({
    queryKey: ["business-base"],
    queryFn: async () => {
      const [templateData, companyData] = await Promise.all([
        apiGet<Template[]>("/campaign-templates"),
        apiGet<DiscoverCompany[]>("/wallet/discover")
      ]);
      setTemplates(templateData);
      setCompanies(companyData);
      if (companyData[0]?.program_id) {
        setProgramId(companyData[0].program_id);
      }
      return { templateData, companyData };
    }
  });

  const dashboardQuery = useQuery({
    queryKey: ["business-dashboard", programId],
    queryFn: () => apiGet<Dashboard>(`/business/programs/${programId}/dashboard`),
    enabled: Boolean(programId)
  });

  const seedMutation = useMutation({
    mutationFn: () => apiPost<SeedResponse>("/dev/seed"),
    onSuccess: async (seed) => {
      setProgramId(seed.program_ids[0]);
      await queryClient.invalidateQueries({ queryKey: ["business-base"] });
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", seed.program_ids[0]] });
      setStatus("Demo criada.");
    },
    onError: () => setStatus("Não foi possível criar a demo.")
  });

  const workspaceMutation = useMutation({
    mutationFn: async () => {
      await apiPost("/business/auth/login", { email: ownerEmail, name: ownerName });
      const organization = await apiPost<OrganizationResponse>("/organizations", {
        name: businessName,
        slug: businessSlug,
        category: businessCategory,
        owner_email: ownerEmail,
        owner_name: ownerName
      });
      await apiPost(`/organizations/${organization.id}/locations`, {
        name: locationName,
        city: "Curitiba",
        actor_email: ownerEmail
      });
      const program = await apiPost<ProgramResponse>(`/organizations/${organization.id}/programs`, {
        name: programName,
        points_name: pointsName,
        token_symbol: tokenSymbol,
        actor_email: ownerEmail
      });
      return { organization, program };
    },
    onSuccess: async ({ program }) => {
      setProgramId(program.id);
      await queryClient.invalidateQueries({ queryKey: ["business-base"] });
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", program.id] });
      setStatus("Empresa criada.");
    },
    onError: () => setStatus("Nao foi possivel criar a empresa.")
  });

  const redeemQrMutation = useMutation({
    mutationFn: (rewardId: string) => apiPost(`/programs/${programId}/qr/redeem`, { reward_id: rewardId, max_uses: 1, expires_in_minutes: 15 }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", programId] });
      setStatus("QR de resgate gerado.");
    },
    onError: () => setStatus("Selecione um programa e uma recompensa antes de gerar QR de resgate.")
  });

  const ruleMutation = useMutation({
    mutationFn: () =>
      apiPost(`/programs/${programId}/rules`, {
        name: ruleName,
        rule_type: "fiscal_proportional",
        points_amount: Number(rulePoints),
        spend_amount: 100,
        min_spend_amount_cents: 100,
        max_points_per_invoice: 500,
        submission_window_days: 7,
        actor_email: ownerEmail
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", programId] });
      setStatus("Regra criada.");
    },
    onError: () => setStatus("Nao foi possivel criar a regra.")
  });

  const fiscalIdentityMutation = useMutation({
    mutationFn: () => {
      if (!dashboard) throw new Error("Programa nao carregado");
      return apiPost(`/organizations/${dashboard.program.organization_id}/fiscal-identities`, {
        loyalty_program_id: dashboard.program.id,
        cnpj: fiscalCnpj,
        legal_name: fiscalLegalName,
        uf: fiscalUf,
        actor_email: ownerEmail
      });
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", programId] });
      setStatus("CNPJ fiscal cadastrado.");
    },
    onError: () => setStatus("Nao foi possivel cadastrar o CNPJ. Verifique se ele ja esta em uso.")
  });

  const rewardMutation = useMutation({
    mutationFn: () =>
      apiPost(`/programs/${programId}/rewards`, {
        title: rewardTitle,
        points_cost: Number(rewardCost),
        stock_quantity: Number(rewardStock),
        actor_email: ownerEmail
      }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", programId] });
      await queryClient.invalidateQueries({ queryKey: ["business-base"] });
      setStatus("Recompensa criada.");
    },
    onError: () => setStatus("Nao foi possivel criar a recompensa.")
  });

  const campaignMutation = useMutation({
    mutationFn: (templateKey: string) => apiPost(`/programs/${programId}/campaigns`, { template_key: templateKey, actor_email: ownerEmail }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", programId] });
      setStatus("Campanha criada.");
    },
    onError: () => setStatus("Selecione um programa antes de criar campanha.")
  });

  const fulfillMutation = useMutation({
    mutationFn: (redemptionId: string) => apiPost(`/redemptions/${redemptionId}/fulfill`, { status: "fulfilled" }),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ["business-dashboard", programId] });
      setStatus("Entrega confirmada.");
    },
    onError: () => setStatus("Nao foi possivel confirmar a entrega.")
  });

  const dashboard = dashboardQuery.data ?? null;
  const realMetrics = dashboard
    ? [
        { label: "Clientes ativos", value: String(dashboard.metrics.active_customers) },
        { label: "Pontos emitidos", value: String(dashboard.metrics.points_emitted) },
        { label: "Pontos resgatados", value: String(dashboard.metrics.points_redeemed) },
        { label: "Campanhas ativas", value: String(dashboard.campaigns.length) }
      ]
    : businessMetrics;
  const chartMetrics = realMetrics.map((metric) => ({
    ...metric,
    value: Number(String(metric.value).replace(/\D/g, "")) || 0
  }));

  return (
    <>
      <section>
        <h1>Painel da empresa</h1>
        <p className="muted">Cadastre seus CNPJs, configure pontos e acompanhe as notas enviadas pelos clientes.</p>
        <div className="nav" style={{ justifyContent: "flex-start" }}>
          <button className="button primary" onClick={() => seedMutation.mutate()}>
            Criar demo
          </button>
          <button className="button" onClick={() => dashboardQuery.refetch()}>
            Atualizar painel
          </button>
        </div>
        <p className="muted">{baseQuery.isError ? "Backend indisponível. Exibindo prévia local." : status}</p>
      </section>

      <h2 className="section-title">Criar empresa</h2>
      <section className="panel">
        <div className="form-grid">
          <label>
            E-mail do dono
            <input value={ownerEmail} onChange={(event) => setOwnerEmail(event.target.value)} />
          </label>
          <label>
            Nome do dono
            <input value={ownerName} onChange={(event) => setOwnerName(event.target.value)} />
          </label>
          <label>
            Nome da empresa
            <input value={businessName} onChange={(event) => setBusinessName(event.target.value)} />
          </label>
          <label>
            Slug
            <input value={businessSlug} onChange={(event) => setBusinessSlug(event.target.value)} />
          </label>
          <label>
            Categoria
            <input value={businessCategory} onChange={(event) => setBusinessCategory(event.target.value)} />
          </label>
          <label>
            Unidade
            <input value={locationName} onChange={(event) => setLocationName(event.target.value)} />
          </label>
          <label>
            Programa
            <input value={programName} onChange={(event) => setProgramName(event.target.value)} />
          </label>
          <label>
            Nome dos pontos
            <input value={pointsName} onChange={(event) => setPointsName(event.target.value)} />
          </label>
          <label>
            Identificador dos pontos
            <input value={tokenSymbol} onChange={(event) => setTokenSymbol(event.target.value.toUpperCase())} />
          </label>
        </div>
        <div className="nav" style={{ justifyContent: "flex-start", marginTop: 16 }}>
          <button className="button primary" onClick={() => workspaceMutation.mutate()} disabled={workspaceMutation.isPending}>
            Criar empresa
          </button>
        </div>
      </section>

      <section className="grid cols-3" style={{ marginTop: 20 }}>
        {realMetrics.map((metric) => (
          <article className="card" key={metric.label}>
            <div className="metric">{metric.value}</div>
            <div className="muted">{metric.label}</div>
          </article>
        ))}
      </section>

      {dashboard ? (
        <>
          <h2 className="section-title">Identidade do programa</h2>
          <section className="grid cols-2">
            <article className="panel">
              <h2>Conta operacional</h2>
              <p className="address-line">{dashboard.organization_wallet?.wallet_address ?? "Conta nao encontrada"}</p>
              <span className="badge blue">{dashboard.organization_wallet?.provider ?? "sem provider"}</span>
            </article>
            <article className="panel">
              <h2>Registro do programa</h2>
              <p className="address-line">{dashboard.program.mint_address ?? "Registro pendente"}</p>
              <span className="badge">{dashboard.program.token_symbol}</span>
            </article>
          </section>
        </>
      ) : null}

      <h2 className="section-title">Métricas do programa</h2>
      <section className="panel" style={{ height: 280 }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartMetrics}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="label" tick={{ fontSize: 12 }} />
            <YAxis allowDecimals={false} />
            <Tooltip />
            <Bar dataKey="value" fill="#0f7b62" radius={[4, 4, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </section>

      <h2 className="section-title">Configurar programa</h2>
      <section className="grid cols-2">
        <article className="panel">
          <h2>Regra da nota fiscal</h2>
          <div className="form-grid two">
            <label>
              Nome da regra
              <input value={ruleName} onChange={(event) => setRuleName(event.target.value)} />
            </label>
            <label>
              Pontos por R$ 1
              <input value={rulePoints} onChange={(event) => setRulePoints(event.target.value)} type="number" min="1" />
            </label>
          </div>
          <button className="button primary" onClick={() => ruleMutation.mutate()} disabled={!programId || ruleMutation.isPending} style={{ marginTop: 14 }}>
            Criar regra
          </button>
        </article>
        <article className="panel">
          <h2>Recompensa</h2>
          <div className="form-grid">
            <label>
              Titulo
              <input value={rewardTitle} onChange={(event) => setRewardTitle(event.target.value)} />
            </label>
            <label>
              Custo
              <input value={rewardCost} onChange={(event) => setRewardCost(event.target.value)} type="number" min="1" />
            </label>
            <label>
              Estoque
              <input value={rewardStock} onChange={(event) => setRewardStock(event.target.value)} type="number" min="1" />
            </label>
          </div>
          <button className="button primary" onClick={() => rewardMutation.mutate()} disabled={!programId || rewardMutation.isPending} style={{ marginTop: 14 }}>
            Criar recompensa
          </button>
        </article>
      </section>

      <h2 className="section-title">CNPJ participante</h2>
      <section className="panel">
        <div className="form-grid">
          <label>
            CNPJ
            <input value={fiscalCnpj} onChange={(event) => setFiscalCnpj(event.target.value)} inputMode="numeric" maxLength={18} />
          </label>
          <label>
            Razao social
            <input value={fiscalLegalName} onChange={(event) => setFiscalLegalName(event.target.value)} />
          </label>
          <label>
            UF
            <input value={fiscalUf} onChange={(event) => setFiscalUf(event.target.value.toUpperCase())} maxLength={2} />
          </label>
        </div>
        <button className="button primary" onClick={() => fiscalIdentityMutation.mutate()} disabled={!dashboard || fiscalIdentityMutation.isPending} style={{ marginTop: 14 }}>
          Cadastrar CNPJ
        </button>
        {dashboard?.fiscal_identities.map((identity) => (
          <div className="benefit-row" key={identity.id}>
            <div><strong>{identity.legal_name}</strong><p className="muted">{identity.cnpj} · {identity.uf}</p></div>
            <span className={`badge ${identity.active ? "green" : "coral"}`}>{identity.active ? "ativo" : "pausado"}</span>
          </div>
        ))}
      </section>

      <h2 className="section-title">Notas recebidas</h2>
      <section className="panel">
        {dashboard?.fiscal_claims.length ? dashboard.fiscal_claims.map((claim) => (
          <div className="benefit-row" key={claim.claim_id}>
            <div><strong>{claim.access_key_masked}</strong><p className="muted">{new Date(claim.submitted_at).toLocaleString("pt-BR")}</p></div>
            <div className="claim-result">
              {claim.points_amount ? <strong>{claim.points_amount} pontos</strong> : null}
              <span className={`badge ${claim.status === "confirmed" ? "green" : claim.status === "rejected" ? "coral" : "blue"}`}>{claim.status_label}</span>
            </div>
          </div>
        )) : <p className="muted">Nenhuma nota recebida para este programa.</p>}
      </section>

      <h2 className="section-title">Templates de campanha</h2>
      <section className="grid cols-3">
        {(templates.length > 0 ? templates : campaignTemplates.map((name) => ({ key: name, name, description: "Template pronto para ativar." }))).map((template) => (
          <article className="card" key={template.key}>
            <h3>{template.name}</h3>
            <p className="muted">{template.description}</p>
            <button className="button" onClick={() => campaignMutation.mutate(template.key)} disabled={!programId || campaignMutation.isPending}>
              Criar campanha
            </button>
          </article>
        ))}
      </section>

      {dashboard?.campaigns.length ? (
        <>
          <h2 className="section-title">Campanhas criadas</h2>
          <section className="panel">
            {dashboard.campaigns.map((campaign) => (
              <div className="benefit-row" key={campaign.id}>
                <strong>{campaign.name}</strong>
                <span className="badge blue">ativa</span>
              </div>
            ))}
          </section>
        </>
      ) : null}

      {dashboard?.rewards.length ? (
        <>
          <h2 className="section-title">Recompensas</h2>
          <section className="grid cols-3">
            {dashboard.rewards.map((reward) => (
              <article className="card" key={reward.id}>
                <h3>{reward.title}</h3>
                <p className="muted">{reward.points_cost} pontos</p>
                <button className="button" onClick={() => redeemQrMutation.mutate(reward.id)} disabled={redeemQrMutation.isPending}>
                  Gerar QR resgate
                </button>
              </article>
            ))}
          </section>
        </>
      ) : null}

      <h2 className="section-title">Empresas no cluster</h2>
      <section className="grid cols-2">
        {companies.map((company) => (
          <article className="panel" key={company.program_id}>
            <h2>{company.organization_name}</h2>
            <p className="muted">{company.rewards[0]?.title ?? "Sem recompensa ativa"}</p>
            <button className="button" onClick={() => setProgramId(company.program_id)}>
              Selecionar
            </button>
          </article>
        ))}
      </section>

      {dashboard?.qr_codes.some((qr) => qr.qr_type === "redeem") ? (
        <>
          <h2 className="section-title">QR Codes gerados</h2>
          <section className="panel">
            {dashboard.qr_codes.filter((qr) => qr.qr_type === "redeem").map((qr) => (
              <div className="benefit-row" key={qr.id}>
                <div>
                  <strong>Resgate - {qr.points_amount} pontos</strong>
                  <p className="address-line">{qr.nonce}</p>
                </div>
                <span className="badge blue">
                  {qr.used_count}/{qr.max_uses}
                </span>
              </div>
            ))}
          </section>
        </>
      ) : null}

      {dashboard?.customers.length ? (
        <>
          <h2 className="section-title">Clientes do programa</h2>
          <section className="panel">
            {dashboard.customers.map((customer) => (
              <div className="benefit-row" key={customer.id}>
                <div>
                  <strong>{customer.name ?? customer.email ?? customer.phone ?? "Cliente"}</strong>
                  <p className="muted">{customer.email ?? customer.phone ?? "Contato nao informado"}</p>
                </div>
                <span className="badge green">{customer.balance} pontos</span>
              </div>
            ))}
          </section>
        </>
      ) : null}

      {dashboard?.redemptions.length ? (
        <>
          <h2 className="section-title">Resgates</h2>
          <section className="panel">
            {dashboard.redemptions.map((redemption) => (
              <div className="benefit-row" key={redemption.id}>
                <div>
                  <strong>{redemption.points_cost} pontos</strong>
                  <p className="address-line">{redemption.id}</p>
                </div>
                {redemption.status === "fulfilled" ? (
                  <span className="badge green">entregue</span>
                ) : (
                  <button className="button" onClick={() => fulfillMutation.mutate(redemption.id)} disabled={fulfillMutation.isPending}>
                    Confirmar entrega
                  </button>
                )}
              </div>
            ))}
          </section>
        </>
      ) : null}

      {dashboard?.recent_transactions.length ? (
        <>
          <h2 className="section-title">Eventos do programa</h2>
          <section className="panel">
            {dashboard.recent_transactions.map((tx) => (
              <div className="benefit-row" key={tx.id}>
                <div>
                  <strong>{eventLabel(tx.transaction_type)}</strong>
                  <p className="address-line">Referencia {tx.signature}</p>
                </div>
                <span className="badge blue">{tx.status}</span>
              </div>
            ))}
          </section>
        </>
      ) : null}
    </>
  );
}
