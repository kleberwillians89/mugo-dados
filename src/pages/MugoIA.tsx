import { useEffect, useRef, useState } from "react";
import { ArrowUp, BookmarkPlus, Check, CornerDownRight, Paperclip, Plus, Sparkles, X } from "lucide-react";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import { addKnowledgeFacts, askMugoIA, clearMugoIA, downloadMugoIAAttachment, getMugoIA, listMugoIAConversations, uploadMugoIAAttachment, type MugoIAConversation, type MugoIAMessage } from "../app/studio";
import Shell from "../components/Shell";
import { liveText } from "../components/mugoIA/live";
import MugoIAActions from "../components/mugoIA/MugoIAActions";
import "../styles/studio.css";
import "../styles/mugoverso-ia.css";

const TEAM_SUGGESTIONS = [
  "Cria um e-mail marketing para a próxima data comercial, com base no que os concorrentes estão fazendo",
  "Monta uma campanha de vendas na Meta com R$ 50 por dia por 14 dias",
  "Faz o briefing da próxima campanha da marca",
  "Como está a saúde da marca e o que o público anda falando?",
  "O que os concorrentes fizeram nas últimas semanas?",
  "Quais produtos mais vendem e como usar isso no conteúdo?",
  "Resumo do mês: vendas, mídia, metas e o que fazer agora",
  "Quais alertas e tarefas abertas pedem atenção?",
  "O que falta conectar ou enviar para a IA conhecer melhor a marca?",
];
const CLIENT_SUGGESTIONS = [
  "Como está a saúde da minha marca?",
  "O que o público anda falando da gente?",
  "O que saiu na imprensa sobre a marca e os concorrentes?",
  "Quais são os próximos posts do calendário?",
  "Resumo do mês: vendas, mídia e metas",
];
const READS = ["Métricas", "Material enviado", "Saúde da marca", "Voz do público", "Concorrentes", "Clipping", "Produtos", "Calendário", "Mídia", "Metas", "Pesquisa de mercado na web"];

/** Rótulos das lacunas que vêm do backend (fonte sem dado ou fora do ar). */
const GAP_LABEL: Record<string, string> = {
  perfil_da_marca_vazio: "perfil da marca", contexto_do_negocio_vazio: "contexto do negócio", sem_kpis_no_periodo: "indicadores do período",
  sem_historico_de_posts: "histórico de posts", sem_metas_no_mes: "metas do mês", saude_da_marca: "saúde da marca",
  voz_do_publico: "voz do público", concorrentes: "concorrentes", produtos_mais_vendidos: "produtos vendidos", clipping: "clipping",
  proximos_posts: "calendário", alertas: "alertas", briefings: "briefings", tarefas: "tarefas", pacote: "dados da marca",
};
const gapLabel = (gap: string) => GAP_LABEL[gap] || gap.replace(/_/g, " ");
export { AnswerBody } from "../components/mugoIA/AnswerBody";
import { AnswerBody } from "../components/mugoIA/AnswerBody";

const MAX_ATTACHMENT_MB = 100;
const INLINE_ATTACHMENT_BYTES = 20 * 1024 * 1024;
const MAX_ATTACHMENT_BYTES = MAX_ATTACHMENT_MB * 1024 * 1024;
const ATTACHMENT_LABEL = "Analise os anexos enviados.";

function encodeAttachment(file: File): Promise<{ name: string; data: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error(`Não foi possível ler ${file.name}.`));
    reader.onload = () => resolve({ name: file.name, data: String(reader.result).split(",", 2)[1] });
    reader.readAsDataURL(file);
  });
}

export default function MugoIA({ canManage, isAgency }: { canManage: boolean; isAgency: boolean }) {
  const company = getActiveClientName() || "empresa";
  const [messages, setMessages] = useState<MugoIAMessage[] | null>(null);
  const [conversations, setConversations] = useState<MugoIAConversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [conversationOffset, setConversationOffset] = useState(0);
  const [moreConversations, setMoreConversations] = useState(false);
  const [moreMessages, setMoreMessages] = useState(false);
  const [loading, setLoading] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [live, setLive] = useState({ status: "", text: "" });
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<Record<string, boolean>>({});
  const [confirmClear, setConfirmClear] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const suggestions = isAgency ? TEAM_SUGGESTIONS : CLIENT_SUGGESTIONS;

  useEffect(() => {
    let active = true;
    async function initialize() {
      try {
        const page = await listMugoIAConversations();
        if (!active) return;
        setConversations(page.conversations);
        setConversationOffset(page.conversations.length);
        setMoreConversations(page.has_more);
        const first = page.conversations[0];
        if (first) {
          const result = await getMugoIA(first.id);
          if (!active) return;
          setConversationId(first.id);
          setMessages(result.messages);
          setMoreMessages(result.has_more);
        } else {
          setMessages([]);
        }
      } catch (cause) {
        if (active) {
          setMessages([]);
          setError(cause instanceof Error ? cause.message : "Não foi possível carregar suas conversas.");
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void initialize();
    return () => { active = false; };
  }, []);
  const lastMessage = messages?.at(-1);
  const lastContent = lastMessage?.content;
  const lastId = lastMessage?.id;
  useEffect(() => { end.current?.scrollIntoView?.({ block: "end", behavior: "smooth" }); }, [conversationId, lastContent, lastId, busy]);
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);

  function resetDraft(id: string | null, history: MugoIAMessage[], hasMore = false) {
    setConversationId(id);
    setMessages(history);
    setMoreMessages(hasMore);
    setText("");
    setFiles([]);
    setSaved({});
    setConfirmClear(false);
  }

  async function openConversation(id: string | null) {
    if (busy || loading) return;
    setError(null);
    if (!id) {
      resetDraft(null, []);
      input.current?.focus();
      return;
    }
    setLoading(true);
    try {
      const result = await getMugoIA(id);
      resetDraft(id, result.messages, result.has_more);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível abrir esta conversa.");
    } finally { setLoading(false); }
  }

  async function loadEarlier() {
    if (!conversationId || !messages) return;
    setLoading(true);
    setError(null);
    try {
      const result = await getMugoIA(conversationId, messages.length);
      const ids = new Set(messages.map((message) => message.id));
      setMessages([...result.messages.filter((message) => !ids.has(message.id)), ...messages]);
      setMoreMessages(result.has_more);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível carregar as mensagens anteriores.");
    } finally { setLoading(false); }
  }

  async function loadMoreConversations() {
    setLoading(true);
    setError(null);
    try {
      const page = await listMugoIAConversations(conversationOffset);
      setConversations((current) => [...current, ...page.conversations.filter((item) => !current.some(({ id }) => id === item.id))]);
      setConversationOffset((offset) => offset + page.conversations.length);
      setMoreConversations(page.has_more);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível carregar mais conversas.");
    } finally { setLoading(false); }
  }

  function addFiles(selected: File[]) {
    const next = [...files, ...selected];
    if (next.some((file) => !/\.(pdf|png|jpe?g)$/i.test(file.name) || !file.size || file.name.length > 255)) {
      setError("Selecione arquivos PDF, PNG ou JPG válidos.");
      return;
    }
    if (next.length > 3 || next.reduce((size, file) => size + file.size, 0) > MAX_ATTACHMENT_BYTES) {
      setError(`Envie até 3 anexos, com até ${MAX_ATTACHMENT_MB} MB no total por mensagem.`);
      return;
    }
    setFiles(next);
    setError(null);
  }

  async function send(question = text) {
    const q = question.trim();
    if ((!q && !files.length) || busy || loading) return;
    const clientId = getActiveClientId();
    const id = conversationId || crypto.randomUUID();
    const displayed = q || ATTACHMENT_LABEL;
    const names = files.map((file) => file.name);
    setBusy(true); setError(null); setLive({ status: "", text: "" });
    setMessages((m) => [...(m || []), { id: null, role: "user", content: displayed, meta: { attachments: names } }]);
    setText("");
    setFiles([]);
    try {
      const large = files.reduce((size, file) => size + file.size, 0) > INLINE_ATTACHMENT_BYTES;
      const attachments = [];
      setUploading(large);
      for (const file of files) {
        if (getActiveClientId() !== clientId) throw new Error("A empresa mudou antes de enviar a mensagem.");
        attachments.push(await (large ? uploadMugoIAAttachment(file) : encodeAttachment(file)));
      }
      setUploading(false);
      if (getActiveClientId() !== clientId) throw new Error("A empresa mudou antes de enviar a mensagem.");
      const res = await askMugoIA(q, undefined, { conversationId: id, attachments }, (event) => setLive((now) => liveText(now, event)));
      setConversationId(id);
      const existing = conversations.find((conversation) => conversation.id === id);
      if (!existing) setConversationOffset((offset) => offset + 1);
      setConversations((current) => [{ id, title: existing?.title || displayed.replace(/\s+/g, " ").slice(0, 80),
        updated_at: new Date().toISOString() }, ...current.filter((item) => item.id !== id)]);
      setMessages((m) => [...(m || []).slice(0, -1),
        { id: res.user_message_id || null, role: "user", content: displayed, meta: { attachments: names } },
        { id: res.id, role: "assistant", content: res.answer,
        meta: { on_topic: res.on_topic, sources: res.sources, new_facts: res.new_facts, follow_ups: res.follow_ups, coverage: res.coverage, web_sources: res.web_sources, web_status: res.web_status, acao: res.acao, acoes: res.acoes, revisao: res.revisao } }]);
    } catch (cause) {
      setMessages((m) => (m || []).slice(0, -1));
      setText(q);
      setFiles(files);
      setError(cause instanceof Error && cause.message ? cause.message : "A Mugô IA não respondeu agora. Tente de novo.");
    } finally { setUploading(false); setBusy(false); input.current?.focus(); }
  }

  async function download(messageId: string, index: number, name: string) {
    setError(null);
    try {
      const blob = await downloadMugoIAAttachment(messageId, index);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = name;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível baixar o anexo.");
    }
  }

  async function keep(key: string, facts: string[]) {
    setError(null);
    try { await addKnowledgeFacts(facts); setSaved((s) => ({ ...s, [key]: true })); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Não foi possível guardar."); }
  }

  async function clear() {
    if (!conversationId || busy || loading) return;
    setLoading(true);
    setError(null);
    try {
      await clearMugoIA(conversationId);
      setConversations((current) => current.filter(({ id }) => id !== conversationId));
      setConversationOffset((offset) => Math.max(0, offset - 1));
      resetDraft(null, []);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Não foi possível apagar a conversa.");
    } finally { setLoading(false); }
  }

  const lastAnswer = [...(messages || [])].reverse().find((m) => m.role === "assistant");
  const empty = messages !== null && !messages.length;

  return <Shell title="Mugô IA" variant="editorial" themeClass="miaShell"><div className="mia">
    <header className="miaTop">
      <div className="miaBrand">
        <span className="miaMark" aria-hidden="true"><Sparkles size={16} /></span>
        <div><h1>Mugô IA</h1><small>{company} · lê tudo da marca, pesquisa o mercado e cria e-mail, campanha e briefing</small></div>
      </div>
      <button type="button" className="miaGhost" disabled={loading || busy} onClick={() => void openConversation(null)}>
        <Plus size={15} aria-hidden="true" /> Nova conversa
      </button>
    </header>

    {conversations.length ? <nav className="miaHistory miaColumn" aria-label="Histórico da Mugô IA">
      <select aria-label="Conversas salvas" value={conversationId || ""} disabled={loading || busy}
        onChange={(e) => void openConversation(e.target.value || null)}>
        <option value="">Nova conversa</option>
        {conversations.map(({ id, title }) => <option key={id} value={id}>{title || "Conversa sem título"}</option>)}
      </select>
      {moreConversations ? <button type="button" className="miaGhost" disabled={loading || busy}
        onClick={() => void loadMoreConversations()}>Mais conversas</button> : null}
      {conversationId ? (confirmClear
        ? <div className="miaConfirm"><span>Apagar esta conversa?</span>
          <button type="button" className="miaGhost is-danger" disabled={loading || busy} onClick={() => void clear()}>Apagar</button>
          <button type="button" className="miaGhost" onClick={() => setConfirmClear(false)}>Cancelar</button></div>
        : <button type="button" className="miaGhost" disabled={loading || busy} onClick={() => setConfirmClear(true)}>Apagar conversa</button>) : null}
    </nav> : null}

    <div className="miaScroll" aria-live="polite">
      <div className="miaColumn">
        {messages === null ? <div className="miaLoading" role="status"><span className="miaDots"><i /><i /><i /></span></div> : null}

        {moreMessages ? <button type="button" className="miaGhost miaEarlier" disabled={loading || busy}
          onClick={() => void loadEarlier()}>Carregar mensagens anteriores</button> : null}

        {empty ? <section className="miaHero">
          <span className="miaMark is-big" aria-hidden="true"><Sparkles size={26} /></span>
          <h2>Como posso ajudar?</h2>
          <p>Pergunte sobre a {company}, envie um arquivo ou comece outro assunto.</p>
          <ul className="miaReads" aria-label="O que a Mugô IA lê">{READS.map((r) => <li key={r}>{r}</li>)}</ul>
          <div className="miaStarters">
            {suggestions.map((s) => <button key={s} type="button" disabled={busy || loading} onClick={() => void send(s)}>{s}</button>)}
          </div>
        </section> : null}

        {(messages || []).map((m, i) => {
          const key = m.id || `local-${i}`;
          const messageId = m.id;
          if (m.role === "user") return <div key={key} className="miaUser">
            {m.meta?.attachments?.length ? <ul className="miaAttachments" aria-label="Anexos enviados">
              {m.meta.attachments.map((name, index) => <li key={`${index}-${name}`}><Paperclip size={14} aria-hidden="true" />
                {messageId ? <button className="miaDownload" type="button" onClick={() => void download(messageId, index, name)}>{name}</button> : name}
              </li>)}
            </ul> : null}
            <p>{m.content}</p>
          </div>;
          const facts = m.meta?.new_facts || [];
          const isLast = m === lastAnswer;
          return <article key={key} className={`miaBot${m.meta?.on_topic === false ? " is-offtopic" : ""}`}>
            <span className="miaMark" aria-hidden="true"><Sparkles size={14} /></span>
            <div className="miaBotBody">
              <small className="miaName">Mugô IA</small>
              <AnswerBody text={m.content} />
              <MugoIAActions messageId={m.id} meta={m.meta} canCreate={canManage}
                onMeta={(meta) => setMessages((list) => (list || []).map((x) => (x === m ? { ...x, meta } : x)))} />
              {m.meta?.sources?.length || (isLast && m.meta?.coverage?.gaps?.length) ? <div className="miaMeta">
                {m.meta?.sources?.length ? <div className="miaChips"><span className="miaChipsLabel">Com base em</span>
                  {m.meta.sources.map((s) => <span key={s} className="miaChip">{s}</span>)}</div> : null}
                {isLast && m.meta?.coverage?.gaps?.length ? <div className="miaChips is-gap"><span className="miaChipsLabel">Sem dado agora</span>
                  {m.meta.coverage.gaps.map((g) => <span key={g} className="miaChip">{gapLabel(g)}</span>)}</div> : null}
              </div> : null}
              {m.meta?.web_sources?.length ? <div className="miaMeta">
                <div className="miaChips"><span className="miaChipsLabel">Fontes públicas consultadas</span></div>
                <ul className="miaWebSources">{m.meta.web_sources.map((s) => <li key={s.url}>
                  <a href={s.url} target="_blank" rel="noopener noreferrer">{s.title}</a>
                  <small>Pesquisa: {s.researched_at.slice(0, 10)}</small>
                </li>)}</ul>
              </div> : null}
              {m.meta?.web_status && !["not_needed", "ok"].includes(m.meta.web_status) && isLast ?
                <p className="miaHint">Pesquisa web indisponível ou sem fontes verificáveis neste momento.</p> : null}
              {facts.length && canManage ? <div className="miaFact">
                <div><b>Fato novo sobre a marca</b><ul>{facts.map((f) => <li key={f}>{f}</li>)}</ul></div>
                {saved[key]
                  ? <span className="miaSaved"><Check size={14} aria-hidden="true" /> Guardado na memória da marca</span>
                  : <button type="button" className="miaGhost" onClick={() => void keep(key, facts)}><BookmarkPlus size={15} aria-hidden="true" /> Guardar na memória da marca</button>}
              </div> : null}
              {isLast && m.meta?.follow_ups?.length && !busy ? <div className="miaFollow">
                {m.meta.follow_ups.map((f) => <button key={f} type="button" onClick={() => void send(f)}><CornerDownRight size={14} aria-hidden="true" /><span>{f}</span></button>)}
              </div> : null}
            </div>
          </article>;
        })}

        {busy ? <article className="miaBot is-thinking" role="status">
          <span className="miaMark" aria-hidden="true"><Sparkles size={14} /></span>
          <div className="miaBotBody"><small className="miaName">Mugô IA</small>
            {live.text ? <AnswerBody text={live.text} /> : null}
            <p className="miaThinking"><span className="miaDots"><i /><i /><i /></span> {uploading ? "Enviando anexos…" : live.text ? "Escrevendo…" : live.status || `Lendo tudo da ${company} e pensando…`}</p></div>
        </article> : null}
        <div ref={end} />
      </div>
    </div>

    <footer className="miaDock">
      <div className="miaColumn">
        {error ? <p role="alert" className="miaError">{error}</p> : null}
        {files.length ? <ul className="miaAttachments miaPending" aria-label="Anexos selecionados">
          {files.map((file, index) => <li key={`${index}-${file.name}`}>{file.name}
            <button type="button" aria-label={`Remover ${file.name}`} disabled={busy || loading}
              onClick={() => setFiles((current) => current.filter((_, position) => position !== index))}><X size={14} aria-hidden="true" /></button>
          </li>)}
        </ul> : null}
        <form className="miaComposer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
          <input ref={fileInput} type="file" accept=".pdf,.jpg,.jpeg,.png" multiple hidden
            onChange={(e) => { addFiles(Array.from(e.target.files || [])); e.target.value = ""; }} />
          <button type="button" className="miaAttach" aria-describedby="mia-attachment-formats" aria-label="Anexar PDF ou imagem" title="Anexar PDF ou imagem"
            disabled={busy || loading} onClick={() => fileInput.current?.click()}><Paperclip size={18} aria-hidden="true" /></button>
          <textarea ref={input} rows={1} value={text} placeholder="Escreva uma mensagem…"
            disabled={busy || loading}
            aria-label="Pergunta para a Mugô IA" onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void send(); } }} />
          <button type="submit" className="miaSend" aria-label="Perguntar" disabled={busy || loading || (!text.trim() && !files.length)}><ArrowUp size={18} aria-hidden="true" /></button>
        </form>
        <small id="mia-attachment-formats" className="miaHint miaAttachmentHint">
          PDF, PNG e JPG · até 3 arquivos · {MAX_ATTACHMENT_MB} MB no total
        </small>
        <small className="miaHint">Enter envia · Shift + Enter quebra a linha · sua conversa é só sua</small>
      </div>
    </footer>
  </div></Shell>;
}
