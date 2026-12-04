import { useEffect, useRef, useState } from "react";
import { Sparkles, Clock, FileText, RefreshCw } from "lucide-react";
import "./MuseCampaignAnalysis.css";
import { analyzeMetaMuse } from "../../app/api";

function inlineText(value: string) {
  return value.split(/(\*\*[^*]+\*\*)/g).map((part, i) => part.startsWith("**") && part.endsWith("**") ? <strong key={i}>{part.slice(2, -2)}</strong> : part);
}

function AnalysisText({ value }: { value: string }) {
  return <div className="muse-report">{value.split(/\n\s*\n/).filter(block => block.trim()).map((block, i) => <div className="muse-report-block" key={i}>{block.split("\n").filter(line => line.trim()).map((line, j) => {
    const clean = line.trim();
    if (/^#{1,6}\s/.test(clean) || /^\*\*[^*]+\*\*:?$/.test(clean)) return <h3 key={j}>{inlineText(clean.replace(/^#{1,6}\s+/, ""))}</h3>;
    if (/^[-*•]\s/.test(clean)) return <div className="muse-bullet" key={j}>{inlineText(clean.slice(2))}</div>;
    return <p key={j}>{inlineText(clean)}</p>;
  })}</div>)}</div>;
}

function CampaignEvidence({ campaigns }: { campaigns: unknown[] }) {
  const rows = campaigns.filter((row): row is Record<string, unknown> => !!row && typeof row === "object" && !Array.isArray(row));
  const number = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? value : null;
  const format = (value: unknown, suffix = "") => {
    const n = number(value);
    return n === null ? "—" : n.toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + suffix;
  };
  const metrics = (row: Record<string, unknown>) => row.metrics && typeof row.metrics === "object" ? row.metrics as Record<string, unknown> : row;
  const sum = (key: string) => {
    const values = rows.map(row => number(metrics(row)[key]));
    return values.length && values.every(v => v !== null) ? values.reduce<number>((a, v) => a + (v ?? 0), 0) : null;
  };
  const impressions = sum("impressions"), clicks = sum("clicks");
  return <section className="muse-evidence" aria-label="Dados da análise">
    <div className="muse-kpis">
      {[["Campanhas analisadas", format(rows.length)], ["Impressões", format(impressions)], ["Cliques totais", format(clicks)], ["CTR agregado", format(impressions && clicks !== null ? clicks / impressions * 100 : null, "%")]].map(([label, value]) => <div key={label}><span>{label}</span><strong>{value}</strong></div>)}
    </div>
    <details className="muse-evidence-details"><summary>Ver métricas por campanha</summary>
      <div className="muse-table-scroll"><table><thead><tr><th>Campanha</th><th>Objetivo</th><th>Impressões</th><th>Cliques</th><th>CTR</th><th>ROAS</th></tr></thead><tbody>
      {rows.map((row, i) => <tr key={String(row.id ?? i)}><td>{typeof row.name === "string" ? row.name : "Campanha " + (i + 1)}</td><td>{typeof row.objective === "string" ? row.objective.replace(/^OUTCOME_/, "") : "—"}</td><td>{format(metrics(row).impressions)}</td><td>{format(metrics(row).clicks)}</td><td>{format(metrics(row).ctr, "%")}</td><td>{format(metrics(row).roas, "x")}</td></tr>)}
      </tbody></table></div>
    </details>
  </section>;
}

export default function MuseCampaignAnalysis({ clientId }: { clientId: string }) {
  const [days, setDays] = useState(30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<Awaited<ReturnType<typeof analyzeMetaMuse>> | null>(null);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);
  async function run() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setBusy(true); setError(""); setResult(null);
    try {
      const response = await analyzeMetaMuse(clientId, days, controller.signal);
      if (!controller.signal.aborted) setResult(response);
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "Não foi possível analisar.");
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }
  return <section className="ds-section muse-panel">
    <div className="muse-header">
      <div className="muse-heading"><span className="muse-symbol"><Sparkles size={22}/></span><div>
        <span className="muse-eyebrow">INTELIGÊNCIA DE MÍDIA · META MUSE</span>
        <h2 className="ds-sectionTitle">Análise de campanhas</h2>
        <p className="ds-caption">Diagnóstico de desempenho e oportunidades de otimização.</p>
      </div></div>
      <span className="muse-readonly">Somente leitura</span>
    </div>
    <div className="muse-toolbar">
      <label><Clock size={16}/> Período <select value={days} disabled={busy} onChange={e => { setDays(Number(e.target.value)); setResult(null); setError(""); }}>
        <option value={7}>7 dias</option><option value={30}>30 dias</option><option value={90}>90 dias</option>
      </select></label>
      <button type="button" className="ds-button is-primary muse-action" disabled={busy} onClick={() => void run()}>{busy ? <RefreshCw size={16} className="muse-spin"/> : <Sparkles size={16}/>} {busy ? "Analisando…" : result ? "Atualizar análise" : "Analisar campanhas Meta"}</button>
    </div>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {busy ? <p role="status" className="muse-empty">Consultando as métricas e preparando o diagnóstico…</p> : null}
    {result ? <div aria-live="polite">
      <div className="muse-result-header"><FileText size={20}/><div><strong>Relatório de inteligência</strong><p className="ds-caption">{result.date_range?.since} a {result.date_range?.until} · {result.campaigns.length} {result.campaigns.length === 1 ? "campanha" : "campanhas"}</p></div></div>
      <CampaignEvidence campaigns={result.campaigns}/>
      <AnalysisText value={result.analysis}/>
      <p className="ds-caption muse-note">Análise gerada por IA. Revise as recomendações antes de alterar campanhas.</p>
    </div> : !busy && !error ? <div className="muse-empty">Selecione o período e gere uma análise das suas campanhas Meta.</div> : null}
  </section>;
}
