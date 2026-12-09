import IntelDigest from "../components/intel/IntelDigest";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import { LIBRARY_ACCEPT, LIBRARY_CATEGORIES, addLibraryLink, deleteLibraryItem, formatBytes, listLibrary, previewKind, uploadLibraryFile,
  type LibraryCategory, type LibraryItem } from "../app/library";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import LibraryCloudImport from "../components/library/LibraryCloudImport";
import "../styles/studio.css";

/** Arte enviada para posts e anúncios antes da Biblioteca virar só marca: não é material de marca. */
const POST_NOTES = new Set(["Criativo de mídia paga", "Capa do vídeo"]);
const isPostFile = (item: LibraryItem) => POST_NOTES.has((item.note || "").trim());
const message = (cause: unknown, fallback: string) => (cause instanceof Error && cause.message ? cause.message : fallback);
type Upload = { name: string; pct: number; error?: string };

/**
 * Biblioteca da marca: só material de marca (logo, identidade, fotos e vídeos da marca, produto, referências, documentos).
 * Arte de post e de anúncio não entra aqui: é enviada no próprio post ou anúncio. A IA aprende com o que foi publicado
 * e com o resultado, não com esta lista.
 */
export default function LibraryPage() {
  const clientId = getActiveClientId();
  const [items, setItems] = useState<LibraryItem[]>([]);
  const [team, setTeam] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [category, setCategory] = useState<LibraryCategory | "todas">("todas");
  const [query, setQuery] = useState("");
  const [adding, setAdding] = useState<"link" | "nuvem" | null>(null);
  const [uploadCategory, setUploadCategory] = useState<LibraryCategory>("produto");
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [viewing, setViewing] = useState<LibraryItem | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [cleaning, setCleaning] = useState(false);
  const fileInput = useRef<HTMLInputElement | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await listLibrary();
      if (getActiveClientId() !== clientId) return;
      setItems(r.items); setTeam(r.team);
    } catch (cause) { setError(message(cause, "Não foi possível abrir a Biblioteca.")); }
    finally { setLoading(false); }
  }, [clientId]);
  useEffect(() => { void load(); }, [load]);

  // Keep private links fresh without changing the viewer or legacy URLs.
  // Re-check the session/tenant after awaiting the existing list endpoint.
  const hasPrivateFiles = items.some((item) => item.private_file);
  useEffect(() => {
    if (!hasPrivateFiles) return;
    let alive = true;
    let pending = false;
    let lastSuccess = Date.now();
    async function renew() {
      if (pending || getActiveClientId() !== clientId) return;
      pending = true;
      try {
        const result = await listLibrary();
        if (!alive || getActiveClientId() !== clientId) return;
        lastSuccess = Date.now();
        const current = new Map(result.items.filter((i) => i.private_file).map((i) => [i.id, i]));
        setItems((list) => list.flatMap((i) => i.private_file ? (current.has(i.id) ? [current.get(i.id)!] : []) : [i]));
        setViewing((item) => item?.private_file ? current.get(item.id) || null : item);
      } catch {
        // Do not extend access to files if the renewed authorization fails.
        if (alive && getActiveClientId() === clientId) {
          setItems((list) => list.filter((i) => !i.private_file));
          setViewing((item) => item?.private_file ? null : item);
          setError("Não foi possível renovar o acesso aos arquivos protegidos.");
        }
      } finally { pending = false; }
    }
    const timer = window.setInterval(() => void renew(), 40 * 60 * 1000);
    const focus = () => { if (document.visibilityState === "visible" && Date.now() - lastSuccess >= 40 * 60 * 1000) void renew(); };
    window.addEventListener("focus", focus);
    return () => { alive = false; window.clearInterval(timer); window.removeEventListener("focus", focus); };
  }, [clientId, hasPrivateFiles]);

  const brand = useMemo(() => items.filter((i) => !isPostFile(i)), [items]);
  const postFiles = useMemo(() => items.filter(isPostFile), [items]);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return brand.filter((i) => (category === "todas" || i.category === category)
      && (!q || `${i.title} ${i.note || ""}`.toLowerCase().includes(q)));
  }, [brand, category, query]);
  const counts = useMemo(() => {
    const c: Partial<Record<LibraryCategory, number>> = {};
    brand.forEach((i) => { c[i.category as LibraryCategory] = (c[i.category as LibraryCategory] || 0) + 1; });
    return c;
  }, [brand]);

  async function clearPostFiles() {
    const removable = postFiles.filter((i) => i.can_delete);
    if (!removable.length || !window.confirm(`Tirar ${removable.length} ${removable.length === 1 ? "arte de post" : "artes de post"} da Biblioteca? `
      + "Os posts e anúncios que já usam essas artes continuam funcionando.")) return;
    setCleaning(true); setError(null);
    const gone: string[] = [];
    for (const item of removable) {
      try { await deleteLibraryItem(item.id); gone.push(item.id); } catch { /* segue com as outras */ }
    }
    setItems((list) => list.filter((i) => !gone.includes(i.id)));
    if (gone.length < removable.length) setError("Algumas artes não saíram. Tente de novo.");
    setCleaning(false);
  }

  async function sendFiles(files: FileList | File[]) {
    setError(null);
    for (const file of Array.from(files)) {
      setUploads((u) => [...u, { name: file.name, pct: 0 }]);
      const set = (patch: Partial<Upload>) => setUploads((u) => u.map((x) => (x.name === file.name ? { ...x, ...patch } : x)));
      try {
        const r = await uploadLibraryFile(file, uploadCategory, (pct) => set({ pct }));
        setItems((list) => [r.item, ...list]);
        setUploads((u) => u.filter((x) => x.name !== file.name));
      } catch (cause) { set({ error: message(cause, "O envio falhou.") }); }
    }
  }

  async function remove(item: LibraryItem) {
    if (!window.confirm(`Apagar "${item.title}" da Biblioteca?`)) return;
    try { await deleteLibraryItem(item.id); setItems((list) => list.filter((i) => i.id !== item.id)); setViewing(null); }
    catch (cause) { setError(message(cause, "Não foi possível apagar.")); }
  }

  return <Shell title="Biblioteca" variant="editorial"><div className="ds-page studioPage libPage">
    <PageHeader company={getActiveClientName() || "empresa"} title="Biblioteca"
      controls={<div className="libActions">
        <button type="button" className="ds-button" onClick={() => setAdding(adding === "nuvem" ? null : "nuvem")}>Importar do Drive ou Canva</button>
        <button type="button" className="ds-button" onClick={() => setAdding(adding === "link" ? null : "link")}>Adicionar link</button>
        <button type="button" className="ds-button is-primary" onClick={() => fileInput.current?.click()}>Enviar arquivo</button>
      </div>} />
    <IntelDigest consumer="biblioteca" title="Referências salvas da inteligência" canDraft={false} />
    <p className="libIntro">{team ? "Só material da marca: logo, identidade, fotos e vídeos da marca, produto, referências e documentos. Arte de post e de anúncio não entra aqui: ela é enviada no próprio post."
      : "Mande aqui o material da marca: logo, fotos de produto, ensaios, referências e documentos. Arte de post não precisa vir para cá."}</p>

    <input ref={fileInput} type="file" multiple hidden accept={[...LIBRARY_ACCEPT, ".jpg", ".jpeg", ".png"].join(",")}
      onChange={(e) => { if (e.target.files?.length) void sendFiles(e.target.files); e.target.value = ""; }} />
    <div className={`libDrop${dragOver ? " is-over" : ""}`} onDragOver={(e) => { e.preventDefault(); setDragOver(true); }} onDragLeave={() => setDragOver(false)}
      onDrop={(e) => { e.preventDefault(); setDragOver(false); if (e.dataTransfer.files.length) void sendFiles(e.dataTransfer.files); }}>
      <span>Arraste arquivos aqui ou <button type="button" className="ds-link" onClick={() => fileInput.current?.click()}>escolha no computador</button></span>
      <label>Entra como<select value={uploadCategory} onChange={(e) => setUploadCategory(e.target.value as LibraryCategory)}>
        {(Object.keys(LIBRARY_CATEGORIES) as LibraryCategory[]).map((c) => <option key={c} value={c}>{LIBRARY_CATEGORIES[c]}</option>)}</select></label>
      <small>Imagem, vídeo, PDF, Office ou ZIP, até 500 MB</small>
    </div>
    {uploads.length ? <ul className="libUploads" aria-label="Envios">{uploads.map((u) => <li key={u.name}>
      <span>{u.name}</span>{u.error ? <b className="libErr">{u.error}</b> : <span className="briefBar"><i style={{ width: `${u.pct}%` }} /></span>}
      {u.error ? <button type="button" className="ds-link" onClick={() => setUploads((x) => x.filter((y) => y.name !== u.name))}>Fechar</button> : <small>{u.pct}%</small>}
    </li>)}</ul> : null}
    {adding === "nuvem" ? <LibraryCloudImport knownTitles={items.map((i) => i.title)} onClose={() => setAdding(null)}
      onAdded={(item) => setItems((l) => [item, ...l])} /> : null}
    {adding === "link" ? <LinkForm onCancel={() => setAdding(null)} onSaved={(item) => { setItems((l) => [item, ...l]); setAdding(null); }} onError={setError} /> : null}
    {error ? <div className="ds-notice is-negative" role="alert"><p className="ds-noticeTitle">{error}</p></div> : null}

    {team && postFiles.length ? <div className="ds-notice libCleanup" role="status">
      <p>{postFiles.length} {postFiles.length === 1 ? "arte enviada para post ou anúncio está" : "artes enviadas para posts e anúncios estão"} na Biblioteca, mas não {postFiles.length === 1 ? "é" : "são"} material de marca.</p>
      <button type="button" className="ds-button" disabled={cleaning} onClick={() => void clearPostFiles()}>{cleaning ? "Tirando…" : "Tirar da Biblioteca"}</button>
    </div> : null}
    <div className="libToolbar">
      <input className="libSearch" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Buscar" aria-label="Buscar na Biblioteca" />
    </div>
    <div className="libChips" aria-label="Categorias">
      <button type="button" className={`libChip${category === "todas" ? " is-on" : ""}`} onClick={() => setCategory("todas")}>Todas</button>
      {(Object.keys(LIBRARY_CATEGORIES) as LibraryCategory[]).map((c) => <button key={c} type="button" className={`libChip${category === c ? " is-on" : ""}`}
        onClick={() => setCategory(c)}>{LIBRARY_CATEGORIES[c]}{counts[c] ? <small>{counts[c]}</small> : null}</button>)}
    </div>

    {loading && !items.length ? <p className="libHint">Carregando…</p> : null}
    {!loading && !shown.length ? <div className="libEmpty">
      <p>Nada aqui ainda. Envie o material da marca ou cole um link do Drive, Canva ou Figma.</p>
    </div> : null}
    <ul className="libGrid" aria-label="Materiais">{shown.map((item) => <li key={item.id}>
      <button type="button" className="libCard" onClick={() => setViewing(item)} aria-label={`Abrir ${item.title}`}>
        <Thumb item={item} />
        <span className="libCardBody"><b>{item.title}</b>
          <small>{item.kind === "post" ? "Post aprovado" : LIBRARY_CATEGORIES[item.category as LibraryCategory] || "Outro"}
            {item.side === "cliente" ? " · do cliente" : ""}{item.size_bytes ? ` · ${formatBytes(item.size_bytes)}` : ""}</small></span>
      </button>
    </li>)}</ul>

    {viewing ? <Viewer item={viewing} onClose={() => setViewing(null)} onDelete={viewing.can_delete && viewing.kind !== "post" ? () => void remove(viewing) : undefined} /> : null}
  </div></Shell>;
}

function Thumb({ item }: { item: LibraryItem }) {
  const kind = previewKind(item);
  if (kind === "image") return <span className="libThumb"><img src={item.url} alt="" loading="lazy" /></span>;
  if (kind === "video") return <span className="libThumb"><video src={`${item.url}#t=0.5`} muted preload="metadata" /><i className="libBadge">Vídeo</i></span>;
  const label = kind === "pdf" ? "PDF" : kind === "link" ? (hostOf(item.url) || "Link") : (item.url.split(".").pop() || "Arquivo").toUpperCase().slice(0, 5);
  return <span className={`libThumb is-${kind}`}><span className="libThumbLabel">{label}</span></span>;
}

function hostOf(url: string): string {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return ""; }
}

function Viewer({ item, onClose, onDelete }: { item: LibraryItem; onClose: () => void; onDelete?: () => void }) {
  const kind = previewKind(item);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return <div className="libViewer" role="dialog" aria-modal="true" aria-label={item.title} onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
    <div className="libViewerBox">
      <header><div><b>{item.title}</b><small>{item.kind === "post" ? "Post aprovado no Calendário" : `${LIBRARY_CATEGORIES[item.category as LibraryCategory] || ""}${item.created_by_name ? ` · enviado por ${item.created_by_name}` : ""}`}</small></div>
        <button type="button" className="ds-button" onClick={onClose} aria-label="Fechar">Fechar</button></header>
      <div className="libViewerMedia">
        {kind === "image" ? <img src={item.url} alt={item.title} /> : kind === "video" ? <video src={item.url} controls /> :
          kind === "pdf" ? <iframe src={item.url} title={item.title} /> : <p className="libHint">Sem prévia. Abra em uma nova aba.</p>}
      </div>
      {item.note ? <p className="libNote">{item.note}</p> : null}
      <footer>
        <a className="ds-button is-primary" href={item.url} target="_blank" rel="noopener noreferrer">{item.kind === "link" ? "Abrir link" : "Baixar / abrir"}</a>
        {item.permalink ? <a className="ds-button" href={item.permalink} target="_blank" rel="noopener noreferrer">Ver no Instagram</a> : null}
        <button type="button" className="ds-button" onClick={() => { void navigator.clipboard?.writeText(item.url); }}>Copiar link</button>
        {onDelete ? <button type="button" className="ds-link libDelete" onClick={onDelete}>Apagar</button> : null}
      </footer>
    </div>
  </div>;
}

function LinkForm({ onCancel, onSaved, onError }: { onCancel: () => void; onSaved: (item: LibraryItem) => void; onError: (m: string | null) => void }) {
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<LibraryCategory>("referencia");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const valid = /^https:\/\/\S+\.\S+/.test(url.trim());
  return <form className="libLinkForm" onSubmit={async (e) => {
    e.preventDefault(); setBusy(true); onError(null);
    try { onSaved((await addLibraryLink({ url: url.trim(), title: title.trim() || undefined, category, note: note.trim() || undefined })).item); }
    catch (cause) { onError(message(cause, "Não foi possível salvar o link.")); }
    finally { setBusy(false); }
  }}>
    <input value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://drive.google.com/…" aria-label="Link" autoFocus />
    <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Nome (opcional)" aria-label="Nome do link" />
    <select value={category} onChange={(e) => setCategory(e.target.value as LibraryCategory)} aria-label="Categoria">
      {(Object.keys(LIBRARY_CATEGORIES) as LibraryCategory[]).map((c) => <option key={c} value={c}>{LIBRARY_CATEGORIES[c]}</option>)}</select>
    <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Observação (opcional)" aria-label="Observação" />
    <button type="submit" className="ds-button is-primary" disabled={!valid || busy}>{busy ? "Salvando…" : "Salvar link"}</button>
    <button type="button" className="ds-button" onClick={onCancel}>Cancelar</button>
  </form>;
}
