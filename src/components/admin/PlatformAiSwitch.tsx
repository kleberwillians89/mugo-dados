import { useEffect, useState } from "react";
import { getPlatformAi, setPlatformAi, type PlatformAiSwitch as State } from "../../app/platformAi";

const when = (value: string | null | undefined) => value
  ? new Date(value).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
  : "";

/** Liga/desliga a IA de todas as empresas. Desligada, o MUGOVERSO segue no modo manual e nenhuma chamada de IA é cobrada. */
export default function PlatformAiSwitch() {
  const [state, setState] = useState<State | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getPlatformAi().then(setState).catch(() => setError("Não foi possível ler o estado da IA."));
  }, []);

  async function toggle() {
    if (!state) return;
    const next = !state.enabled;
    if (!window.confirm(next
      ? "Ligar a IA para todas as empresas? Os recursos de IA voltam a funcionar e a gerar custo na OpenAI/Claude."
      : "Desligar a IA para todas as empresas? Nenhuma chamada de IA sai (conteúdo, briefing, relatórios, respostas automáticas, WhatsApp com IA). Tudo segue no modo manual.")) return;
    setBusy(true); setError(null);
    try { setState(await setPlatformAi(next)); }
    catch (cause) { setError(cause instanceof Error && cause.message ? cause.message : "Não foi possível mudar a IA."); }
    finally { setBusy(false); }
  }

  return <section className={`platformAiSwitch ${state?.enabled === false ? "is-off" : ""}`} aria-labelledby="platform-ai-title">
    <div>
      <h2 id="platform-ai-title">IA da plataforma: {state ? (state.enabled ? "ligada" : "desligada") : "…"}</h2>
      <p>{state?.enabled === false
        ? "Nenhuma chamada de IA sai para nenhuma empresa. Campanhas, Calendário e o resto funcionam no modo manual."
        : "Vale para todas as empresas. Desligue para trabalhar sem IA e sem custo de IA; ligue quando quiser de volta."}
        {state?.updated_at ? ` Última mudança: ${when(state.updated_at)}.` : ""}</p>
      {error ? <p role="alert" className="studioError">{error}</p> : null}
    </div>
    <button type="button" className={`ds-button ${state?.enabled ? "" : "is-primary"}`} disabled={!state || busy} onClick={() => void toggle()}
      aria-pressed={Boolean(state?.enabled)}>
      {busy ? "Salvando…" : state?.enabled ? "Desligar IA de todos" : "Ligar IA de todos"}
    </button>
  </section>;
}
