import { useEffect, useState, type FormEvent } from "react";
import Drawer from "../Drawer";
import BrandProfileFields from "../studio/BrandProfileFields";
import { BRAND_PROFILE_SAVED, getBrandProfile, saveBrandProfile, suggestProfileFromKnowledge, type BrandProfile } from "../../app/studio";
import { getActiveClientId } from "../../app/activeClient";
import { pillarWeightTotal } from "./brandContext.helpers";

/**
 * Editar o Perfil da marca no Contexto da Marca (admin da empresa e equipe). Usa os MESMOS campos do Calendário
 * (BrandProfileFields) e o mesmo PUT /brand-profile, que valida papel e módulo no servidor. Ao salvar, avisa o
 * resto do app (Matriz, Calendário, resumo) pelo evento de perfil salvo: a IA passa a usar o perfil novo.
 */
export default function BrandProfileEditor({ open, onClose, suggestOnOpen = false }: { open: boolean; onClose: () => void; suggestOnOpen?: boolean }) {
  const [profile, setProfile] = useState<BrandProfile | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [notes, setNotes] = useState<string[]>([]);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const clientId = getActiveClientId();
    const current = () => alive && getActiveClientId() === clientId;
    setProfile(null); setError(null); setNotes([]); setSuggesting(suggestOnOpen);
    void (async () => {
      try {
        const d = await getBrandProfile();
        if (!current()) return;
        setProfile(d.profile);
        if (suggestOnOpen) {
          const result = await suggestProfileFromKnowledge();
          if (current()) { setProfile(result.profile); setNotes(result.notes); }
        }
      } catch (cause) {
        if (current()) setError(cause instanceof Error ? cause.message : "Não foi possível carregar ou sugerir o perfil.");
      } finally { if (current()) setSuggesting(false); }
    })();
    return () => { alive = false; };
  }, [open, suggestOnOpen]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!profile || suggesting || busy) return;
    setBusy(true); setError(null);
    try {
      const result = await saveBrandProfile(profile);
      window.dispatchEvent(new CustomEvent(BRAND_PROFILE_SAVED, { detail: result.profile }));
      onClose();
    } catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível salvar o perfil."); }
    finally { setBusy(false); }
  }

  const total = profile ? pillarWeightTotal(profile) : 100;
  return <Drawer open={open} title="Perfil da marca" description="Base para a IA escrever no jeito da marca." width="lg" onClose={() => { if (!busy && !suggesting) onClose(); }}>
    {profile ? <form className="studioForm" onSubmit={(e) => void submit(e)} data-testid="brand-profile-editor">
      {suggesting ? <p role="status" className="libHint">Lendo o conhecimento já registrado da marca…</p> : null}
      {notes.length ? <div className="aiResult" role="status">{notes.map((n, i) => <p key={i}>{n}</p>)}</div> : null}
      <fieldset disabled={suggesting || busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}><BrandProfileFields profile={profile} onChange={setProfile} /></fieldset>
      {profile.pillars.length && total !== 100 ? <p className="studioWarn" role="status">Os pesos dos pilares somam {total}%. O ideal é fechar 100%.</p> : null}
      {error ? <p role="alert" className="studioError">{error}</p> : null}
      <div className="studioActions">
        <button type="button" className="ds-button" disabled={busy || suggesting} onClick={onClose}>Cancelar</button>
        <button className="ds-button is-primary" disabled={busy || suggesting}>{busy ? "Salvando…" : "Salvar perfil"}</button>
      </div>
    </form> : error ? <p role="alert" className="studioError">{error}</p> : <p className="libHint" role="status">{suggesting ? "Lendo o conhecimento da marca…" : "Carregando perfil…"} </p>}
  </Drawer>;
}
