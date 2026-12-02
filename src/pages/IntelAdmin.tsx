import { Fragment, useCallback, useEffect, useState } from "react";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import PageSkeleton from "../components/data/PageSkeleton";
import {
  LIMIT_LABEL, PROVIDER_LABEL, UNIT_LABEL, getIntelOverview, syncIntelQuotas, updateIntelPlan, updateIntelProvider, updateIntelTenant,
  type IntelCompany, type IntelOverview, type IntelProvider,
} from "../app/intelAdmin";
import "../styles/studio.css";

const int = (n: number | null | undefined) => (n == null ? "—" : n.toLocaleString("pt-BR"));
const day = (v: string | null | undefined) => (v ? new Date(v.length <= 10 ? `${v}T12:00:00` : v).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) : "—");
const when = (v: string | null | undefined) => (v ? new Date(v).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—");
const message = (cause: unknown, fallback: string) => (cause instanceof Error && cause.message ? cause.message : fallback);
const STATUS_LABEL: Record<string, string> = { ok: "ok", no_results: "sem resultado", blocked: "bloqueada (sem crédito)", unavailable: "indisponível", invalid_query: "consulta recusada" };

function ProviderRow({ p, companies, onSave }: { p: IntelProvider; companies: IntelCompany[]; onSave: (patch: Parameters<typeof updateIntelProvider>[1]) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [limit, setLimit] = useState(p.limit_source === "configurada" && p.limit != null ? String(p.limit) : "");
  const [reserve, setReserve] = useState(String(p.safety_reserve_pct));
  const [anchor, setAnchor] = useState(String(p.cycle_anchor_day));
  const [interval, setInterval] = useState(String(p.min_interval_ms));
  const [allowed, setAllowed] = useState<string[]>(p.allowed_client_ids || []);
  const pct = p.usable ? Math.min(100, Math.round((p.used / p.usable) * 100)) : 0;
  const unit = UNIT_LABEL[p.unit || ""] || p.unit || "";
  return <Fragment>
    <tr>
      <th scope="row"><button type="button" className="studioLink" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "▾" : "▸"} {PROVIDER_LABEL[p.provider] || p.provider}</button></th>
      <td>{p.key_configured ? <span title={`Variável: ${p.key_env}`}>Configurada</span> : <span className="clipWarn">Falta {p.expected_env}</span>}</td>
      <td>{p.enabled && !p.blocked_reason ? <span className="studioOk">Ligado</span> : <span className="clipWarn">{p.blocked_reason || "Desligado"}</span>}
        {p.allowed_client_ids?.length ? <small className="libHint"> · só {p.allowed_client_ids.length} empresa(s)</small> : null}</td>
      <td title={p.limit_source}>{int(p.limit)} {unit}<br /><small className="libHint">{p.limit_source}</small></td>
      <td><span className="aiUsageShare"><span style={{ width: `${pct}%` }} /></span>{int(p.used)} de {int(p.usable)}<br />
        <small className="libHint">reserva {p.safety_reserve_pct}% · {p.fair_share_per_company != null ? `${int(p.fair_share_per_company)} por empresa` : "—"}</small></td>
      <td>{int(p.reported_remaining)}<br /><small className="libHint">{when(p.reported_at)}</small></td>
      <td>{day(p.renews_at)}</td>
      <td>{p.last_error_code ? <span className="clipWarn">{p.last_error_code} · {when(p.last_error_at)}</span> : "—"}</td>
      <td><button type="button" className="ds-button" onClick={() => void onSave({ enabled: !p.enabled })}>{p.enabled ? "Desligar" : "Ligar"}</button></td>
    </tr>
    {open ? <tr className="aiUsageSub"><td colSpan={9}>
      <form className="studioForm intelAdminForm" onSubmit={(e) => {
        e.preventDefault();
        void onSave({
          ...(limit.trim() ? { monthly_limit_units: Number(limit) } : { clear_monthly_limit: true }),
          safety_reserve_pct: Math.max(20, Number(reserve) || 20), cycle_anchor_day: Number(anchor) || 1, min_interval_ms: Number(interval) || 0,
          ...(allowed.length ? { allowed_client_ids: allowed } : { clear_allowed_client_ids: true }),
        });
      }}>
        <label>Franquia mensal ({unit})<input type="number" min={0} value={limit} placeholder="vazio = usar a informada pelo fornecedor" onChange={(e) => setLimit(e.target.value)} /></label>
        <label>Reserva de segurança (%)<input type="number" min={20} max={100} value={reserve} onChange={(e) => setReserve(e.target.value)} /></label>
        <label>Dia da renovação<input type="number" min={1} max={28} value={anchor} onChange={(e) => setAnchor(e.target.value)} /></label>
        <label>Intervalo mínimo entre chamadas (ms)<input type="number" min={0} max={600000} value={interval} onChange={(e) => setInterval(e.target.value)} /></label>
        <fieldset><legend>Só estas empresas podem usar (vazio = todas)</legend>
          <div className="intelAdminChecks">{companies.map((c) => <label key={c.client_id}><input type="checkbox" checked={allowed.includes(c.client_id)}
            onChange={(e) => setAllowed(e.target.checked ? [...allowed, c.client_id] : allowed.filter((id) => id !== c.client_id))} /> {c.name}</label>)}</div>
        </fieldset>
        <label><input type="checkbox" checked={p.allow_persist && p.allow_cross_tenant} onChange={(e) => void onSave({ allow_persist: e.target.checked, allow_cross_tenant: e.target.checked })} /> Guardar resultados e reaproveitar entre empresas (só se os termos do fornecedor permitirem)</label>
        <div className="studioActions"><button type="submit" className="ds-button is-primary">Salvar {PROVIDER_LABEL[p.provider] || p.provider}</button></div>
      </form>
    </td></tr> : null}
  </Fragment>;
}

function CompanyRow({ c, plans, providers, limitKeys, onSave }: {
  c: IntelCompany; plans: string[]; providers: IntelProvider[]; limitKeys: string[];
  onSave: (patch: Parameters<typeof updateIntelTenant>[1]) => Promise<void>;
}) {
  const [open, setOpen] = useState(false);
  const [cap, setCap] = useState(c.monthly_unit_cap != null ? String(c.monthly_unit_cap) : "");
  const [limits, setLimits] = useState<Record<string, string>>(Object.fromEntries(limitKeys.map((k) => [k, c.limits[k] != null ? String(c.limits[k]) : ""])));
  return <Fragment>
    <tr>
      <th scope="row"><button type="button" className="studioLink" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "▾" : "▸"} {c.name}</button></th>
      <td><button type="button" className="ds-button" onClick={() => void onSave({ enabled: !c.enabled })}>{c.enabled ? "Ligada · desligar" : "Desligada · ligar"}</button></td>
      <td><select value={c.plan} aria-label={`Plano de ${c.name}`} onChange={(e) => void onSave({ plan: e.target.value })}>{plans.map((p) => <option key={p} value={p}>{p}</option>)}</select></td>
      <td>{int(c.total)}<br /><small className="libHint">{c.calls} chamada(s)</small></td>
      <td>{providers.filter((p) => c.units[p.provider]).map((p) => `${PROVIDER_LABEL[p.provider]} ${int(c.units[p.provider])}`).join(" · ") || "—"}</td>
      <td>{c.monthly_unit_cap != null ? int(c.monthly_unit_cap) : "parte justa"}</td>
    </tr>
    {open ? <tr className="aiUsageSub"><td colSpan={6}>
      <form className="studioForm intelAdminForm" onSubmit={(e) => {
        e.preventDefault();
        void onSave({
          ...(cap.trim() ? { monthly_unit_cap: Number(cap) } : { clear_monthly_unit_cap: true }),
          limits: Object.fromEntries(Object.entries(limits).filter(([, v]) => v.trim()).map(([k, v]) => [k, Number(v)])),
        });
      }}>
        <label>Teto mensal por fornecedor (unidades; vazio = parte justa)<input type="number" min={0} value={cap} onChange={(e) => setCap(e.target.value)} /></label>
        {limitKeys.map((k) => <label key={k}>{LIMIT_LABEL[k] || k} (vazio = do plano)<input type="number" min={0} value={limits[k] || ""} onChange={(e) => setLimits({ ...limits, [k]: e.target.value })} /></label>)}
        <p className="libHint">O teto nunca passa da parte justa do orçamento global: o banco limita mesmo que o número aqui seja maior.</p>
        <div className="studioActions"><button type="submit" className="ds-button is-primary">Salvar {c.name}</button></div>
      </form>
    </td></tr> : null}
  </Fragment>;
}

function PlanCard({ plan, limits, limitKeys, onSave }: { plan: string; limits: Record<string, number>; limitKeys: string[]; onSave: (limits: Record<string, number>) => Promise<void> }) {
  const [draft, setDraft] = useState<Record<string, string>>(Object.fromEntries(limitKeys.map((k) => [k, String(limits[k] ?? 0)])));
  return <form className="aiUsageCard studioForm intelAdminForm" onSubmit={(e) => { e.preventDefault(); void onSave(Object.fromEntries(Object.entries(draft).map(([k, v]) => [k, Number(v) || 0]))); }}>
    <h3>Plano {plan}</h3>
    {limitKeys.map((k) => <label key={k}>{LIMIT_LABEL[k] || k}<input type="number" min={0} value={draft[k]} onChange={(e) => setDraft({ ...draft, [k]: e.target.value })} /></label>)}
    <div className="studioActions"><button type="submit" className="ds-button">Salvar plano</button></div>
  </form>;
}

/** Configurações → Inteligência externa: fornecedores, franquia, consumo, histórico e limites. Só super admin. */
export default function IntelAdmin() {
  const [data, setData] = useState<IntelOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try { setData(await getIntelOverview()); } catch (cause) { setError(message(cause, "Não foi possível carregar a inteligência externa.")); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  async function act(fn: () => Promise<unknown>, ok: string) {
    setError(null); setNotice(null);
    try { await fn(); setNotice(ok); await load(); } catch (cause) { setError(message(cause, "Não foi possível salvar.")); }
  }

  const plans = data?.plans.map((p) => p.plan) || ["gratuito"];
  return <Shell title="Inteligência externa" variant="editorial"><div className="ds-page studioPage aiUsage intelAdmin">
    <PageHeader company="Mugô" title="Inteligência externa" controls={<button type="button" className="ds-button" onClick={() => void act(syncIntelQuotas, "Saldos lidos agora nos fornecedores.")}>Ler saldos agora</button>} />
    <p className="libHint">Pesquisas na web (Brave, Tavily, SerpAPI, Firecrawl e Apify) que alimentam Clipping, Mugô IA e os módulos. Nenhuma chamada sai sem crédito reservado; 20% da franquia ficam guardados e não há excedente pago. Tokens da IA ficam em Consumo de IA.</p>
    {error ? <p role="alert" className="studioError">{error}</p> : notice ? <p role="status" className="studioOk">{notice}</p> : null}
    {loading && !data ? <PageSkeleton label="Carregando a inteligência externa…" /> : null}
    {data && !data.engine_enabled ? <div className="aiUsageAlert" role="alert"><b>Motor desligado</b> (EXTERNAL_INTEL_ENGINE=off no Render). Nenhuma pesquisa nova sai; as telas usam o histórico.</div> : null}
    {data ? <>
      <section className="aiUsageCard" aria-label="Fornecedores">
        <h3>Fornecedores</h3>
        <div className="matrixGridWrap"><table className="aiUsageTable">
          <thead><tr><th scope="col">Fornecedor</th><th scope="col">Chave</th><th scope="col">Status</th><th scope="col">Franquia</th><th scope="col">Uso no ciclo</th><th scope="col">Saldo informado</th><th scope="col">Renova</th><th scope="col">Último erro</th><th scope="col" /></tr></thead>
          <tbody>{data.providers.map((p) => <ProviderRow key={p.provider} p={p} companies={data.companies}
            onSave={(patch) => act(() => updateIntelProvider(p.provider, patch), `${PROVIDER_LABEL[p.provider] || p.provider} atualizado.`)} />)}</tbody>
        </table></div>
      </section>

      <section className="aiUsageCard" aria-label="Consumo por empresa">
        <h3>Empresas <small className="libHint">{data.active_tenants} ativa(s) dividem a franquia{data.shared ? ` · coleta pública compartilhada: ${int(data.shared.total)}` : ""}</small></h3>
        <div className="matrixGridWrap"><table className="aiUsageTable">
          <thead><tr><th scope="col">Empresa</th><th scope="col">Inteligência</th><th scope="col">Plano</th><th scope="col">Consumo no ciclo</th><th scope="col">Por fornecedor</th><th scope="col">Teto</th></tr></thead>
          <tbody>{data.companies.map((c) => <CompanyRow key={c.client_id} c={c} plans={plans} providers={data.providers} limitKeys={data.limit_keys}
            onSave={(patch) => act(() => updateIntelTenant(c.client_id, patch), `${c.name} atualizada.`)} />)}</tbody>
        </table></div>
      </section>

      <div className="aiUsageTwo">{data.plans.map((p) => <PlanCard key={p.plan} plan={p.plan} limits={p.limits} limitKeys={data.limit_keys}
        onSave={(limits) => act(() => updateIntelPlan(p.plan, limits), `Plano ${p.plan} atualizado.`)} />)}</div>

      <section className="aiUsageCard" aria-label="Histórico de requisições">
        <h3>Histórico de requisições {data.errors.length ? <small className="clipWarn">{data.errors.length} com erro ou bloqueio</small> : null}</h3>
        {!data.runs.length ? <p className="libHint">Nenhuma pesquisa ainda.</p> : <div className="matrixGridWrap"><table className="aiUsageTable">
          <thead><tr><th scope="col">Quando</th><th scope="col">Empresa</th><th scope="col">Recurso</th><th scope="col">Status</th><th scope="col">Fornecedor</th><th scope="col">Itens</th><th scope="col">Tentativas</th></tr></thead>
          <tbody>{data.runs.map((r, i) => <tr key={`${r.created_at}:${i}`}>
            <td>{when(r.created_at)}</td><td>{r.client_name || (r.client_id ? r.client_id : "Coleta pública")}</td><td>{r.feature} · {r.need}</td>
            <td>{r.status === "ok" ? STATUS_LABEL.ok : <span className="clipWarn">{STATUS_LABEL[r.status] || r.status}</span>}</td>
            <td>{r.provider ? PROVIDER_LABEL[r.provider] || r.provider : "—"}</td><td>{r.items_count}</td>
            <td><small className="libHint">{(r.providers_tried || []).map((t) => `${PROVIDER_LABEL[t.provider] || t.provider}: ${t.outcome}`).join(" → ") || "cache"}</small></td>
          </tr>)}</tbody>
        </table></div>}
      </section>
    </> : null}
  </div></Shell>;
}
