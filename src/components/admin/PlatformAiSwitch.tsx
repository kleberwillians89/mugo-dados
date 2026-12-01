import { useEffect, useState } from "react";
import { getClientsAi, setClientAi, setPlatformAi, type ClientAiSwitch } from "../../app/platformAi";

const when = (value: string | null | undefined) => value
  ? new Date(value).toLocaleString("pt-BR", { timeZone: "America/Sao_Paulo", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })
  : "";
const message = (cause: unknown, fallback: string) => (cause instanceof Error && cause.message ? cause.message : fallback);

/** IA da plataforma: chave geral (vale para todas) e um botão por empresa. Desligada, a empresa segue no modo manual
 *  e nenhuma chamada de IA é feita (nem cobrada) para ela. */
export default function PlatformAiSwitch() {
  const [global, setGlobal] = useState<{ enabled: boolean; updated_at: string | null } | null>(null);
  const [clients, setClients] = useState<ClientAiSwitch[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getClientsAi()
      .then((r) => { setGlobal({ enabled: r.enabled, updated_at: r.updated_at }); setClients(r.clients); })
      .catch((cause) => setError(message(cause, "Não foi possível ler o estado da IA.")));
  }, []);

  async function toggleGlobal() {
    if (!global) return;
    const next = !global.enabled;
    if (!window.confirm(next
      ? "Ligar a chave geral da IA? As empresas com IA ligada voltam a usar a IA (e a gerar custo)."
      : "Desligar a IA de TODAS as empresas? Nenhuma chamada de IA sai; tudo segue no modo manual.")) return;
    setBusy("global"); setError(null);
    try { const r = await setPlatformAi(next); setGlobal({ enabled: r.enabled, updated_at: r.updated_at }); }
    catch (cause) { setError(message(cause, "Não foi possível mudar a IA.")); }
    finally { setBusy(null); }
  }

  async function toggleClient(client: ClientAiSwitch) {
    const next = !client.enabled;
    setBusy(client.client_id); setError(null);
    try {
      const r = await setClientAi(client.client_id, next);
      setClients((list) => list.map((c) => c.client_id === client.client_id ? { ...c, enabled: r.client_enabled } : c));
    } catch (cause) { setError(message(cause, `Não foi possível mudar a IA de ${client.name}.`)); }
    finally { setBusy(null); }
  }

  const on = clients.filter((c) => c.enabled).length;
  return <section className={`platformAiSwitch ${global?.enabled === false ? "is-off" : ""}`} aria-labelledby="platform-ai-title">
    <div className="platformAiSwitchHead">
      <div>
        <h2 id="platform-ai-title">IA da plataforma: {global ? (global.enabled ? "ligada" : "desligada para todas as empresas") : "…"}</h2>
        <p>{global?.enabled === false
          ? "Chave geral desligada: nenhuma empresa usa IA, mesmo as marcadas como ligadas abaixo."
          : `Chave geral ligada: cada empresa segue o próprio botão (${on} de ${clients.length} com IA ligada).`}
          {global?.updated_at ? ` Última mudança: ${when(global.updated_at)}.` : ""}</p>
      </div>
      <button type="button" className={`ds-button ${global?.enabled ? "" : "is-primary"}`} disabled={!global || Boolean(busy)}
        onClick={() => void toggleGlobal()} aria-pressed={Boolean(global?.enabled)}>
        {busy === "global" ? "Salvando…" : global?.enabled ? "Desligar IA de todas" : "Ligar chave geral"}
      </button>
    </div>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {clients.length ? <ul className="platformAiClients" aria-label="IA por empresa">
      {clients.map((c) => <li key={c.client_id} className={c.enabled ? "" : "is-off"}>
        <span>{c.name}</span>
        <small>{c.enabled ? (global?.enabled === false ? "Ligada (geral desligado)" : "IA ligada") : "IA desligada · modo manual"}</small>
        <button type="button" className="ds-button" disabled={Boolean(busy)} aria-pressed={c.enabled}
          aria-label={`${c.enabled ? "Desligar" : "Ligar"} IA de ${c.name}`} onClick={() => void toggleClient(c)}>
          {busy === c.client_id ? "Salvando…" : c.enabled ? "Desligar" : "Ligar"}
        </button>
      </li>)}
    </ul> : null}
  </section>;
}
