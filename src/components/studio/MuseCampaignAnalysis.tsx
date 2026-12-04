import { useEffect, useRef, useState } from "react";
import { analyzeMetaMuse } from "../../app/api";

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
  return <section className="ds-section">
    <div className="ds-sectionHead"><div className="ds-sectionHeadText">
      <h2 className="ds-sectionTitle">Análise Meta com Muse</h2>
      <p className="ds-caption">Recomendações com métricas das campanhas no período. Nenhum anúncio será alterado.</p>
    </div></div>
    <label>Período <select value={days} disabled={busy} onChange={e => { setDays(Number(e.target.value)); setResult(null); setError(""); }}>
      <option value={7}>7 dias</option><option value={30}>30 dias</option><option value={90}>90 dias</option>
    </select></label>{" "}
    <button type="button" className="ds-button is-primary" disabled={busy} onClick={() => void run()}>{busy ? "Analisando…" : "Analisar com Muse"}</button>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {result ? <div aria-live="polite"><p className="ds-caption">{result.date_range?.since} a {result.date_range?.until} · {result.campaigns.length} campanhas</p>
      <div style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>{result.analysis}</div></div> : null}
  </section>;
}
