import { uiMessage as message } from "../../app/uiMessage";
import { AlignCenter, AlignJustify, AlignLeft, AlignRight, List, ListOrdered, Quote, Redo2, RemoveFormatting, TriangleAlert, Undo2 } from "lucide-react";
import type { ReactNode } from "react";
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { EditorContent, useEditor, useEditorState, type Editor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import TextAlign from "@tiptap/extension-text-align";
import { CharacterCount, Placeholder } from "@tiptap/extensions";
import Drawer from "../Drawer";
import { STUDIO_FORMATS, type StudioFormat } from "../../app/studio";
import { getActiveClientId } from "../../app/activeClient";
import {
  DOC_KIND_LABEL, PLATFORM_FORMATS, PLATFORM_LABEL, PLATFORM_ORDER, WEEKDAY_LABEL, addOpportunity, createDocument, documentAI, documentToCalendar,
  documentToEmail, getDocument, listDocuments, listMatrices, matrixWeeks, saveDocument, type DocAIAction, type DocAIResult, type DocKind,
  type DocSummary, type MatrixSummary, type OpportunityCreate, type Platform, type StudioDocument,
} from "../../app/contentOps";
import { createDocumentFromTask, linkTaskWork, listRedacaoReviewTargets, submitRedacaoReview, type RedacaoReviewTarget, type TaskContext } from "../../app/taskWork";
import KanbanTaskStart from "../work/KanbanTaskStart";

const SAVE_DELAY_MS = 1200;

/** Texto da IA (parágrafos separados por linha em branco) vira HTML seguro para o editor. */
function textToHtml(text: string): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return text.split(/\n{2,}/).map((block) => `<p>${esc(block.trim()).replace(/\n/g, "<br>")}</p>`).join("");
}

function when(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  return d.toDateString() === today.toDateString()
    ? d.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" })
    : d.toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" });
}

type Props = { canManage: boolean; onOpenCalendar?: () => void; onOpenEmail?: () => void; onOpenSocial?: () => void };

/**
 * Redação (trazida da iAgência): editor de texto estilo Word por marca, com a IA da marca para
 * escrever, continuar, reescrever, encurtar, expandir e corrigir. O texto pode virar post no Calendário.
 */
export default function Redacao({ canManage, onOpenCalendar, onOpenEmail, onOpenSocial }: Props) {
  const clientId = getActiveClientId();
  const [list, setList] = useState<DocSummary[]>([]);
  const [doc, setDoc] = useState<StudioDocument | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [fromTask, setFromTask] = useState(false);
  const [linkExisting, setLinkExisting] = useState(false);
  const [noticeLink, setNoticeLink] = useState<"calendar" | "email" | "social" | null>("calendar");
  useEffect(() => { setLinkExisting(false); }, [clientId]);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      const data = await listDocuments();
      if (getActiveClientId() !== clientId) return;
      setList(data.documents || []);
    } catch (cause) { setError(message(cause, "Não foi possível carregar os documentos.")); }
    finally { setLoading(false); }
  }, [clientId]);
  useEffect(() => { void load(); }, [load]);
  // ?doc=<id>: abre direto o documento (ex.: "Ir para o job" no detalhe da tarefa).
  useEffect(() => {
    const requested = new URLSearchParams(window.location.search).get("doc");
    if (requested) void open(requested);
  }, [clientId]);

  async function open(id: string) {
    setBusy(`open:${id}`); setError(null); setNotice(null);
    try { setDoc((await getDocument(id)).document); }
    catch (cause) { setError(message(cause, "Não foi possível abrir o documento.")); }
    finally { setBusy(null); }
  }

  async function create() {
    setBusy("create"); setError(null); setNotice(null);
    try {
      const created = (await createDocument({ title: "Sem título", kind: "livre" })).document;
      setList((l) => [created, ...l]); setDoc(created);
    } catch (cause) { setError(message(cause, "Não foi possível criar o documento.")); }
    finally { setBusy(null); }
  }

  const onSaved = useCallback((saved: StudioDocument) => {
    setList((l) => [{ ...saved, excerpt: saved.content_text.slice(0, 160) }, ...l.filter((x) => x.id !== saved.id)]);
  }, []);

  const shown = list.filter((d) => !query.trim() || `${d.title} ${d.excerpt || ""}`.toLowerCase().includes(query.trim().toLowerCase()));

  return <section className="redacao" aria-label="Redação">
    <aside className="redacaoList" aria-label="Documentos">
      {canManage ? <button type="button" className="ds-button is-primary" disabled={Boolean(busy)} onClick={() => void create()}>
        {busy === "create" ? "Criando…" : "+ Novo documento"}</button> : null}
      {canManage ? <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => { setFromTask((v) => !v); setNotice(null); }}>
        Selecionar tarefa do Kanban</button> : null}
      {canManage && doc ? <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => { setLinkExisting((v) => !v); setNotice(null); }}>
        Vincular documento à tarefa</button> : null}
      <input type="search" placeholder="Buscar nos textos" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Buscar documentos" />
      {loading ? <p className="libHint">Carregando…</p> : null}
      {!loading && !list.length ? <p className="libHint">Nenhum documento ainda.{canManage ? " Clique em + Novo documento." : ""}</p> : null}
      <ul>{shown.map((d) => <li key={d.id}>
        <button type="button" className={doc?.id === d.id ? "is-active" : ""} disabled={Boolean(busy)} onClick={() => void open(d.id)}>
          <b>{d.title || "Sem título"}</b>
          <small>{DOC_KIND_LABEL[d.kind]} · {when(d.updated_at)}{d.calendar_item_id ? " · no Calendário" : ""}</small>
          {d.excerpt ? <span>{d.excerpt}</span> : null}
        </button>
      </li>)}</ul>
    </aside>
    <div className="redacaoMain">
      {error ? <p role="alert" className="studioError">{error}</p> : null}
      {notice ? <p className="studioOk">{notice}{noticeLink === "calendar" && onOpenCalendar ? <> <button type="button" className="studioLink" onClick={onOpenCalendar}>Abrir o Calendário</button></> : null}
        {noticeLink === "email" && onOpenEmail ? <> <button type="button" className="studioLink" onClick={onOpenEmail}>Abrir o E-mail Marketing</button></> : null}
        {noticeLink === "social" && onOpenSocial ? <> <button type="button" className="studioLink" onClick={onOpenSocial}>Abrir a Matriz do Social Media</button></> : null}</p> : null}
      {fromTask ? <KanbanTaskStart module="redacao" onCancel={() => setFromTask(false)}
        actions={(ctx, deliverable) => <RedacaoFromTask ctx={ctx} deliverable={deliverable}
          onOpen={(created, existed) => { setFromTask(false); void load();
            void open(created).then(() => { setNoticeLink(null);
              setNotice(existed ? "Esta tarefa já tem um documento na Redação: abrimos o que já existe." : "Documento criado a partir da tarefa e ligado a ela."); }); }} />} /> : null}
      {linkExisting && doc ? <KanbanTaskStart module="redacao" onCancel={() => setLinkExisting(false)}
        actions={(ctx, deliverable) => <LinkExistingDocument ctx={ctx} deliverable={deliverable} documentId={doc.id} clientId={clientId}
          onLinked={() => { setLinkExisting(false); setNoticeLink(null); setNotice("Documento vinculado à tarefa."); }} />} /> : null}
      {doc ? <DocumentEditor key={doc.id} doc={doc} canManage={canManage} onSaved={onSaved}
        onNotice={(text, link = "calendar") => { setNoticeLink(link); setNotice(text); }}
        onArchived={(id) => { setDoc(null); setList((l) => l.filter((x) => x.id !== id)); }} />
        : <div className="redacaoEmpty"><p>Abra um documento ao lado{canManage ? " ou crie um novo" : ""}.</p>
          <p className="libHint">A Redação é o editor de texto da marca: escreva posts, legendas, roteiros, artigos, e-mails e releases com a IA da marca. O texto pronto vira post no Calendário.</p></div>}
    </div>
  </section>;
}

type SaveState = "salvo" | "pendente" | "salvando" | "erro";

function LinkExistingDocument({ ctx, deliverable, documentId, clientId, onLinked }: { ctx: TaskContext; deliverable: string; documentId: string; clientId: string | null; onLinked: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function link() {
    setBusy(true); setError(null);
    try {
      if (getActiveClientId() !== clientId) throw new Error("A empresa ativa mudou. Selecione a tarefa novamente.");
      await linkTaskWork(ctx.task.id, { module: "redacao", record_id: documentId, deliverable });
      if (getActiveClientId() === clientId) onLinked();
    }
    catch (cause) { setError(message(cause, "Não foi possível vincular o documento.")); }
    finally { setBusy(false); }
  }
  return <div className="kwActions"><button type="button" className="ds-button is-primary" disabled={busy} onClick={() => void link()}>
    {busy ? "Vinculando…" : "Vincular este documento"}</button>{error ? <p role="alert" className="studioError">{error}</p> : null}</div>;
}

/** Kanban → Redação: escrever com a IA a partir do briefing, ou começar em branco com o briefing anotado. */
function RedacaoFromTask({ ctx, deliverable, onOpen }: { ctx: TaskContext; deliverable: string; onOpen: (id: string, existed: boolean) => void }) {
  const [busy, setBusy] = useState<"ia" | "branco" | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function start(mode: "ia" | "branco") {
    setBusy(mode); setError(null);
    try {
      const r = await createDocumentFromTask(ctx.task.id, { mode, deliverable });
      if (r.created) onOpen(r.created.id, false);
      else if (r.existing[0]) onOpen(r.existing[0].id, true);
    } catch (cause) { setError(message(cause, "Não foi possível criar o documento.")); } finally { setBusy(null); }
  }
  return <div className="kwActions">
    <button type="button" className="ds-button is-primary" disabled={Boolean(busy)} onClick={() => void start("ia")}>{busy === "ia" ? "Escrevendo com a IA da marca…" : "Escrever com a IA da marca"}</button>
    <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => void start("branco")}>{busy === "branco" ? "Criando…" : "Começar em branco"}</button>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
  </div>;
}

function DocumentEditor({ doc, canManage, onSaved, onNotice, onArchived }: {
  doc: StudioDocument; canManage: boolean; onSaved: (d: StudioDocument) => void;
  onNotice: (n: string | null, link?: "calendar" | "email" | "social" | null) => void; onArchived: (id: string) => void;
}) {
  const [toSocial, setToSocial] = useState(false);
  const [reviewTargets, setReviewTargets] = useState<RedacaoReviewTarget[] | null>(null);
  const [reviewSelection, setReviewSelection] = useState("");
  const reviewAttempt = useRef<{ key: string; id: string } | null>(null);
  const [sending, setSending] = useState(false);
  const [title, setTitle] = useState(doc.title);
  const [kind, setKind] = useState<DocKind>(doc.kind);
  const [saveState, setSaveState] = useState<SaveState>("salvo");
  const [savedAt, setSavedAt] = useState(doc.updated_at);
  const [aiOpen, setAiOpen] = useState(true);
  const [toCalendar, setToCalendar] = useState(false);
  const [linked, setLinked] = useState(doc.calendar_item_id);
  const pending = useRef<{ title?: string; kind?: DocKind; content_html?: string }>({});
  const timer = useRef<number | null>(null);

  const flush = useCallback(async () => {
    if (timer.current) { window.clearTimeout(timer.current); timer.current = null; }
    const patch = pending.current;
    if (!Object.keys(patch).length) return;
    pending.current = {};
    setSaveState("salvando");
    try {
      const saved = (await saveDocument(doc.id, patch)).document;
      setSavedAt(saved.updated_at);
      setSaveState(Object.keys(pending.current).length ? "pendente" : "salvo");
      onSaved(saved);
    } catch {
      pending.current = { ...patch, ...pending.current };
      setSaveState("erro");
    }
  }, [doc.id, onSaved]);

  const queue = useCallback((patch: { title?: string; kind?: DocKind; content_html?: string }) => {
    if (!canManage) return;
    pending.current = { ...pending.current, ...patch };
    setSaveState("pendente");
    if (timer.current) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush(), SAVE_DELAY_MS);
  }, [canManage, flush]);

  // Ao trocar de documento ou sair da tela, salva o que ficou pendente.
  useEffect(() => () => { void flush(); }, [flush]);

  const editor = useEditor({
    extensions: [
      StarterKit.configure({ link: { openOnClick: false, autolink: true } }),
      TextAlign.configure({ types: ["heading", "paragraph"] }),
      Placeholder.configure({ placeholder: "Comece a escrever, ou peça para a IA da marca escrever ao lado…" }),
      CharacterCount,
    ],
    content: doc.content_html || "",
    editable: canManage,
    onUpdate: ({ editor: ed }) => queue({ content_html: ed.getHTML() }),
  });

  const counts = useEditorState({ editor, selector: ({ editor: ed }) => ({
    words: ed?.storage.characterCount?.words() ?? 0, chars: ed?.storage.characterCount?.characters() ?? 0,
  }) });

  async function openReview() {
    const client = getActiveClientId();
    setSending(true);
    try {
      const result = await listRedacaoReviewTargets(doc.id);
      if (getActiveClientId() !== client) return;
      setReviewTargets(result.targets);
      setReviewSelection(result.targets.length === 1 ? `${result.targets[0].task_id}:${result.targets[0].requirement_id}:${result.targets[0].link_id}` : "");
    } catch (cause) { onNotice(message(cause, "Não foi possível carregar os entregáveis."), null); }
    finally { setSending(false); }
  }

  async function sendReview() {
    const client = getActiveClientId();
    const target = reviewTargets?.find((t) => `${t.task_id}:${t.requirement_id}:${t.link_id}` === reviewSelection);
    if (!target || !editor || saveState !== "salvo" || Object.keys(pending.current).length) return;
    setSending(true);
    try {
      const saved = (await getDocument(doc.id)).document;
      if (getActiveClientId() !== client) return;
      if (saved.title !== title || saved.kind !== kind || saved.content_html !== editor.getHTML() || Object.keys(pending.current).length) {
        throw new Error("Salve todas as alterações antes de enviar para aprovação.");
      }
      const key = `${client}:${reviewSelection}:${saved.updated_at}`;
      if (reviewAttempt.current?.key !== key) reviewAttempt.current = { key, id: crypto.randomUUID() };
      await submitRedacaoReview(target.task_id, { requirement_id: target.requirement_id, link_id: target.link_id,
        document_id: doc.id, version_id: reviewAttempt.current.id, document_updated_at: saved.updated_at });
      if (getActiveClientId() !== client) return;
      reviewAttempt.current = null; setReviewTargets(null); onNotice("Versão enviada para aprovação interna.", null);
    } catch (cause) { onNotice(message(cause, "Não foi possível enviar para aprovação."), null); }
    finally { setSending(false); }
  }

  async function sendToEmail() {
    if (!window.confirm("Criar um rascunho no E-mail Marketing com este texto?")) return;
    setSending(true);
    try {
      await flush();
      const r = await documentToEmail(doc.id);
      onNotice(`Rascunho "${r.campaign.name}" criado no E-mail Marketing. Lá você escolhe o público, revisa e agenda.`, "email");
    } catch (cause) { onNotice(message(cause, "Não foi possível enviar para o E-mail Marketing."), null); } finally { setSending(false); }
  }

  async function archive() {
    if (!window.confirm("Arquivar este documento? Ele some da lista (o que já foi para o Calendário continua lá).")) return;
    await flush();
    try { await saveDocument(doc.id, { status: "arquivado" }); onArchived(doc.id); }
    catch (cause) { onNotice(message(cause, "Não foi possível arquivar.")); }
  }

  function downloadWord() {
    if (!editor) return;
    const html = `<html><head><meta charset="utf-8"><title>${title.replace(/</g, "")}</title></head><body><h1>${title.replace(/</g, "&lt;")}</h1>${editor.getHTML()}</body></html>`;
    const url = URL.createObjectURL(new Blob(["﻿", html], { type: "application/msword" }));
    const a = document.createElement("a");
    a.href = url; a.download = `${(title || "documento").replace(/[\\/:*?"<>|]+/g, "-").slice(0, 80)}.doc`;
    a.click(); URL.revokeObjectURL(url);
  }

  async function copyText() {
    if (!editor) return;
    try { await navigator.clipboard.writeText(editor.getText({ blockSeparator: "\n\n" })); onNotice("Texto copiado."); } catch { /* segue na tela */ }
  }

  const status = { salvo: `Salvo ${when(savedAt)}`, pendente: "Alterações não salvas…", salvando: "Salvando…", erro: "Não foi possível salvar." }[saveState];

  return <div className="redacaoDoc">
    <div className="redacaoHead">
      <input className="redacaoTitle" aria-label="Título do documento" value={title} maxLength={200} disabled={!canManage} placeholder="Sem título"
        onChange={(e) => { setTitle(e.target.value); queue({ title: e.target.value }); }} onBlur={() => void flush()} />
      <div className="redacaoMeta">
        <label>Tipo<select value={kind} disabled={!canManage} onChange={(e) => { const k = e.target.value as DocKind; setKind(k); queue({ kind: k }); }}>
          {(Object.keys(DOC_KIND_LABEL) as DocKind[]).map((k) => <option key={k} value={k}>{DOC_KIND_LABEL[k]}</option>)}</select></label>
        <span className={`redacaoSave is-${saveState}`} aria-live="polite">{status}</span>
        {saveState === "erro" && canManage ? <button type="button" className="ds-button" onClick={() => void flush()}>Tentar salvar novamente</button> : null}
        <span className="redacaoCount">{counts?.words ?? 0} palavras · {counts?.chars ?? 0} caracteres</span>
        <button type="button" className="studioLink" onClick={() => void copyText()}>Copiar texto</button>
        <button type="button" className="studioLink" onClick={downloadWord}>Baixar (Word)</button>
        {canManage ? <details className="redacaoSendTo">
          <summary className="ds-button">{sending ? "Enviando…" : "Enviar para…"}</summary>
          <div role="menu" aria-label="Enviar o texto para">
            <button type="button" role="menuitem" disabled={sending || saveState !== "salvo"} onClick={(e) => { (e.currentTarget.closest("details") as HTMLDetailsElement).open = false; void openReview(); }}>Aprovação interna<small>Envia a versão salva</small></button>
            <button type="button" role="menuitem" disabled={sending} onClick={(e) => { (e.currentTarget.closest("details") as HTMLDetailsElement).open = false; void flush(); setToCalendar(true); }}>Calendário<small>Vira post em rascunho</small></button>
            <button type="button" role="menuitem" disabled={sending} onClick={(e) => { (e.currentTarget.closest("details") as HTMLDetailsElement).open = false; void sendToEmail(); }}>E-mail Marketing<small>Vira rascunho de e-mail</small></button>
            <button type="button" role="menuitem" disabled={sending} onClick={(e) => { (e.currentTarget.closest("details") as HTMLDetailsElement).open = false; void flush(); setToSocial(true); }}>Social Media<small>Vira pauta na Matriz de conteúdo</small></button>
          </div>
        </details> : null}
        {canManage ? <button type="button" className="studioLink" onClick={() => setAiOpen((v) => !v)}>{aiOpen ? "Esconder IA" : "IA da marca"}</button> : null}
        {canManage ? <button type="button" className="studioLink is-danger" onClick={() => void archive()}>Arquivar</button> : null}
      </div>
    </div>
    {reviewTargets ? <section aria-label="Enviar para aprovação interna">
      {reviewTargets.length ? <><label>Entregável<select value={reviewSelection} onChange={(event) => setReviewSelection(event.target.value)}>
        <option value="">Escolha um entregável</option>{reviewTargets.map((t) => <option key={`${t.task_id}:${t.requirement_id}:${t.link_id}`} value={`${t.task_id}:${t.requirement_id}:${t.link_id}`}>
          {t.task_title} · {t.requirement_title} · {t.content_role === "final" ? "resultado final" : "intermediário"}</option>)}
      </select></label><button type="button" className="ds-button is-primary" disabled={sending || !reviewSelection || saveState !== "salvo"} onClick={() => void sendReview()}>Enviar para aprovação interna</button></>
        : <p>Associe este documento a um entregável no detalhe da tarefa antes de enviar.</p>}
      <button type="button" className="ds-button" disabled={sending} onClick={() => setReviewTargets(null)}>Cancelar</button>
    </section> : null}
    {canManage && editor ? <Toolbar editor={editor} /> : null}
    <div className={`redacaoBody${aiOpen && canManage ? " has-ai" : ""}`}>
      <div className="redacaoPaper" onClick={() => editor?.chain().focus().run()}>
        <EditorContent editor={editor} className="redacaoEditor" />
      </div>
      {aiOpen && canManage && editor ? <AIPanel editor={editor} kind={kind} title={title} onTitle={(t) => { setTitle(t); queue({ title: t }); }} /> : null}
    </div>
    <CalendarDrawer open={toCalendar} doc={{ ...doc, calendar_item_id: linked }} onClose={() => setToCalendar(false)}
      onDone={(text, id) => { setToCalendar(false); setLinked(id); onNotice(text, "calendar"); }} />
    <SocialDrawer open={toSocial} title={title} text={editor?.getText({ blockSeparator: "\n\n" }) || doc.content_text || ""}
      onClose={() => setToSocial(false)} onDone={(text) => { setToSocial(false); onNotice(text, "social"); }} />
  </div>;
}

function Toolbar({ editor }: { editor: Editor }) {
  const s = useEditorState({ editor, selector: ({ editor: ed }) => ({
    bold: ed.isActive("bold"), italic: ed.isActive("italic"), underline: ed.isActive("underline"), strike: ed.isActive("strike"),
    h1: ed.isActive("heading", { level: 1 }), h2: ed.isActive("heading", { level: 2 }), h3: ed.isActive("heading", { level: 3 }),
    bullet: ed.isActive("bulletList"), ordered: ed.isActive("orderedList"), quote: ed.isActive("blockquote"),
    left: ed.isActive({ textAlign: "left" }), center: ed.isActive({ textAlign: "center" }), right: ed.isActive({ textAlign: "right" }), justify: ed.isActive({ textAlign: "justify" }),
    undo: ed.can().undo(), redo: ed.can().redo(),
  }) });
  const block = s.h1 ? "h1" : s.h2 ? "h2" : s.h3 ? "h3" : "p";
  const btn = (label: ReactNode, title: string, active: boolean, run: () => void, disabled = false) =>
    <button type="button" title={title} aria-label={title} aria-pressed={active} className={active ? "is-active" : ""} disabled={disabled}
      onMouseDown={(e) => e.preventDefault()} onClick={run}>{label}</button>;
  const c = () => editor.chain().focus();
  return <div className="redacaoToolbar" role="toolbar" aria-label="Formatação">
    {btn(<Undo2 className="uiGlyph" size={15} aria-hidden="true" />, "Desfazer", false, () => c().undo().run(), !s.undo)}
    {btn(<Redo2 className="uiGlyph" size={15} aria-hidden="true" />, "Refazer", false, () => c().redo().run(), !s.redo)}
    <span className="sep" />
    <select aria-label="Estilo do parágrafo" value={block} onChange={(e) => {
      const v = e.target.value;
      if (v === "p") c().setParagraph().run(); else c().setHeading({ level: Number(v.slice(1)) as 1 | 2 | 3 }).run();
    }}><option value="p">Texto normal</option><option value="h1">Título 1</option><option value="h2">Título 2</option><option value="h3">Título 3</option></select>
    <span className="sep" />
    {btn("B", "Negrito (Ctrl+B)", s.bold, () => c().toggleBold().run())}
    {btn("I", "Itálico (Ctrl+I)", s.italic, () => c().toggleItalic().run())}
    {btn("U", "Sublinhado (Ctrl+U)", s.underline, () => c().toggleUnderline().run())}
    {btn("S", "Tachado", s.strike, () => c().toggleStrike().run())}
    <span className="sep" />
    {btn(<List className="uiGlyph" size={15} aria-hidden="true" />, "Lista", s.bullet, () => c().toggleBulletList().run())}
    {btn(<ListOrdered className="uiGlyph" size={15} aria-hidden="true" />, "Lista numerada", s.ordered, () => c().toggleOrderedList().run())}
    {btn(<Quote className="uiGlyph" size={15} aria-hidden="true" />, "Citação", s.quote, () => c().toggleBlockquote().run())}
    <span className="sep" />
    {btn(<AlignLeft className="uiGlyph" size={15} aria-hidden="true" />, "Alinhar à esquerda", s.left, () => c().setTextAlign("left").run())}
    {btn(<AlignCenter className="uiGlyph" size={15} aria-hidden="true" />, "Centralizar", s.center, () => c().setTextAlign("center").run())}
    {btn(<AlignRight className="uiGlyph" size={15} aria-hidden="true" />, "Alinhar à direita", s.right, () => c().setTextAlign("right").run())}
    {btn(<AlignJustify className="uiGlyph" size={15} aria-hidden="true" />, "Justificar", s.justify, () => c().setTextAlign("justify").run())}
    <span className="sep" />
    {btn(<RemoveFormatting className="uiGlyph" size={15} aria-hidden="true" />, "Limpar formatação", false, () => c().unsetAllMarks().clearNodes().run())}
  </div>;
}

const SELECTION_ACTIONS: { action: DocAIAction; label: string }[] = [
  { action: "reescrever", label: "Reescrever" }, { action: "encurtar", label: "Encurtar" },
  { action: "expandir", label: "Expandir" }, { action: "corrigir", label: "Corrigir" },
];

function AIPanel({ editor, kind, title, onTitle }: { editor: Editor; kind: DocKind; title: string; onTitle: (t: string) => void }) {
  const [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState<DocAIAction | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<(DocAIResult & { range: { from: number; to: number } | null }) | null>(null);
  const selection = useEditorState({ editor, selector: ({ editor: ed }) => {
    const { from, to } = ed.state.selection;
    return from === to ? "" : ed.state.doc.textBetween(from, to, "\n\n");
  } });
  const hasText = useEditorState({ editor, selector: ({ editor: ed }) => !ed.isEmpty });

  async function ask(action: DocAIAction) {
    setBusy(action); setError(null); setResult(null);
    const { from, to } = editor.state.selection;
    try {
      const out = await documentAI({ action, kind, title, instruction, selection, document_text: editor.getText({ blockSeparator: "\n\n" }) });
      setResult({ ...out, range: from === to ? null : { from, to } });
    } catch (cause) { setError(message(cause, "A IA não respondeu agora. Tente de novo.")); }
    finally { setBusy(null); }
  }

  function apply(mode: "inserir" | "substituir") {
    if (!result?.text) return;
    const html = textToHtml(result.text);
    if (mode === "substituir" && result.range) editor.chain().focus().insertContentAt(result.range, html).run();
    else if (result.action === "continuar" || !editor.state.selection.empty) editor.chain().focus("end").insertContent(html).run();
    else editor.chain().focus().insertContent(html).run();
    setResult(null);
  }

  const canReplace = Boolean(result?.range) && ["reescrever", "encurtar", "expandir", "corrigir"].includes(result?.action || "");

  return <aside className="redacaoAI" aria-label="IA da marca">
    <h3>IA da marca</h3>
    <p className="libHint">Escreve no tom de voz da marca, com o que o cliente aprovou e o que performou. Não inventa oferta nem número.</p>
    <label>O que você quer?<textarea rows={4} maxLength={1500} value={instruction} onChange={(e) => setInstruction(e.target.value)}
      placeholder="Ex.: legenda para o lançamento do kit Oud, tom elegante, CTA para o link da bio" /></label>
    <div className="redacaoAIActions">
      <button type="button" className="ds-button is-primary" disabled={Boolean(busy) || (!instruction.trim() && !title.trim())} onClick={() => void ask("escrever")}>
        {busy === "escrever" ? "Escrevendo…" : "Escrever"}</button>
      <button type="button" className="ds-button" disabled={Boolean(busy) || !hasText} onClick={() => void ask("continuar")}>{busy === "continuar" ? "Escrevendo…" : "Continuar o texto"}</button>
      <button type="button" className="ds-button" disabled={Boolean(busy) || !hasText} onClick={() => void ask("titulos")}>{busy === "titulos" ? "Pensando…" : "Sugerir títulos"}</button>
    </div>
    <p className="redacaoAISel">{selection ? <>Trecho selecionado: <b>{selection.length} caracteres</b></> : "Selecione um trecho no texto para reescrever, encurtar, expandir ou corrigir."}</p>
    <div className="redacaoAIActions">
      {SELECTION_ACTIONS.map((a) => <button key={a.action} type="button" className="ds-button" disabled={Boolean(busy) || !selection} onClick={() => void ask(a.action)}>
        {busy === a.action ? "…" : a.label}</button>)}
    </div>
    {error ? <p role="alert" className="studioError">{error}</p> : null}
    {result?.titles?.length ? <div className="redacaoAIResult"><b>Títulos sugeridos</b>
      <ul>{result.titles.map((t) => <li key={t}><button type="button" className="studioLink" onClick={() => { onTitle(t); setResult(null); }}>{t}</button></li>)}</ul></div> : null}
    {result?.text ? <div className="redacaoAIResult">
      <b>Sugestão da IA</b>
      <div className="redacaoAIText">{result.text.split(/\n{2,}/).map((p, i) => <p key={i}>{p}</p>)}</div>
      {result.flags.length ? <p className="clipWarn">Palavra a evitar: {result.flags.join(", ")}</p> : null}
      {result.guard.map((g) => <p key={`${g.type}:${g.text}`} className="clipWarn"><TriangleAlert className="uiGlyph" size={14} aria-hidden="true" /> {g.fix}</p>)}
      <div className="redacaoAIActions">
        {canReplace ? <button type="button" className="ds-button is-primary" onClick={() => apply("substituir")}>Substituir o trecho</button> : null}
        <button type="button" className={`ds-button${canReplace ? "" : " is-primary"}`} onClick={() => apply("inserir")}>{result.action === "continuar" ? "Inserir no fim" : "Inserir no texto"}</button>
        <button type="button" className="studioLink" onClick={() => setResult(null)}>Descartar</button>
      </div>
    </div> : null}
  </aside>;
}

function CalendarDrawer({ open, doc, onClose, onDone }: { open: boolean; doc: StudioDocument; onClose: () => void; onDone: (text: string, calendarItemId: string) => void }) {
  const tomorrow = useMemo(() => { const d = new Date(); d.setDate(d.getDate() + 1); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; }, []);
  const [date, setDate] = useState(tomorrow);
  const [time, setTime] = useState("19:00");
  const [channel, setChannel] = useState<Platform>("instagram");
  const [format, setFormat] = useState<StudioFormat>("imagem");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const already = Boolean(doc.calendar_item_id);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const r = await documentToCalendar(doc.id, { scheduled_at: `${date}T${time}:00-03:00`, channel, format });
      onDone(r.created ? "Post criado no Calendário como rascunho. Abra por lá para anexar a arte e mandar para aprovação."
        : r.updated ? "O post deste texto no Calendário foi atualizado com a versão nova." : "Este texto já virou post e o post já foi aprovado: edite por lá.", r.calendar_item_id);
    } catch (cause) { setError(message(cause, "Não foi possível enviar ao Calendário.")); }
    finally { setBusy(false); }
  }

  return <Drawer open={open} title="Enviar ao Calendário" description={already ? "Este texto já tem um post no Calendário: enviar de novo atualiza o mesmo post (não cria outro)." : "O texto vira a legenda de um post em rascunho, que segue a aprovação de sempre."}
    onClose={() => { if (!busy) onClose(); }}>
    <form className="studioForm" onSubmit={submit}>
      {!already ? <>
        <div className="studioRow">
          <label>Data<input type="date" required value={date} onChange={(e) => setDate(e.target.value)} /></label>
          <label>Horário<input type="time" required value={time} onChange={(e) => setTime(e.target.value)} /></label>
        </div>
        <div className="studioRow">
          <label>Plataforma<select value={channel} onChange={(e) => { const p = e.target.value as Platform; setChannel(p); if (!PLATFORM_FORMATS[p].includes(format)) setFormat(PLATFORM_FORMATS[p][0]); }}>
            {PLATFORM_ORDER.map((p) => <option key={p} value={p}>{PLATFORM_LABEL[p]}</option>)}</select></label>
          <label>Formato<select value={format} onChange={(e) => setFormat(e.target.value as StudioFormat)}>
            {PLATFORM_FORMATS[channel].map((f) => <option key={f} value={f}>{STUDIO_FORMATS[f]}</option>)}</select></label>
        </div>
      </> : null}
      {error ? <p role="alert" className="studioError">{error}</p> : null}
      <div className="studioActions"><button type="button" className="ds-button" disabled={busy} onClick={onClose}>Cancelar</button>
        <button className="ds-button is-primary" disabled={busy}>{busy ? "Enviando…" : already ? "Atualizar o post" : "Criar post"}</button></div>
    </form>
  </Drawer>;
}

/** Redação → Social Media: o texto vira pauta na Matriz de conteúdo ativa (com pilar, semana, dia e formato). */
function SocialDrawer({ open, title, text, onClose, onDone }: { open: boolean; title: string; text: string; onClose: () => void; onDone: (text: string) => void }) {
  const [matrices, setMatrices] = useState<MatrixSummary[] | null>(null);
  const [matrixId, setMatrixId] = useState("");
  const [platform, setPlatform] = useState<Platform>("instagram");
  const [pillar, setPillar] = useState("");
  const [week, setWeek] = useState(1);
  const [weekday, setWeekday] = useState(0);
  const [format, setFormat] = useState<StudioFormat>("imagem");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!open || matrices) return;
    listMatrices().then((r) => {
      setMatrices(r.matrices);
      const first = r.matrices[0];
      if (first) { setMatrixId(first.id); setPlatform(first.platforms[0] || "instagram"); setPillar(first.pillars[0]?.name || ""); setFormat(PLATFORM_FORMATS[first.platforms[0] || "instagram"][0]); }
    }).catch((cause) => { setMatrices([]); setError(message(cause, "Não foi possível ler as matrizes.")); });
  }, [open, matrices]);
  const matrix = matrices?.find((m) => m.id === matrixId) || null;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!matrix) return;
    setBusy(true); setError(null);
    try {
      const input: OpportunityCreate = { platform, pillar, week, weekday, format, title: (title || "Texto da Redação").slice(0, 200),
        hook: null, angle: null, caption_draft: text.slice(0, 4000), rationale: "Enviado pela Redação." } as OpportunityCreate;
      await addOpportunity(matrix.id, input);
      onDone(`Pauta "${input.title}" adicionada à Matriz do Social Media, semana ${week}, ${WEEKDAY_LABEL[weekday].toLowerCase()}.`);
    } catch (cause) { setError(message(cause, "Não foi possível enviar para o Social Media.")); } finally { setBusy(false); }
  }

  return <Drawer open={open} title="Enviar para o Social Media" description="O texto vira uma pauta na Matriz de conteúdo, que segue para o Calendário e a aprovação de sempre."
    onClose={() => { if (!busy) onClose(); }}>
    <form className="studioForm" onSubmit={submit}>
      {matrices === null ? <p className="libHint">Carregando as matrizes…</p> : !matrices.length ? <p className="libHint">Nenhuma matriz ativa. Gere uma matriz no Social Media antes.</p> : <>
        {matrices.length > 1 ? <label>Matriz<select value={matrixId} onChange={(e) => setMatrixId(e.target.value)}>
          {matrices.map((m) => <option key={m.id} value={m.id}>A partir de {m.week_start.split("-").reverse().join("/")} · {m.platforms.map((p) => PLATFORM_LABEL[p]).join(", ")}</option>)}</select></label> : null}
        <div className="studioRow">
          <label>Plataforma<select value={platform} onChange={(e) => { const p = e.target.value as Platform; setPlatform(p); if (!PLATFORM_FORMATS[p].includes(format)) setFormat(PLATFORM_FORMATS[p][0]); }}>
            {(matrix?.platforms || []).map((p) => <option key={p} value={p}>{PLATFORM_LABEL[p]}</option>)}</select></label>
          <label>Formato<select value={format} onChange={(e) => setFormat(e.target.value as StudioFormat)}>
            {PLATFORM_FORMATS[platform].map((f) => <option key={f} value={f}>{STUDIO_FORMATS[f]}</option>)}</select></label>
        </div>
        <div className="studioRow">
          <label>Pilar<select value={pillar} onChange={(e) => setPillar(e.target.value)}>
            {(matrix?.pillars || []).map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}</select></label>
          <label>Semana<select value={week} onChange={(e) => setWeek(Number(e.target.value))}>
            {Array.from({ length: matrixWeeks(matrix) }, (_, i) => i + 1).map((n) => <option key={n} value={n}>Semana {n}</option>)}</select></label>
          <label>Dia<select value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>
            {WEEKDAY_LABEL.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></label>
        </div>
      </>}
      {error ? <p role="alert" className="studioError">{error}</p> : null}
      <div className="studioActions"><button type="button" className="ds-button" disabled={busy} onClick={onClose}>Cancelar</button>
        <button className="ds-button is-primary" disabled={busy || !matrix || !pillar}>{busy ? "Enviando…" : "Criar pauta"}</button></div>
    </form>
  </Drawer>;
}
