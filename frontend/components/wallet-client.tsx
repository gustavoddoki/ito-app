"use client";

import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import {
  ArrowDownLeft,
  ArrowUpRight,
  ArrowRight,
  Bell,
  Check,
  ChevronRight,
  Eye,
  EyeOff,
  Heart,
  History,
  LogOut,
  MapPin,
  QrCode,
  ScanLine,
  Search,
  Store,
  Wallet,
  X,
} from "lucide-react";

const programs = [
  { name: "O Boticário", code: "BOT", category: "Beleza", rate: 4, distance: "1,2", cents: 3620, mark: "B" },
  { name: "Natura", code: "NAT", category: "Beleza", rate: 5, distance: "0,8", cents: 2850, mark: "natura" },
  {
    name: "Americanas",
    code: "AME",
    category: "Departamento",
    rate: 3,
    distance: "2,4",
    cents: 1210,
    mark: "a",
  },
];
type Entry = { id: number; delta: number; date: string; purchase?: number; balanceAfter?: number };
const historySeed: Entry[] = [
  { id: 1, delta: 1240, date: "15 de maio · 10:32" },
  { id: 0, delta: -3000, date: "15 de maio · 09:18" },
  { id: 2, delta: 610, date: "14 de maio · 16:45" },
  { id: 1, delta: 850, date: "12 de maio · 14:06" },
  { id: 0, delta: 1420, date: "10 de maio · 11:20" },
];
const tabs = [
  { key: "home", label: "Carteira", icon: Wallet },
  { key: "stores", label: "Explorar", icon: Store },
  { key: "activity", label: "Extrato", icon: History },
] as const;
type Tab = (typeof tabs)[number]["key"];
const panels = [
  "profile",
  "notifications",
  "scan",
  "checkout",
  "use",
  "choose",
  "success",
  "detail",
  "entry",
  "welcome",
  "signin",
] as const;
type Panel = (typeof panels)[number];
const number = (cents: number) =>
  (cents / 100).toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const money = (cents: number) => "R$ " + number(cents);
// In the demo ledger, one whole benefit unit represents one cent of discount.
function parseCents(value: string) {
  if (!/^\d{1,7}([.,]\d{1,2})?$/.test(value)) return 0;
  const [whole, fraction = ""] = value.split(/[.,]/);
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
}

function decimalInput(cents: number) {
  return (cents / 100).toFixed(2).replace(".", ",");
}
const normalize = (s: string) =>
  s
    .trim()
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");

function Mark({ id }: { id: number }) {
  return (
    <span aria-hidden className={"iw-mark iw-" + programs[id].code}>
      {programs[id].mark}
    </span>
  );
}

export function WalletClient() {
  const [tab, setTab] = useState<Tab>("home");
  const [panel, show] = useState<Panel | null>(null);
  const [balances, setBalances] = useState(programs.map((p) => p.cents));
  const [entries, setEntries] = useState(historySeed);
  const [selected, select] = useState(1);
  const [entry, setEntry] = useState(historySeed[0]);
  const [favorites, setFavorites] = useState([1]);
  const [hidden, hide] = useState(false);
  const [query, search] = useState("");
  const [filter, filterBy] = useState("Todos");
  const [purchaseText, setPurchaseText] = useState("100,00");
  const [discountText, setDiscountText] = useState<string | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const brand = programs[selected];
  const balance = balances[selected];
  const purchase = parseCents(purchaseText);
  const limit = Math.min(purchase, balance);
  const amount = discountText === null ? limit : parseCents(discountText);
  const validDiscount = amount > 0 && amount <= limit;
  const cashback = Math.round((purchase * brand.rate) / 100);
  const total = balances.reduce((sum, n) => sum + n, 0);
  const term = normalize(query);
  const display = (value: number) => (hidden ? "••••" : money(value));
  const home = tab === "home";
  const locked = panel === "welcome" || panel === "signin";

  useEffect(() => {
    const key = new URLSearchParams(location.search).get("screen");
    const page = tabs.find((t) => t.key === key);
    if (page) setTab(page.key);
    const initial = panels.find((p) => p === key);
    if (initial === "success") show("entry");
    else if (initial) show(initial);
  }, []);
  useEffect(() => {
    const el = dialog.current;
    if (!el) return;
    if (panel) {
      if (!el.open) el.showModal();
      el.scrollTop = 0;
      el.querySelector("h2")?.focus();
    } else el.close();
  }, [panel]);

  function clear() {
    search("");
    filterBy("Todos");
  }
  function go(next: Tab) {
    clear();
    setTab(next);
    show(null);
    window.scrollTo(0, 0);
  }
  function openProgram(id: number, next: Panel) {
    select(id);
    setPurchaseText("100,00");
    setDiscountText(null);
    show(next);
  }
  function simulate() {
    if (!purchase || (panel === "use" ? !validDiscount : !cashback)) return;
    const delta = panel === "use" ? -amount : cashback;
    const timestamp = new Date().toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
    const item = {
      id: selected,
      delta,
      purchase,
      balanceAfter: balance + delta,
      date: timestamp + " · Simulação",
    };
    setEntry(item);
    setEntries((prev) => [item, ...prev]);
    setBalances((prev) => prev.map((n, i) => (i === selected ? n + delta : n)));
    show("success");
  }

  const results = programs
    .map((p, id) => ({ ...p, id }))
    .filter(
      (p) =>
        (filter === "Todos" ||
          filter === p.category ||
          (filter === "Favoritos" && favorites.includes(p.id))) &&
        normalize([p.name, p.category, p.code].join(" ")).includes(term),
    );
  const movements = home
    ? entries.slice(0, 3)
    : entries.filter((e) => {
        const p = programs[e.id];
        const label = e.delta > 0 ? "Recebidos Cashback Compra" : "Usados Resgate Tokens utilizados";
        return (
          (filter === "Todos" || (filter === "Recebidos") === e.delta > 0) &&
          normalize([p.name, p.code, label, money(Math.abs(e.delta)), e.date].join(" ")).includes(term)
        );
      });
  const empty = (
    <div className="iw-empty" role="status">
      Nenhum resultado encontrado.<button onClick={clear}>Limpar filtros</button>
    </div>
  );
  const titles = {
    profile: "Minha conta",
    notifications: "Notificações",
    scan: "Registrar nota",
    use: "Usar saldo",
    checkout: "Meu QR no caixa",
    choose: "Selecione a loja da compra",
    detail: brand.name,
    entry: "Detalhes do lançamento",
    success: entry.delta > 0 ? "Cashback adicionado" : "Desconto aplicado",
    welcome: "Boas-vindas à ITO",
    signin: "Acesso de demonstração",
  };

  return (
    <div className="iw">
      <header className="iw-top">
        <div className="iw-wrap">
          <button className="iw-logo" aria-label="ITO, início" onClick={() => go("home")}>
            <Image src="/ito-assets/brand/ito-logo-coral.svg" width={84} height={44} alt="" priority />
          </button>
          <nav aria-label="Navegação principal">
            {tabs.map(({ key, label, icon: Icon }) => (
              <button key={key} aria-current={tab === key ? "page" : undefined} onClick={() => go(key)}>
                <Icon />
                {label}
              </button>
            ))}
          </nav>
          <button className="iw-circle" aria-label="Notificações" onClick={() => show("notifications")}>
            <Bell />
          </button>
          <button className="iw-avatar" aria-label="Minha conta" onClick={() => show("profile")}>
            GD
          </button>
        </div>
      </header>
      <div className="iw-wrap iw-content">
        <div className="iw-heading">
          <h1>{home ? "Olá, Gustavo" : tab === "stores" ? "Explorar lojas" : "Extrato"}</h1>
          {home && <span>Conta demo</span>}
        </div>
        {home ? (
          <section className="iw-hero">
            <div>
              Total em benefícios{" "}
              <button aria-label={hidden ? "Mostrar saldo" : "Ocultar saldo"} onClick={() => hide(!hidden)}>
                {hidden ? <EyeOff /> : <Eye />}
              </button>
            </div>
            <strong>{display(total)}</strong>
            <p>Use o saldo de cada marca nas compras daquela loja.</p>
            <footer>
              <button className="iw-primary" onClick={() => show("checkout")}>
                <QrCode />
                Meu QR no caixa
              </button>
              <button className="iw-secondary" onClick={() => openProgram(selected, "scan")}>
                <ScanLine />
                Registrar nota
              </button>
            </footer>
          </section>
        ) : (
          <section className="iw-tools">
            <label>
              <Search />
              <input
                type="search"
                aria-label="Busca"
                placeholder={tab === "stores" ? "Loja ou categoria" : "Loja, descrição ou valor"}
                value={query}
                onChange={(e) => search(e.target.value)}
              />
            </label>
            <div>
              {(tab === "stores"
                ? ["Todos", "Favoritos", "Beleza", "Departamento"]
                : ["Todos", "Recebidos", "Usados"]
              ).map((f) => (
                <button key={f} aria-pressed={filter === f} onClick={() => filterBy(f)}>
                  {f}
                </button>
              ))}
            </div>
          </section>
        )}
        <div className={home ? "iw-columns" : "iw-single"}>
          {home && (
            <section>
              <div className="iw-title">
                <h2>Meus programas</h2>
                <button onClick={() => go("stores")}>
                  Explorar <ArrowRight />
                </button>
              </div>
              <div className="iw-list">
                {programs.map((p, id) => (
                  <button key={p.code} className="iw-row" onClick={() => openProgram(id, "detail")}>
                    <Mark id={id} />
                    <span>
                      {p.name}
                      <small>{p.rate}% de cashback</small>
                    </span>
                    <b>
                      {display(balances[id])}
                      <small>Disponível na loja</small>
                    </b>
                    <ChevronRight />
                  </button>
                ))}
              </div>
            </section>
          )}
          {tab === "stores" ? (
            <section>
              <p className="iw-location">
                <MapPin />
                Curitiba, PR
              </p>
              <div className="iw-shops">
                {results.map((p) => (
                  <article key={p.code}>
                    <button
                      aria-label={"Favoritar " + p.name}
                      aria-pressed={favorites.includes(p.id)}
                      className="iw-heart"
                      onClick={() =>
                        setFavorites((ids) =>
                          ids.includes(p.id) ? ids.filter((i) => i !== p.id) : [...ids, p.id],
                        )
                      }
                    >
                      <Heart />
                    </button>
                    <button onClick={() => openProgram(p.id, "detail")}>
                      <Mark id={p.id} />
                      <h2>{p.name}</h2>
                      <p>
                        {p.category} · {p.distance} km
                      </p>
                      <b>
                        {p.rate}% de cashback <ArrowRight />
                      </b>
                    </button>
                  </article>
                ))}
              </div>
              {!results.length && empty}
            </section>
          ) : (
            <section>
              {home && (
                <div className="iw-title">
                  <h2>Últimas movimentações</h2>
                  <button onClick={() => go("activity")}>
                    Ver tudo <ArrowRight />
                  </button>
                </div>
              )}
              <div className="iw-list">
                {movements.map((e, i) => (
                  <button
                    key={i}
                    className="iw-row"
                    onClick={() => {
                      setEntry(e);
                      show("entry");
                    }}
                  >
                    {e.delta > 0 ? (
                      <i className="iw-in">
                        <ArrowDownLeft />
                      </i>
                    ) : (
                      <i>
                        <ArrowUpRight />
                      </i>
                    )}
                    <span>
                      {programs[e.id].name}
                      <small>{e.date}</small>
                    </span>
                    <b className={e.delta > 0 ? "iw-gain" : ""}>
                      {hidden ? "••••" : (e.delta > 0 ? "+ " : "− ") + money(Math.abs(e.delta))}
                      <small>{e.delta > 0 ? "Cashback" : "Resgate"}</small>
                    </b>
                  </button>
                ))}
              </div>
              {!movements.length && empty}
            </section>
          )}
        </div>
      </div>
      <dialog
        ref={dialog}
        aria-labelledby="iw-dialog-title"
        onCancel={(e) => {
          e.preventDefault();
          if (!locked) show(null);
        }}
        onClick={(e) => {
          if (!locked && e.target === dialog.current) show(null);
        }}
      >
        {panel && (
          <div className="iw-sheet">
            {!locked && (
              <button className="iw-close" aria-label="Fechar" onClick={() => show(null)}>
                <X />
              </button>
            )}
            <h2 id="iw-dialog-title" tabIndex={-1}>
              {titles[panel]}
            </h2>
            {panel === "checkout" && (
              <>
                <p>Apresente seu QR antes de pagar para consultar os benefícios da loja.</p>
                <div className="iw-checkout-code">
                  <img
                    src="/ito-assets/checkout-demo.svg"
                    width={192}
                    height={192}
                    alt="QR de identificação da conta demo"
                  />
                  <b>DEMO-0001</b>
                </div>
                <p>Este código identifica uma conta de demonstração no simulador.</p>
                <button className="iw-primary" onClick={() => show("choose")}>
                  Simular atendimento no caixa
                </button>
              </>
            )}
            {panel === "choose" && (
              <p>Confira quanto pode usar em cada loja. Selecione a loja para simular o desconto.</p>
            )}
            {panel === "choose" &&
              programs.map((p, id) => (
                <button
                  key={id}
                  className="iw-row"
                  disabled={!balances[id]}
                  onClick={() => openProgram(id, "use")}
                >
                  <Mark id={id} />
                  <span>{p.name}</span>
                  <b>{money(balances[id])}</b>
                  <ChevronRight />
                </button>
              ))}
            {panel === "detail" && (
              <>
                <Mark id={selected} />
                <strong>{money(balance)}</strong>
                <p>Disponíveis para usar como desconto em {brand.name}.</p>
                <p>
                  {brand.rate}% de cashback · {brand.distance} km
                </p>
                <button
                  className="iw-primary"
                  disabled={!balance}
                  onClick={() => openProgram(selected, "use")}
                >
                  Usar saldo
                </button>
                <button className="iw-secondary" onClick={() => openProgram(selected, "scan")}>
                  Registrar nota
                </button>
                <button
                  onClick={() => {
                    go("activity");
                    search(brand.name);
                  }}
                >
                  Ver extrato desta loja
                </button>
              </>
            )}
            {(panel === "scan" || panel === "use") && (
              <>
                <p>Simulação válida até recarregar a página.</p>
                <label>
                  Valor da compra (R$)
                  <input
                    className="iw-money"
                    inputMode="decimal"
                    value={purchaseText}
                    onFocus={(e) => e.target.select()}
                    onChange={(e) => setPurchaseText(e.target.value)}
                    aria-invalid={!purchase}
                  />
                </label>
                {!purchase && (
                  <p role="alert">Digite um valor positivo, como 45,90, sem separador de milhar.</p>
                )}
                {panel === "scan" ? (
                  <>
                    <label>
                      Loja da nota
                      <select value={selected} onChange={(e) => select(Number(e.target.value))}>
                        {programs.map((p, id) => (
                          <option key={id} value={id}>
                            {p.name} · {p.rate}% de cashback
                          </option>
                        ))}
                      </select>
                    </label>
                    <div className="iw-summary">
                      <span>Você recebe</span>
                      <b>{money(cashback)}</b>
                    </div>
                    {!!purchase && !cashback && (
                      <p role="status">O cashback desta compra é inferior a um centavo.</p>
                    )}
                    <button className="iw-primary" disabled={!cashback} onClick={simulate}>
                      Simular leitura da nota
                    </button>
                  </>
                ) : (
                  <>
                    <div className="iw-store-balance">
                      <Mark id={selected} />
                      <div>
                        {brand.name}
                        <b>{money(balance)} disponíveis</b>
                      </div>
                    </div>
                    <label>
                      Desconto (R$)
                      <input
                        className="iw-money"
                        inputMode="decimal"
                        value={discountText ?? decimalInput(limit)}
                        onFocus={(e) => e.target.select()}
                        onChange={(e) => setDiscountText(e.target.value)}
                        aria-invalid={!validDiscount}
                      />
                    </label>
                    <div className="iw-presets">
                      <button
                        disabled={limit < 2}
                        onClick={() => setDiscountText(decimalInput(Math.floor(limit / 2)))}
                      >
                        Usar metade
                      </button>
                      <button onClick={() => setDiscountText(null)}>Usar máximo</button>
                    </div>
                    {validDiscount ? (
                      <div className="iw-receipt" aria-live="polite">
                        <p>
                          Saldo após o uso <b>{money(balance - amount)}</b>
                        </p>
                        <p>
                          Restante a pagar <b>{money(purchase - amount)}</b>
                        </p>
                      </div>
                    ) : (
                      !!purchase && <p role="alert">Informe um desconto de R$ 0,01 até {money(limit)}.</p>
                    )}
                    <button className="iw-primary" disabled={!validDiscount} onClick={simulate}>
                      Confirmar simulação
                    </button>
                  </>
                )}
              </>
            )}
            {(panel === "success" || panel === "entry") && (
              <>
                {panel === "success" && <Check />}
                <strong>
                  {entry.delta > 0 ? "+" : "−"} {money(Math.abs(entry.delta))}
                </strong>
                <p>
                  {programs[entry.id].name}
                  <br />
                  {entry.date}
                </p>
                {entry.purchase !== undefined && entry.balanceAfter !== undefined && (
                  <div className="iw-receipt">
                    <p>
                      Compra <b>{money(entry.purchase)}</b>
                    </p>
                    {entry.delta < 0 && (
                      <p>
                        Restante a pagar <b>{money(entry.purchase + entry.delta)}</b>
                      </p>
                    )}
                    <p>
                      Saldo após a operação <b>{money(entry.balanceAfter)}</b>
                    </p>
                  </div>
                )}
                {panel === "success" && (
                  <button className="iw-secondary" onClick={() => go("activity")}>
                    Ver extrato
                  </button>
                )}
                <button className="iw-primary" onClick={() => show(null)}>
                  Concluir
                </button>
              </>
            )}
            {panel === "notifications" && <p>Você não tem novas notificações.</p>}
            {panel === "profile" && (
              <>
                <p>
                  Gustavo Doki
                  <br />
                  gustavo@ito.app
                </p>
                <button
                  className="iw-secondary"
                  onClick={() => {
                    go("stores");
                    filterBy("Favoritos");
                  }}
                >
                  <Heart />
                  Lojas favoritas
                </button>
                <details>
                  <summary>Como funciona o cashback?</summary>
                  <p>
                    Registre uma nota da loja para ganhar cashback. Use o saldo na mesma marca para reduzir o
                    valor da próxima compra.
                  </p>
                </details>
                <p>Conta de demonstração. Nenhum pagamento é realizado.</p>
                <button
                  className="iw-secondary"
                  onClick={() => {
                    setBalances(programs.map((p) => p.cents));
                    setEntries(historySeed);
                    setFavorites([1]);
                    hide(false);
                    go("home");
                    show("welcome");
                  }}
                >
                  <LogOut />
                  Sair da demonstração
                </button>
              </>
            )}
            {locked && (
              <>
                <p>
                  {panel === "welcome"
                    ? "Explore programas de fidelidade e experimente usar cashback nas suas compras."
                    : "Acesse a carteira de exemplo de Gustavo, sem informar dados pessoais."}
                </p>
                <button className="iw-primary" onClick={() => go("home")}>
                  Abrir demonstração
                </button>
                {panel === "welcome" && <button onClick={() => show("signin")}>Sobre o acesso</button>}
              </>
            )}
          </div>
        )}
      </dialog>
    </div>
  );
}
