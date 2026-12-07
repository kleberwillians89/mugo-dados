import { useCallback, useEffect, useState } from "react";
import { getCommercialCatalog, getCommercialConfig, saveCommercialConfig, type CommercialConfig, type CommercialModuleOption, type OperationMode } from "../../app/saas";
import "../../styles/saas.css";

export default function CommercialModuleEditor({ clientId }: { clientId: string }) {
  const [catalog, setCatalog] = useState<CommercialModuleOption[]>([]);
  const [saved, setSaved] = useState<CommercialConfig | null>(null);
  const [draft, setDraft] = useState<string[]>([]);
  const [mode, setMode] = useState<OperationMode>("agency_managed");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [options, current] = await Promise.all([getCommercialCatalog(), getCommercialConfig(clientId)]);
      setCatalog(options.modules);
      setSaved(current.configuration);
      setDraft(current.configuration.module_keys ?? []);
      setMode(current.configuration.operation_mode ?? "agency_managed");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Configuração indisponível.");
    } finally { setLoading(false); }
  }, [clientId]);
  useEffect(() => { void reload(); }, [reload]);

  if (loading) return <p className="saMuted">Carregando módulos…</p>;
  if (error && !saved) return <div role="alert" className="saError">Configuração indisponível: {error} <button type="button" onClick={() => void reload()}>Tentar novamente</button></div>;
  if (!saved) return null;
  const dirty = JSON.stringify([...draft].sort()) !== JSON.stringify([...(saved.module_keys ?? [])].sort()) || !saved.configured || mode !== (saved.operation_mode ?? "agency_managed");
  const stateLabel = saved.state === "not_configured" ? "Ainda não configurado (comportamento legado)" :
    saved.state === "explicitly_empty" ? "Nenhum módulo opcional contratado" : "Módulos explicitamente selecionados";

  return <div className="saCommercialEditor">
    <p className="saMuted"><strong>{stateLabel}</strong> · Briefing e Tarefas estão sempre incluídos. Social Media inclui Redação.</p>
    <label className="saField">Modelo de operação<select value={mode} disabled={saving} onChange={e => setMode(e.target.value as OperationMode)}>
      <option value="agency_managed">Operada pela Mugô</option>
      <option value="independent">Operação independente</option>
    </select></label>
    <p className="saMuted">Configuração comercial declarativa. A autonomia operacional e a restrição por módulos ainda não estão ativas.</p>
    <div className="saModuleGrid">
      {catalog.map((item) => <label key={item.key} className="saModuleChoice">
        <input type="checkbox" checked={draft.includes(item.key)} disabled={saving}
          onChange={(event) => setDraft((current) => event.target.checked
            ? [...current, item.key] : current.filter((key) => key !== item.key))} />
        <span>{item.label}</span>
      </label>)}
    </div>
    <div className="saPlanActions">
      {error ? <small role="alert" className="saError">{error}</small> : null}
      <button type="button" className="ds-button" disabled={!dirty || saving || Boolean(error)}
        onClick={async () => {
          setSaving(true); setError("");
          try {
            const result = await saveCommercialConfig(clientId, [...draft].sort(), saved.version, mode);
            setSaved(result.configuration);
            setDraft(result.configuration.module_keys ?? []);
            setMode(result.configuration.operation_mode ?? "agency_managed");
          } catch (cause) {
            setError("Não foi possível salvar. A configuração pode ter sido alterada por outro administrador. Recarregue antes de tentar novamente. " +
              (cause instanceof Error ? cause.message : ""));
          } finally { setSaving(false); }
        }}>{saving ? "Salvando…" : "Salvar configuração"}</button>
      <button type="button" disabled={saving} onClick={() => void reload()}>Recarregar</button>
    </div>
  </div>;
}
