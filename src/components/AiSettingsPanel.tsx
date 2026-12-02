import { useEffect, useRef, useState } from "react";
import { ApiError, getAiSettings, revokeAiCredential, saveAiSettings, type AiModelOption, type AiSettings } from "../app/api";
import { getActiveClientId } from "../app/activeClient";

function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return error instanceof Error ? error.message : "Não foi possível salvar a configuração de IA.";
}

export default function AiSettingsPanel() {
  const clientId = getActiveClientId();
  const epoch = useRef(0);
  const [settings, setSettings] = useState<AiSettings | null>(null);
  const [models, setModels] = useState<AiModelOption[]>([]);
  const [mode, setMode] = useState<AiSettings["mode"]>("platform_managed");
  const [provider, setProvider] = useState<AiSettings["provider"]>("openai");
  const [model, setModel] = useState("gpt-4.1-mini");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    epoch.current += 1;
    setBusy(false);
    setSettings(null); setError(""); setNotice(""); setKey("");
    getAiSettings().then((out) => {
      if (!active || out.settings.client_id !== getActiveClientId()) return;
      setSettings(out.settings); setModels(out.models); setMode(out.settings.mode); setModel(out.settings.model); setProvider(out.settings.provider);
    }).catch((cause) => { if (active) setError(errorMessage(cause)); });
    return () => { active = false; };
  }, [clientId]);

  async function save() {
    const attempt = epoch.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const out = await saveAiSettings({ mode, provider, model, ...(key.trim() ? { api_key: key.trim() } : {}) });
      if (attempt !== epoch.current || out.settings.client_id !== getActiveClientId()) return;
      setSettings(out.settings); setKey(""); setNotice("Configuração de IA salva.");
    } catch (cause) { if (attempt === epoch.current && clientId === getActiveClientId()) setError(errorMessage(cause)); }
    finally { if (attempt === epoch.current && clientId === getActiveClientId()) setBusy(false); }
  }

  async function revoke() {
    const attempt = epoch.current;
    setBusy(true); setError(""); setNotice("");
    try {
      const out = await revokeAiCredential();
      if (attempt !== epoch.current || out.settings.client_id !== getActiveClientId()) return;
      setSettings(out.settings); setMode(out.settings.mode); setProvider(out.settings.provider); setKey("");
      setNotice(out.settings.mode === "byok" ? "Chave removida. Cadastre outra chave para voltar a usar a IA desta empresa." : "Chave removida.");
    } catch (cause) { if (attempt === epoch.current && clientId === getActiveClientId()) setError(errorMessage(cause)); }
    finally { if (attempt === epoch.current && clientId === getActiveClientId()) setBusy(false); }
  }

  return <section className="card cardWide" aria-labelledby="ai-settings-title">
    <div className="sectionHeader"><div>
      <h2 id="ai-settings-title" className="integrationsSectionTitle">Inteligência artificial</h2>
      <div className="p">Escolha entre a IA gerenciada pela Mugô e uma chave exclusiva de um provedor desta empresa.</div>
    </div></div>
    {!settings ? <p className="smallMuted">Carregando configuração…</p> : <div className="onboardingFormGrid">
      <label>Modo de IA<select value={mode} onChange={(event) => {
        const next = event.target.value as AiSettings["mode"];
        setMode(next);
        if (next === "platform_managed") { setProvider("openai"); setModel(models.find((m) => m.provider === "openai")?.model || "gpt-4.1-mini"); setKey(""); }
      }} disabled={busy}>
        <option value="platform_managed">Gerenciada pela Mugô</option><option value="byok">Chave própria (BYOK)</option>
      </select></label>
      <label>Provedor<select value={provider} disabled={busy || mode !== "byok"} onChange={(event) => {
        const next = event.target.value as AiSettings["provider"];
        setProvider(next); setModel(models.find((m) => m.provider === next)?.model || ""); setKey("");
      }}>
        {[...new Set(models.map((m) => m.provider))].map((p) => <option key={p} value={p}>{p === "anthropic" ? "Anthropic / Claude" : p === "google" ? "Google / Gemini" : "OpenAI"}</option>)}
      </select></label>
      {provider !== "openai" ? <p className="smallMuted">Texto estruturado e análise de imagens. A pesquisa web atual requer OpenAI.</p> : null}
      <label>Modelo<select value={model} onChange={(event) => setModel(event.target.value)} disabled={busy}>
        {models.filter((item) => item.provider === provider).map((item) => <option key={item.model} value={item.model}>{item.model}</option>)}
      </select></label>
      {mode === "byok" ? <label>Chave do provedor<input type="password" autoComplete="new-password" value={key}
        onChange={(event) => setKey(event.target.value)}
        placeholder={settings.has_credential && settings.provider === provider ? "Chave configurada — deixe vazio para manter" : "Cole a chave desta empresa"} disabled={busy} />
        <span className="smallMuted">A chave é criptografada no servidor e nunca volta para o navegador.</span></label> : null}
      <div className="onboardingHeroActions">
        <button className="btn btnPrimary" type="button" disabled={busy || !model || (mode === "byok" && (!settings.has_credential || settings.provider !== provider) && !key.trim())} onClick={() => void save()}>{busy ? "Validando…" : "Salvar configuração"}</button>
        {settings.has_credential ? <button className="btn btnGhost" type="button" disabled={busy} onClick={() => void revoke()}>Revogar chave</button> : null}
      </div>
      <p className="smallMuted">Estado: {settings.mode === "platform_managed" ? "IA da Mugô" : settings.credential_status === "valid" ? "chave própria validada" : "chave pendente"}.</p>
    </div>}
    {notice ? <p role="status" className="smallMuted">{notice}</p> : null}
    {error ? <p role="alert" className="errorBox">{error}</p> : null}
  </section>;
}
