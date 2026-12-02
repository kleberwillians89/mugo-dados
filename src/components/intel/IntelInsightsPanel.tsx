import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  DRAFT_LABEL, KIND_LABEL, generateInsights, getInsights, recommendationToDraft,
  type IntelInsight, type IntelModule, type IntelRecommendation,
} from "../../app/intelModules";

type Props = {
  module: IntelModule; title: string; description: string; canGenerate: boolean;
  /** Prospecção pede segmento e cidade das empresas. */
  askTarget?: boolean;
  askCity?: boolean;
};

const day = (v: string | null | undefined) => (v ? new Date(v).toLocaleDateString("pt-BR", { day: "2-digit", month: "short" }) : "");
const message = (cause: unknown, fallback: string) => (cause instanceof Error && cause.message ? cause.message : fallback);
const FACT_LABEL: Record<string, string> = { preco: "Preço", promocao: "Promoção", frete: "Frete", lancamento: "Lançamento" };
const DONE_LABEL: Record<string, string> = { briefing: "Virou briefing", calendario: "Está no Calendário", prospeccao: "Salva em oportunidades" };

/**
 * Inteligência de mercado do módulo: recomendações cruzando os dados da marca com pesquisa pública.
 * Cada recomendação mostra as fontes pelo número; vira rascunho só quando a equipe pede. Nada é publicado
 * nem alterado em campanha. Abre com a última recomendação guardada (sem nova pesquisa).
 */
export default function IntelInsightsPanel({ module, title, description, canGenerate, askTarget = false, askCity = false }: Props) {
  const [insight, setInsight] = useState<IntelInsight | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [category, setCategory] = useState("");
  const [location, setLocation] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try { setInsight((await getInsights(module)).items[0] || null); } catch { setInsight(null); } finally { setLoading(false); }
  }, [module]);
  useEffect(() => { void load(); }, [load]);

  async function generate(event?: FormEvent) {
    event?.preventDefault();
    setBusy("generate"); setError(null); setNotice(null);
    try {
      const fresh = await generateInsights(module, askTarget ? { category: category.trim(), location: location.trim() } : askCity ? { location: location.trim() } : {});
      setInsight(fresh);
      setNotice(fresh.search_status === "ok" ? "Recomendações novas com pesquisa de mercado." : "Recomendações geradas só com os dados da marca: a pesquisa externa não estava disponível agora.");
    } catch (cause) { setError(message(cause, "Não foi possível gerar agora.")); } finally { setBusy(null); }
  }

  async function draft(index: number, rec: IntelRecommendation) {
    if (!insight) return;
    setBusy(`d:${index}`); setError(null); setNotice(null);
    try {
      const r = await recommendationToDraft(insight.id, index);
      const kind = (r.kind || "briefing") as "briefing" | "calendario" | "prospeccao";
      setInsight({ ...insight, recommendations: insight.recommendations.map((x, i) => (i === index ? { ...rec, draft: { kind, id: r.id, duplicate: r.duplicate } } : x)) });
      setNotice(r.duplicate ? "Essa empresa já estava nas oportunidades (não duplicamos)." : `${DONE_LABEL[kind] || "Rascunho criado"}: revise antes de usar.`);
    } catch (cause) { setError(message(cause, "Não foi possível criar o rascunho.")); } finally { setBusy(null); }
  }

  const sources = new Map((insight?.sources || []).map((s) => [s.n, s]));
  return <section className="intelPanel" aria-labelledby={`intel-${module}`}>
    <header className="intelPanelHead">
      <div><h3 id={`intel-${module}`}>{title}</h3><p className="libHint">{description}</p></div>
      {canGenerate && !askTarget && !askCity ? <button type="button" className="ds-button is-primary" disabled={Boolean(busy)} onClick={() => void generate()}>
        {busy === "generate" ? "Pesquisando e analisando…" : insight ? "Atualizar recomendações" : "Gerar recomendações"}</button> : null}
    </header>
    {canGenerate && askCity ? <form className="intelPanelAsk" onSubmit={generate}>
      <label>Cidade da marca<input value={location} maxLength={100} placeholder="Ex.: Campinas" onChange={(e) => setLocation(e.target.value)} /></label>
      <button type="submit" className="ds-button is-primary" disabled={Boolean(busy)}>{busy === "generate" ? "Pesquisando…" : "Pesquisar eventos"}</button>
    </form> : null}
    {canGenerate && askTarget ? <form className="intelPanelAsk" onSubmit={generate}>
      <label>Segmento das empresas<input value={category} required minLength={2} maxLength={100} placeholder="ex.: clínicas odontológicas" onChange={(e) => setCategory(e.target.value)} /></label>
      <label>Cidade ou região<input value={location} maxLength={100} placeholder="ex.: Campinas" onChange={(e) => setLocation(e.target.value)} /></label>
      <button type="submit" className="ds-button is-primary" disabled={Boolean(busy)}>{busy === "generate" ? "Pesquisando…" : "Pesquisar e qualificar"}</button>
      <small className="libHint">Só dados públicos de empresas (nome, site, cidade e fonte). Nenhum contato pessoal é coletado.</small>
    </form> : null}
    {error ? <p className="studioError" role="alert">{error}</p> : notice ? <p className="studioOk" role="status">{notice}</p> : null}
    {loading ? <p className="libHint">Carregando…</p> : !insight ? <p className="libHint">Nenhuma recomendação ainda.</p> : <>
      <p className="libHint">Gerado em {day(insight.created_at)}{insight.search_status !== "ok" ? " · sem pesquisa externa (só dados da marca)" : ""}</p>
      {insight.summary ? <p>{insight.summary}</p> : null}
      <div className="intelRecs">{insight.recommendations.map((rec, i) => <article key={`${insight.id}:${i}`} className="intelRec">
        <div className="newsChips"><span className="mlChip is-neu">{KIND_LABEL[rec.kind] || rec.kind}</span>
          {rec.fit_score != null ? <span className="mlChip is-neu">Aderência {rec.fit_score}</span> : null}
          <span className="libHint">{rec.evidence}</span></div>
        <h4>{rec.company || rec.title}</h4>
        {rec.event_date ? <p>{[rec.event_date, rec.location].filter(Boolean).join(" · ")}</p> : null}
        {rec.description ? <p>{rec.description}</p> : null}
        {rec.why ? <p><b>Por quê:</b> {rec.why}</p> : null}
        {rec.action ? <p className="newsAction"><b>Ação:</b> {rec.action}</p> : null}
        {rec.hook ? <p><b>Gancho:</b> {rec.hook}</p> : null}
        {rec.sources.length ? <p className="intelRecSources">Fontes: {rec.sources.map((n) => {
          const s = sources.get(n);
          return s ? <a key={n} href={s.url} target="_blank" rel="noreferrer noopener" title={s.title}>[{n}] {s.source_name || "fonte"}</a> : null;
        })}</p> : null}
        {canGenerate ? (rec.draft ? <span className="studioOk">{DONE_LABEL[rec.draft.kind] || "Rascunho criado"}</span>
          : <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => void draft(i, rec)}>{busy === `d:${i}` ? "Criando…" : DRAFT_LABEL[module]}</button>) : null}
      </article>)}</div>
      {module === "benchmarking" ? insight.sources.filter((source) => source.facts?.length).map((source) =>
        <article className="intelRec" key={source.n}>
          <h4>{source.title}</h4>
          <ul>{source.facts?.map((fact) => <li key={fact.kind}><b>{FACT_LABEL[fact.kind] || fact.kind}</b> {fact.text}</li>)}</ul>
          <p><a href={source.url} target="_blank" rel="noreferrer noopener">[{source.n}] Ver página original</a>
            {source.collected_at ? <> · Coletado em {new Date(source.collected_at).toLocaleDateString("pt-BR", { timeZone: "America/Sao_Paulo" })}</> : null}</p>
        </article>) : null}
      {insight.sources.length ? <details className="intelSources"><summary>Fontes pesquisadas ({insight.sources.length})</summary><ol>
        {insight.sources.map((s) => <li key={s.n} value={s.n}><a href={s.url} target="_blank" rel="noreferrer noopener">{s.title}</a>
          <small className="libHint"> · {[s.source_name, s.author, s.published_at ? `publicada ${day(s.published_at)}` : "sem data", s.collected_at ? `coletada ${day(s.collected_at)}` : ""].filter(Boolean).join(" · ")}</small></li>)}
      </ol></details> : null}
    </>}
  </section>;
}
