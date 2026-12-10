import { useEffect, useState, type ReactNode } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { getLiveRead, getMediaNow, type LiveReadNote, type MediaNowCampaign, type MediaNowSignal, type MediaNowUnavailable } from "../../app/metaAds";

const SIGNAL: Record<MediaNowSignal, { label: string; tone: string }> = {
  bem: { label: "Indo bem", tone: "is-good" },
  atencao: { label: "Atenção", tone: "is-warn" },
  aprendendo: { label: "Aprendendo", tone: "is-learn" },
};
const brl = (n: number | null | undefined) => n == null ? "—" : n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);
const hasLiveStatus = (campaign: MediaNowCampaign) => campaign.canal === "Meta" && campaign.fonte !== "ultima_sincronizacao";
const campaignSignal = (campaign: MediaNowCampaign) => campaign.canal === "Google"
  ? { label: "Histórico", tone: "is-learn", reason: "Os números vêm do período sincronizado. O relatório não confirma a veiculação atual da campanha." }
  : { ...SIGNAL[campaign.sinal], reason: campaign.motivo };
const int = (n: number | null | undefined) => n == null ? "—" : Math.round(n).toLocaleString("pt-BR");

/** "Sua mídia agora": só campanhas no ar, cada uma com o número que importa para o objetivo dela. Sem palpite. */
export default function MediaNow({ showRecommendations, history, reportLink, googleOnly = false }: { showRecommendations: boolean; history?: ReactNode; reportLink?: ReactNode; googleOnly?: boolean }) {
  const clientId = getActiveClientId();
  const [items, setItems] = useState<MediaNowCampaign[] | null>(null);
  const [channel, setChannel] = useState("");
  const [search, setSearch] = useState("");
  const [view, setView] = useState<"active" | "closed">("active");
  const [spend7, setSpend7] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [tips, setTips] = useState<LiveReadNote[] | null>(null);
  const [unavailable, setUnavailable] = useState<MediaNowUnavailable[]>([]);

  useEffect(() => {
    let alive = true;
    getMediaNow(googleOnly).then((out) => {
      if (!alive || getActiveClientId() !== clientId) return;
      setItems(out.campaigns); setSpend7(out.spend_7d); setUnavailable(out.unavailable || []);
      const judgeable = new Set(out.campaigns.filter((c) => c.recomendavel && hasLiveStatus(c)).map((c) => c.id));
      if (showRecommendations && judgeable.size) {
        // Recomendação da IA só sobre campanha ativa com dado suficiente; no máximo 3.
        getLiveRead().then((read) => { if (alive) setTips((read.melhorias || []).filter((n) => judgeable.has(n.id)).slice(0, 3)); })
          .catch(() => { if (alive) setTips([]); });
      } else setTips([]);
    }).catch((cause) => { if (alive) setError(cause instanceof Error ? cause.message : "Não foi possível ler as campanhas agora."); });
    return () => { alive = false; };
  }, [clientId, showRecommendations, googleOnly]);

  const counts = { atencao: 0, bem: 0, aprendendo: 0 };
  for (const item of items || []) if (item.canal !== "Google") counts[item.sinal]++;
  const priority = { atencao: 0, bem: 1, aprendendo: 2 };
  const filtered = (items || []).filter((campaign) => (!channel || campaign.canal === channel)
    && campaign.campanha.toLocaleLowerCase("pt-BR").includes(search.trim().toLocaleLowerCase("pt-BR")))
    .sort((a, b) => (a.canal === "Google" ? 3 : priority[a.sinal]) - (b.canal === "Google" ? 3 : priority[b.sinal]));
  return <>
    <section className="ds-section mediaNow" aria-labelledby="media-now-title">
      <div className="mediaNowHead">
        <div><h2 id="media-now-title">{googleOnly ? "Desempenho recente no Google Ads" : history ? "Campanhas" : "Desempenho das campanhas recentes"}</h2><small>{googleOnly ? "Dados sincronizados do período" : "Status ao vivo quando disponível"}</small></div>
        {reportLink}
      </div>
      {history ? <div className="mediaNowStatusFilters" role="group" aria-label="Status das campanhas">
        <button type="button" className="ds-button" aria-pressed={view === "active"} onClick={() => setView("active")}>Ativas e recentes</button>
        <button type="button" className="ds-button" aria-pressed={view === "closed"} onClick={() => setView("closed")}>Encerradas</button>
      </div> : null}
      {view === "closed" ? history : <>
      {error ? <p role="alert" className="studioError">{error}</p> : null}
      {items === null && !error ? <p className="libHint" role="status">Consultando campanhas…</p> : null}
      {unavailable.map((u) => u.fallback
        ? <div key={u.code + u.canal} className="ds-notice mediaNowFallback" role="status"><p>{u.message}</p></div>
        : <p key={u.code + u.canal} role="alert" className="studioError">{u.message}</p>)}
      {items && !items.length && !unavailable.length ? <p className="mediaNowEmpty">Nenhuma campanha com dados recentes.</p> : null}
      {items && items.length ? <>
        <div className="mediaNowFilters" role="group" aria-label="Filtrar campanhas">
          <label>Campanha<input type="search" placeholder="Buscar por nome" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
          {!googleOnly ? <label>Canal<select value={channel} onChange={(event) => setChannel(event.target.value)}>
            <option value="">Todos</option><option>Meta</option><option>Google</option>
          </select></label> : null}
        </div>
        <p className="mediaNowResultCount" role="status">{filtered.length} de {items.length} campanhas</p>
        {!filtered.length ? <p className="mediaNowEmpty">Nenhuma campanha corresponde aos filtros.</p> : null}
        <ul className="mediaNowList">{filtered.map((c) => {
          const s = campaignSignal(c);
          return <li key={c.id} className={s.tone}>
            <div className="mediaNowName"><b>{c.campanha}</b><small>{c.canal} · {hasLiveStatus(c) ? "Campanha ativa na Meta · entrega não verificada" : "Status atual não confirmado"} · {c.objetivo}{c.verba_diaria ? ` · ${brl(c.verba_diaria)}/dia` : ""}</small></div>
            <dl>
              <div><dt>Investido</dt><dd>{brl(c.investido)}</dd></div>
              <div><dt>{cap(c.resultado.label)}</dt><dd>{int(c.resultado.value)}</dd></div>
              <div><dt>{cap(c.resultado.cost_label)}</dt><dd>{brl(c.resultado.cost)}</dd></div>
              {c.resultado.roas != null ? <div><dt>ROAS</dt><dd>{c.resultado.roas.toLocaleString("pt-BR", { maximumFractionDigits: 2 })}</dd></div> : null}
            </dl>
            <details className="mediaNowSignal">
              <summary><b className={s.tone}>{s.label}</b><span>Ver diagnóstico</span></summary>
              <p>{s.reason}</p>
            </details>
          </li>;
        })}</ul>
      </> : null}
      </>}
    </section>
    {view === "active" && items ? <section className="ds-section mediaNowTips" aria-labelledby="media-now-analysis">
      <h2 id="media-now-analysis">Resumo de desempenho</h2>
      <dl className="mediaNowTotals" aria-label="Resumo de desempenho">
        {!googleOnly ? <div><dt>Campanhas com status ativo na Meta</dt><dd>{items.filter(hasLiveStatus).length}</dd></div> : null}
        <div><dt>Investimento nos últimos 7 dias</dt><dd>{brl(spend7)}</dd></div>
        {!googleOnly ? <div><dt>Pedem atenção</dt><dd className={counts.atencao ? "is-warn" : ""}>{counts.atencao}</dd></div> : null}
      </dl>
    </section> : null}
    {view === "active" && showRecommendations && tips && tips.length ? <section className="ds-section mediaNowTips" aria-labelledby="media-now-tips">
      <h2 id="media-now-tips">O que a Mugô recomenda</h2>
      <small>Campanhas com histórico e investimento suficientes para avaliar.</small>
      <ol>{tips.map((t) => <li key={`${t.id}:${t.texto}`}><b>{t.campanha}</b> <small>({t.canal})</small>: {t.texto}</li>)}</ol>
    </section> : null}
  </>;
}
