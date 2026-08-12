"use client";

import {
  Activity as ActivityIcon,
  Bell,
  BellRing,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleHelp,
  Copy,
  Eye,
  EyeOff,
  Flashlight,
  Heart,
  Home,
  LockKeyhole,
  LogOut,
  MapPin,
  Minus,
  Plus,
  Search,
  ShieldCheck,
  Store,
  UserRound
} from "lucide-react";
import { useEffect, useState } from "react";
import { ItoLogo } from "@/components/ito-logo";

type Screen = "welcome" | "signin" | "home" | "activity" | "scan" | "use" | "success" | "stores" | "profile";
type NavScreen = "home" | "activity" | "scan" | "stores" | "profile";
type ActivityFilter = "Todos" | "Recebidos" | "Usados";
type ScanMode = "receipt" | "tokens";

const tokenRows = [
  { brand: "O Boticário", mark: "O", ticker: "BOT", amount: "36,20", value: "R$ 36,20", tone: "boticario" },
  { brand: "Natura", mark: "natura", ticker: "NAT", amount: "28,50", value: "R$ 28,50", tone: "natura" },
  { brand: "Americanas", mark: "a", ticker: "AME", amount: "12,10", value: "R$ 12,10", tone: "americanas" }
];

const activities = [
  { date: "15 de maio", brand: "Natura", mark: "natura", description: "Compra na Natura", time: "10:32", amount: "+12,40 NAT", value: "≈ R$ 12,40", kind: "earned", tone: "natura" },
  { date: "15 de maio", brand: "O Boticário", mark: "O", description: "Tokens utilizados", time: "09:18", amount: "−30 BOT", value: "≈ R$ 30,00", kind: "used", tone: "boticario" },
  { date: "14 de maio", brand: "Americanas", mark: "a", description: "Compra na Americanas", time: "16:45", amount: "+6,10 AME", value: "≈ R$ 6,10", kind: "earned", tone: "americanas" },
  { date: "12 de maio", brand: "Natura", mark: "natura", description: "Compra na Natura", time: "14:06", amount: "+8,50 NAT", value: "≈ R$ 8,50", kind: "earned", tone: "natura" },
  { date: "10 de maio", brand: "O Boticário", mark: "O", description: "Compra no O Boticário", time: "11:20", amount: "+14,20 BOT", value: "≈ R$ 14,20", kind: "earned", tone: "boticario" }
] as const;

const formatAmount = (value: number) => value.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const formatCurrency = (value: number) => value.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

function navigateTo(screen: Screen, setScreen: (screen: Screen) => void) {
  setScreen(screen);
  window.scrollTo({ top: 0, behavior: "auto" });
}

export function WalletClient() {
  const [screen, setScreen] = useState<Screen>("welcome");
  const [notice, setNotice] = useState(0);
  const [toast, setToast] = useState<string | null>(null);
  const [redeemedAmount, setRedeemedAmount] = useState(25);

  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("screen") as Screen | null;
    const valid: Screen[] = ["welcome", "signin", "home", "activity", "scan", "use", "success", "stores", "profile"];
    if (requested && valid.includes(requested)) setScreen(requested);
  }, []);

  useEffect(() => {
    if (!toast) return;
    const timeout = window.setTimeout(() => setToast(null), 3200);
    return () => window.clearTimeout(timeout);
  }, [toast]);

  const go = (next: Screen) => navigateTo(next, setScreen);
  const hasHeader = ["home", "activity", "profile", "stores"].includes(screen);
  const hasNav = ["home", "activity", "scan", "stores", "profile"].includes(screen);

  return (
    <div className="ito-reference-stage">
      <div className={`ito-reference-app screen-${screen}`}>
        {hasHeader && <AppHeader notifications={notice} onBell={() => { setNotice((value) => value + 1); setToast("Tudo certo por aqui. Nenhuma nova notificação."); }} />}

        <main className="reference-content">
          {screen === "welcome" && <WelcomeScreen onStart={() => go("home")} onSignIn={() => go("signin")} />}
          {screen === "signin" && <SignInScreen onBack={() => go("welcome")} onSignIn={() => go("home")} onFeedback={setToast} />}
          {screen === "home" && <HomeScreen onActivity={() => go("activity")} onStores={() => go("stores")} />}
          {screen === "activity" && <ActivityScreen />}
          {screen === "scan" && <ScanScreen onUse={() => go("use")} onFeedback={setToast} />}
          {screen === "use" && <UseTokensScreen onBack={() => go("home")} onConfirm={(amount) => { setRedeemedAmount(amount); go("success"); }} />}
          {screen === "success" && <SuccessScreen amount={redeemedAmount} onDone={() => go("home")} onActivity={() => go("activity")} />}
          {screen === "stores" && <StoresScreen onFeedback={setToast} />}
          {screen === "profile" && <ProfileScreen onSignOut={() => go("welcome")} onFeedback={setToast} />}
        </main>

        {hasNav && <BottomNav active={screen as NavScreen} onNavigate={go} />}
        {toast && <div className="ref-toast" role="status" aria-live="polite">{toast}</div>}
      </div>
    </div>
  );
}

function AppHeader({ notifications, onBell, inverse = false }: { notifications?: number; onBell?: () => void; inverse?: boolean }) {
  return (
    <header className={`ref-header${inverse ? " ref-header--inverse" : ""}`}>
      <button className="ref-bell" aria-label="Notificações" onClick={onBell}>
        <Bell />
        <span className="ref-bell-dot" />
        {!!notifications && <span className="sr-only">{notifications} notificações</span>}
      </button>
    </header>
  );
}

function WelcomeScreen({ onStart, onSignIn }: { onStart: () => void; onSignIn: () => void }) {
  return (
    <section className="welcome-screen">
      <div className="welcome-logo"><ItoLogo /></div>
      <div className="welcome-copy">
        <h1>Junte tokens das suas marcas.<br />Use como cashback.</h1>
        <p>Acumule tokens nas suas lojas favoritas e use para pagar menos nas próximas compras.</p>
      </div>
      <ConnectionArtwork />
      <div className="welcome-actions">
        <button className="ref-primary" onClick={onStart}>Começar</button>
        <button className="ref-secondary" onClick={onSignIn}>Entrar</button>
      </div>
      <p className="welcome-tagline">Seus tokens. Mais benefícios. Conexões de verdade.</p>
    </section>
  );
}

function ConnectionArtwork() {
  return (
    <div className="connection-art" aria-hidden="true">
      <span className="orbit orbit-one" />
      <span className="orbit orbit-two" />
      <span className="orbit orbit-three" />
      <span className="connection-line connection-line-one" />
      <span className="connection-line connection-line-two" />
      <span className="connection-node node-solid node-a" />
      <span className="connection-node node-ring node-b" />
      <span className="connection-node node-solid node-c" />
      <span className="connection-node node-ring node-d" />
      <span className="connection-core"><span /></span>
    </div>
  );
}

function SignInScreen({ onBack, onSignIn, onFeedback }: { onBack: () => void; onSignIn: () => void; onFeedback: (message: string) => void }) {
  const [passwordVisible, setPasswordVisible] = useState(false);
  return (
    <section className="signin-screen">
      <button className="back-link" onClick={onBack} aria-label="Voltar"><ChevronLeft /></button>
      <div className="signin-logo"><ItoLogo /></div>
      <div className="signin-heading"><h1>Que bom ter você de volta</h1><p>Entre para continuar usando seus tokens.</p></div>
      <form className="signin-form" onSubmit={(event) => { event.preventDefault(); onSignIn(); }}>
        <label className="ref-field"><UserRound /><input aria-label="E-mail, CPF ou telefone" placeholder="E-mail, CPF ou telefone" autoComplete="username" /></label>
        <label className="ref-field"><LockKeyhole /><input aria-label="Senha" placeholder="Senha" type={passwordVisible ? "text" : "password"} autoComplete="current-password" /><button type="button" onClick={() => setPasswordVisible((value) => !value)} aria-label={passwordVisible ? "Ocultar senha" : "Mostrar senha"}>{passwordVisible ? <EyeOff /> : <Eye />}</button></label>
        <button className="forgot-password" type="button" onClick={() => onFeedback("A recuperação de senha será habilitada no piloto.")}>Esqueci minha senha</button>
        <button className="ref-primary" type="submit">Entrar</button>
      </form>
      <div className="signin-divider"><span />ou continue com<span /></div>
      <div className="social-actions">
        <button onClick={() => onFeedback("O acesso com Google será habilitado no piloto.")}><b className="google-mark">G</b>Continuar com Google</button>
        <button onClick={() => onFeedback("O acesso com Apple será habilitado no piloto.")}><b className="apple-mark">●</b>Continuar com Apple</button>
      </div>
      <p className="create-account">Ainda não tem uma conta? <button onClick={() => onFeedback("A criação de conta será habilitada no piloto.")}>Criar conta</button></p>
    </section>
  );
}

function HomeScreen({ onActivity, onStores }: { onActivity: () => void; onStores: () => void }) {
  return (
    <section className="home-reference-screen">
      <div className="home-greeting"><span>Bom dia,</span><h1>Gustavo</h1></div>
      <p className="home-status"><b>3 programas ativos</b><span aria-hidden="true" />2 benefícios disponíveis</p>
      <SectionTitle title="Tokens" action="Ver todos" onAction={onActivity} />
      <div className="token-list-card">
        {tokenRows.map((token) => <TokenListRow key={token.ticker} token={token} onClick={onStores} />)}
      </div>
      <SectionTitle title="Atividade recente" action="Ver todas" onAction={onActivity} />
      <div className="recent-card">
        {activities.slice(0, 3).map((item) => <ActivityRow item={item} key={`${item.brand}-${item.time}`} compact />)}
      </div>
    </section>
  );
}

function SectionTitle({ title, action, onAction }: { title: string; action: string; onAction: () => void }) {
  return <div className="ref-section-title"><h2>{title}</h2><button onClick={onAction}>{action}</button></div>;
}

function BrandMark({ tone, mark }: { tone: string; mark: string }) {
  return <span className={`brand-mark brand-mark--${tone}`} aria-hidden="true">{mark}</span>;
}

function TokenListRow({ token, onClick }: { token: (typeof tokenRows)[number]; onClick: () => void }) {
  return (
    <button className="token-list-row" onClick={onClick}>
      <BrandMark tone={token.tone} mark={token.mark} />
      <span className="token-brand"><b>{token.brand}</b></span>
      <span className="token-value"><b>{token.amount} <small>{token.ticker}</small></b><small>{token.value}</small></span>
      <ChevronRight />
    </button>
  );
}

function ActivityRow({ item, compact = false }: { item: (typeof activities)[number]; compact?: boolean }) {
  return (
    <article className={`ref-activity-row${compact ? " ref-activity-row--compact" : ""}`}>
      <BrandMark tone={item.tone} mark={item.mark} />
      <span className="activity-copy"><b>{item.description}</b><small>{item.time}</small></span>
      <span className={`activity-amount activity-amount--${item.kind}`}><b>{item.amount}</b><small>{item.value}</small></span>
      {!compact && <ChevronRight />}
    </article>
  );
}

function ActivityScreen() {
  const [filter, setFilter] = useState<ActivityFilter>("Todos");
  const filtered = activities.filter((item) => filter === "Todos" || (filter === "Recebidos" ? item.kind === "earned" : item.kind === "used"));
  const grouped = filtered.reduce<Record<string, (typeof activities)[number][]>>((acc, item) => {
    (acc[item.date] ??= []).push(item);
    return acc;
  }, {});
  return (
    <section className="activity-reference-screen">
      <h1>Atividade</h1>
      <div className="activity-tabs">
        {(["Todos", "Recebidos", "Usados"] as ActivityFilter[]).map((item) => <button key={item} className={filter === item ? "active" : ""} aria-pressed={filter === item} onClick={() => setFilter(item)}>{item}</button>)}
      </div>
      <div className="activity-groups">
        {Object.entries(grouped).map(([date, items]) => (
          <section className="activity-group" key={date}>
            <h2>{date}</h2>
            <div>{items.map((item) => <ActivityRow item={item} key={`${item.brand}-${item.time}`} />)}</div>
          </section>
        ))}
      </div>
      <div className="end-list"><span />Fim da lista<span /></div>
    </section>
  );
}

function ScanScreen({ onUse, onFeedback }: { onUse: () => void; onFeedback: (message: string) => void }) {
  const [flash, setFlash] = useState(false);
  const [mode, setMode] = useState<ScanMode>("receipt");
  function toggleFlash() {
    const nextFlash = !flash;
    setFlash(nextFlash);
    onFeedback(nextFlash ? "Flash ativado." : "Flash desativado.");
  }
  return (
    <section className={`scan-reference-screen${flash ? " flash-on" : ""}`}>
      <AppHeader inverse />
      <div className="scan-mode-switch" role="group" aria-label="Modo de leitura">
        <button className={mode === "receipt" ? "active" : ""} aria-pressed={mode === "receipt"} onClick={() => setMode("receipt")}>Nota fiscal</button>
        <button className={mode === "tokens" ? "active" : ""} aria-pressed={mode === "tokens"} onClick={() => setMode("tokens")}>Usar tokens</button>
      </div>
      <div className="scan-copy">
        <h1>{mode === "receipt" ? "Escaneie o QR Code da nota fiscal" : "Escaneie o QR Code da loja"}</h1>
        <p>{mode === "receipt" ? "Receba tokens da marca pela sua compra." : "Use os tokens dessa marca como cashback."}</p>
      </div>
      <button className="scan-window" aria-label={mode === "receipt" ? "Escanear QR Code da nota fiscal" : "Escanear QR Code para usar tokens"} onClick={() => mode === "receipt" ? onFeedback("Nota fiscal verificada. Os tokens serão creditados após a confirmação.") : onUse()}>
        <span className="scan-corner corner-a" /><span className="scan-corner corner-b" /><span className="scan-corner corner-c" /><span className="scan-corner corner-d" />
        <ReceiptMock mode={mode} />
        <i className="scan-beam" />
      </button>
      <div className="scan-tools">
        <button className={flash ? "active" : ""} aria-pressed={flash} onClick={toggleFlash}><span><Flashlight /></span><b>Flash</b></button>
      </div>
    </section>
  );
}

function ReceiptMock({ mode }: { mode: ScanMode }) {
  return (
    <div className="receipt-mock" aria-hidden="true">
      <span className="receipt-brand">{mode === "receipt" ? "NFC-e" : "natura"}</span>
      <i /><i /><i /><i />
      <div className="receipt-qr"><b /><b /><b /><b /><b /><b /><b /><b /><b /><b /><b /><b /></div>
      <small>{mode === "receipt" ? "RECEBA TOKENS DA LOJA" : "USE TOKENS NAT"}</small>
    </div>
  );
}

function UseTokensScreen({ onBack, onConfirm }: { onBack: () => void; onConfirm: (amount: number) => void }) {
  const [amount, setAmount] = useState(25);
  return (
    <section className="use-reference-screen">
      <header className="simple-header"><button onClick={onBack} aria-label="Voltar"><ChevronLeft /></button><h1>Usar tokens</h1><span /></header>
      <h2>Compra verificada</h2>
      <article className="purchase-card"><BrandMark tone="natura" mark="natura" /><div><span>Valor da compra<strong>R$ 100,00</strong></span><span>Data da compra<strong>16 de maio de 2025 · 10:32</strong></span></div></article>
      <article className="rules-card"><div><span>Saldo disponível</span><strong>28,50 NAT</strong></div><i /><div><span>Regra de uso</span><strong>1 NAT = R$ 1,00</strong></div></article>
      <h2>Escolha quantos tokens NAT usar</h2>
      <article className="amount-card">
        <div className="amount-controls"><button onClick={() => setAmount((value) => Math.max(0, value - 1))} aria-label="Diminuir"><Minus /></button><strong>{formatAmount(amount)} <small>NAT</small></strong><button onClick={() => setAmount((value) => Math.min(28.5, value + 1))} aria-label="Aumentar"><Plus /></button></div>
        <p>Disponível: 28,50 NAT</p>
        <input aria-label="Quantidade de tokens a usar" type="range" min="0" max="28.5" step="0.5" value={amount} onChange={(event) => setAmount(Number(event.target.value))} />
        <div className="range-labels"><span>0</span><span>14,25</span><span>28,50</span></div>
      </article>
      <article className="redemption-summary"><div><span>Você usará</span><strong>{formatAmount(amount)} NAT</strong></div><div><span>Valor do desconto</span><strong className="red">{formatCurrency(amount)}</strong></div><i /><div><span>Restante a pagar</span><strong>{formatCurrency(100 - amount)}</strong></div></article>
      <button className="ref-primary confirm-use" onClick={() => onConfirm(amount)}>Confirmar uso</button>
    </section>
  );
}

function SuccessScreen({ amount, onDone, onActivity }: { amount: number; onDone: () => void; onActivity: () => void }) {
  return (
    <section className="success-reference-screen">
      <AppHeader />
      <div className="success-mark"><span><Check /></span><i /><i /></div>
      <div className="success-heading"><h1>Tokens utilizados com sucesso</h1><p>Sua compra na Natura foi verificada.</p></div>
      <article className="success-card">
        <span>Tokens utilizados</span><strong>{formatAmount(amount)} <small>NAT</small></strong><i />
        <div><span>Desconto aplicado</span><b className="green">{formatCurrency(amount)}</b></div>
        <div><span>Você pagou</span><b>{formatCurrency(100 - amount)}</b></div>
      </article>
      <button className="ref-primary" onClick={onDone}>Concluir</button>
      <button className="ref-text-button" onClick={onActivity}>Ver atividade</button>
    </section>
  );
}

function ProfileScreen({ onSignOut, onFeedback }: { onSignOut: () => void; onFeedback: (message: string) => void }) {
  return (
    <section className="profile-reference-screen">
      <div className="profile-person"><span className="profile-avatar"><img src="/ito-assets/utility/avatar-placeholder.svg" alt="" /></span><div><h1>Gustavo Doki</h1><p>gustavo@ito.app</p></div><button aria-label="Copy email" onClick={() => { void navigator.clipboard?.writeText("gustavo@ito.app"); onFeedback("Email copied."); }}><Copy /></button></div>
      <div className="profile-summary" aria-label="Resumo da conta"><div><strong>3</strong><span>programas ativos</span></div><i /><div><strong>1</strong><span>uso neste mês</span></div></div>
      <div className="profile-menu">
        <ProfileRow icon={<UserRound />} label="Informações pessoais" onClick={() => onFeedback("As informações pessoais serão conectadas ao backend.")} />
        <ProfileRow icon={<ShieldCheck />} label="Segurança" onClick={() => onFeedback("As configurações de segurança serão habilitadas no piloto.")} />
        <ProfileRow icon={<LockKeyhole />} label="Biometria e dispositivos" onClick={() => onFeedback("A biometria e os dispositivos conectados serão habilitados no piloto.")} />
        <ProfileRow icon={<BellRing />} label="Notificações" onClick={() => onFeedback("As preferências de notificação serão habilitadas no piloto.")} />
        <ProfileRow icon={<ShieldCheck />} label="Privacidade e termos" onClick={() => onFeedback("Os documentos de privacidade e termos serão exibidos aqui.")} />
        <ProfileRow icon={<CircleHelp />} label="Ajuda e suporte" onClick={() => onFeedback("Os canais de suporte serão habilitados no piloto.")} />
        <ProfileRow icon={<CircleHelp />} label="Sobre a ITO" onClick={() => onFeedback("A ITO transforma cada compra em conexão e cada conexão em valor.")} />
      </div>
      <button className="signout-card" onClick={onSignOut}><span><LogOut /></span><b>Sair</b><ChevronRight /></button>
      <p className="app-version">Versão 1.2.0</p>
    </section>
  );
}

function ProfileRow({ icon, label, onClick }: { icon: React.ReactNode; label: string; onClick: () => void }) {
  return <button onClick={onClick}><span>{icon}</span><b>{label}</b><ChevronRight /></button>;
}

function StoresScreen({ onFeedback }: { onFeedback: (message: string) => void }) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("Todos");
  const [favorites, setFavorites] = useState<string[]>(["Natura"]);
  const stores = [
    { name: "Natura", category: "Beleza", detail: "Beleza e bem-estar", distance: "0,8 km", cashback: "5% de cashback", ticker: "NAT", balance: "28,50 NAT", tone: "natura", mark: "natura" },
    { name: "O Boticário", category: "Beleza", detail: "Beleza e cosméticos", distance: "1,2 km", cashback: "4% de cashback", ticker: "BOT", balance: "36,20 BOT", tone: "boticario", mark: "O" },
    { name: "Americanas", category: "Departamento", detail: "Loja de departamentos", distance: "2,4 km", cashback: "3% de cashback", ticker: "AME", balance: "12,10 AME", tone: "americanas", mark: "a" }
  ];
  const filteredStores = stores.filter((store) => {
    const matchesQuery = `${store.name} ${store.detail} ${store.ticker}`.toLowerCase().includes(query.trim().toLowerCase());
    return matchesQuery && (category === "Todos" || store.category === category);
  });
  function toggleFavorite(name: string) {
    setFavorites((current) => current.includes(name) ? current.filter((item) => item !== name) : [...current, name]);
  }
  return (
    <section className="stores-reference-screen">
      <h1>Lojas</h1><p>Onde seus tokens viram benefícios.</p>
      <label className="store-search"><Search /><span className="sr-only">Buscar lojas</span><input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Loja, categoria ou token" /></label>
      <div className="store-categories" aria-label="Categorias de lojas">
        {["Todos", "Beleza", "Departamento"].map((item) => <button key={item} className={category === item ? "active" : ""} aria-pressed={category === item} onClick={() => setCategory(item)}>{item}</button>)}
      </div>
      <div className="store-location"><MapPin /><span><b>Curitiba, PR</b><small>Lojas perto de você</small></span></div>
      {filteredStores.length ? (
        <div className="reference-store-list">{filteredStores.map((item) => (
          <article className="reference-store-card" key={item.name}>
            <button className="store-main-action" onClick={() => onFeedback(`Os detalhes de ${item.name} serão habilitados no piloto.`)} aria-label={`Ver detalhes de ${item.name}`}>
              <BrandMark tone={item.tone} mark={item.mark} />
              <span><b>{item.name}</b><small>{item.detail} · {item.distance}</small><em>{item.cashback} · {item.ticker}</em><small>Seu saldo: {item.balance}</small></span>
              <ChevronRight />
            </button>
            <button className={`store-favorite${favorites.includes(item.name) ? " active" : ""}`} aria-label={favorites.includes(item.name) ? `Remover ${item.name} dos favoritos` : `Adicionar ${item.name} aos favoritos`} aria-pressed={favorites.includes(item.name)} onClick={() => toggleFavorite(item.name)}><Heart /></button>
          </article>
        ))}</div>
      ) : (
        <div className="stores-empty"><img src="/ito-assets/illustrations/no-stores.svg" alt="" /><b>Nenhuma loja encontrada</b><p>Tente outro nome ou categoria.</p><button onClick={() => { setQuery(""); setCategory("Todos"); }}>Limpar filtros</button></div>
      )}
    </section>
  );
}

function BottomNav({ active, onNavigate }: { active: NavScreen; onNavigate: (screen: Screen) => void }) {
  return (
    <nav className="ref-bottom-nav" aria-label="Navegação principal">
      <RefNavItem active={active === "home"} label="Início" icon={<Home />} onClick={() => onNavigate("home")} />
      <RefNavItem active={active === "activity"} label="Atividade" icon={<ActivityIcon />} onClick={() => onNavigate("activity")} />
      <button className={`ref-scan-nav${active === "scan" ? " active" : ""}`} aria-current={active === "scan" ? "page" : undefined} onClick={() => onNavigate("scan")}><span><img src="/ito-assets/icons/scan-button.svg" alt="" aria-hidden="true" /></span><b>Scan</b></button>
      <RefNavItem active={active === "stores"} label="Lojas" icon={<Store />} onClick={() => onNavigate("stores")} />
      <RefNavItem active={active === "profile"} label="Conta" icon={<UserRound />} onClick={() => onNavigate("profile")} />
    </nav>
  );
}

function RefNavItem({ active, label, icon, onClick }: { active: boolean; label: string; icon: React.ReactNode; onClick: () => void }) {
  return <button className={active ? "active" : ""} aria-current={active ? "page" : undefined} onClick={onClick}>{icon}<b>{label}</b></button>;
}
