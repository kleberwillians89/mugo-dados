import { useState } from "react";
import { Check, GitCompare } from "lucide-react";
import { applyMugoIAReview, type MugoIAReview } from "../../app/studio";
import { announceItemChanged, useOpenItem } from "./openItem";

const Lines = ({ lines }: { lines: string[] }) => lines.length ? <>{lines.map((l, i) => <p key={i}>{l}</p>)}</> : <p className="miaReviewEmpty">vazio</p>;

/** Antes e depois do que a Mugô IA propõe mudar. Nada muda até a pessoa escolher e clicar em Aplicar. */
export default function MugoIAReviewCard({ messageId, review, onChange }: { messageId: string | null; review: MugoIAReview; onChange: (review: MugoIAReview) => void }) {
  const opened = useOpenItem();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<Set<string>>(() => new Set(review.campos.map((c) => c.campo)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const unsaved = opened?.id === review.id && opened.pending;

  if (review.status === "aplicada") {
    const labels = review.campos.filter((c) => review.aplicados?.includes(c.campo)).map((c) => c.rotulo);
    return <section className="miaCreate" data-testid="mia-review"><p className="miaCreateDone"><Check size={15} aria-hidden="true" /> Aplicado em {review.titulo}: {labels.join(", ")}.</p></section>;
  }

  async function apply() {
    if (!messageId || !chosen.size) return;
    setBusy(true); setError(null);
    try {
      const r = await applyMugoIAReview(messageId, [...chosen]);
      onChange(r.revisao);
      announceItemChanged(review.tipo, review.id);
    } catch (cause) { setError(cause instanceof Error && cause.message ? cause.message : "Não consegui aplicar agora. Tente de novo."); }
    finally { setBusy(false); }
  }

  const n = review.campos.length;
  return <section className="miaCreate" data-testid="mia-review">
    <header><GitCompare size={16} aria-hidden="true" /><small>Proposta de mudança</small><b>{review.titulo}</b></header>
    {!open ? <div className="miaCreateRow">
      <button type="button" className="ds-button is-primary" onClick={() => setOpen(true)}>Revisar proposta</button>
      <small>{n === 1 ? "1 mudança" : `${n} mudanças`}: {review.campos.map((c) => c.rotulo).join(", ")}. Nada muda sem você aplicar.</small>
    </div> : <>
      {review.campos.map((c) => <fieldset key={c.campo} className="miaReviewField" disabled={busy}>
        <legend><label><input type="checkbox" checked={chosen.has(c.campo)} onChange={(e) => setChosen((now) => {
          const next = new Set(now); if (e.target.checked) next.add(c.campo); else next.delete(c.campo); return next;
        })} /> {c.rotulo}</label></legend>
        <div className="miaReviewDiff">
          <div className="is-before"><small>Antes</small><Lines lines={c.antes} /></div>
          <div className="is-after"><small>Depois</small><Lines lines={c.depois} /></div>
        </div>
        {c.motivo ? <small className="miaHint">{c.motivo}</small> : null}
      </fieldset>)}
      {unsaved ? <p className="miaHint" role="status">Você tem alterações não salvas neste item. Salve ou descarte antes de aplicar.</p> : null}
      <div className="miaCreateRow">
        <button type="button" className="ds-button is-primary" disabled={busy || unsaved || !chosen.size || !messageId} onClick={() => void apply()}>
          {busy ? "Aplicando…" : chosen.size === 1 ? "Aplicar 1 mudança" : `Aplicar ${chosen.size} mudanças`}</button>
        <button type="button" className="ds-button" disabled={busy} onClick={() => setOpen(false)}>Agora não</button>
      </div>
    </>}
    {error ? <p role="alert" className="studioError">{error}</p> : null}
  </section>;
}
