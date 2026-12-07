import { useEffect, useState } from "react";
import { KIND_LABEL, digestToDraft, getDigest, type DigestItem, type IntelConsumer, type IntelDigestData } from "../../app/intelModules";

type Props = { consumer: IntelConsumer; title: string; canDraft: boolean; draftLabel?: string; emptyHint?: string };

const day = (v: string | null | undefined) => (v ? new Date(v).toLocaleDateString("pt-BR", { day: "2-digit", month: "short" }) : "");
const DONE: Record<string, string> = { briefing: "Virou briefing", calendario: "Está no Calendário", prospeccao: "Nas oportunidades" };

/**
 * O que a inteligência externa já encontrou, servido nesta tela sem nenhuma pesquisa nova (Clipping e
 * recomendações dos módulos). Sugestão vira rascunho só quando a equipe pede; nada é enviado nem publicado.
 * Sem nada coletado ainda, o bloco não aparece.
 */
export default function IntelDigest({ consumer, title, canDraft, draftLabel = "Criar rascunho", emptyHint }: Props) {
  const [expanded, setExpanded] = useState(false);
  const [data, setData] = useState<IntelDigestData | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    let alive = true;
    getDigest(consumer).then((d) => { if (alive) setData(d); }).catch(() => { if (alive) setData(null); });
    return () => { alive = false; };
  }, [consumer]);

  async function draft(item: DigestItem, key: string) {
    setBusy(key); setNote(null);
    try {
      const r = await digestToDraft(consumer, item);
      setData((d) => d && { ...d, items: d.items.map((x) => (x === item ? { ...x, draft: { kind: r.kind, id: r.id } } : x)) });
      setNote({ ok: true, text: `${DONE[r.kind] || "Rascunho criado"}. Revise antes de usar: nada foi enviado.` });
    } catch (cause) {
      setNote({ ok: false, text: cause instanceof Error && cause.message ? cause.message : "Não foi possível criar o rascunho." });
    } finally { setBusy(null); }
  }

  if (!data || (!data.items.length && !data.references.length)) {
    return emptyHint && data ? <p className="libHint intelDigestEmpty">{emptyHint}</p> : null;
  }
  return <section className="intelPanel intelDigest" aria-label={title}>
    <header className="intelPanelHead"><div><h3>{title}</h3><p className="libHint">{data.items.length} sugestões · {data.references.length} referências</p></div><button type="button" className="ds-button" aria-expanded={expanded} onClick={() => setExpanded(v => !v)}>{expanded ? "Recolher" : "Expandir"}</button></header>
    <div hidden={!expanded}><p className="libHint">Recomendações baseadas na inteligência de mercado da sua marca.</p>
    {note ? <p className={note.ok ? "studioOk" : "studioError"} role={note.ok ? "status" : "alert"}>{note.text}</p> : null}
    {data.items.length ? <div className="intelRecs">{data.items.map((item, i) => {
      const key = `${item.origin}:${item.insight_id || item.clipping_id}:${item.index ?? i}`;
      return <article key={key} className="intelRec">
        <div className="newsChips"><span className="mlChip is-neu">{KIND_LABEL[item.kind] || item.kind}</span><span className="libHint">{day(item.collected_at)}</span></div>
        <h4>{item.title}</h4>
        {item.detail ? <p className="newsAction">{item.detail}</p> : null}
        {item.why ? <p><b>Por quê:</b> {item.why}</p> : null}
        {item.sources.length ? <p className="intelRecSources">{item.sources.map((s) => <a key={s.url} href={s.url} target="_blank" rel="noreferrer noopener" title={s.title}>{s.source_name || "fonte"}</a>)}</p> : null}
        {canDraft ? (item.draft ? <span className="studioOk">{DONE[item.draft.kind] || "Rascunho criado"}</span>
          : <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => void draft(item, key)}>{busy === key ? "Criando…" : draftLabel}</button>) : null}
      </article>;
    })}</div> : null}
    {data.references.length ? <ol className="intelDigestRefs">{data.references.map((r) => <li key={r.url}>
      <a href={r.url} target="_blank" rel="noreferrer noopener">{r.title}</a>
      <small className="libHint"> · {[r.source_name, r.author, r.published_at ? `publicada ${day(r.published_at)}` : "sem data", r.collected_at ? `salva ${day(r.collected_at)}` : ""].filter(Boolean).join(" · ")}</small>
    </li>)}</ol> : null}
    </div>
  </section>;
}
