import { useCallback, useContext, useEffect, useRef, useState } from "react";
import { ArrowUp, Copy, MessageCircleQuestion, Plus } from "lucide-react";
import Drawer from "../Drawer";
import { getActiveClientId } from "../../app/activeClient";
import { askMugoIA, getMugoIAForScreen, type MugoIAMessage } from "../../app/studio";
import { openAppRoute, type AppRoute } from "../../app/routes";
import { ASSIST_SCREENS, MugoIAAssistContext } from "./assist";
import { AnswerBody } from "./AnswerBody";
import { useOpenItem, type OpenItem } from "./openItem";
import { liveText } from "./live";
import MugoIAActions from "./MugoIAActions";
import "../../styles/mugoverso-ia.css";

/** "Nova conversa" vale enquanto a página está aberta; sem ela, continua a conversa da tela. */
const fresh = new Map<string, string>();

/**
 * Mugô IA em todas as telas: o botão fica no cabeçalho e abre a conversa sem sair de onde a pessoa está. É a mesma
 * Mugô IA (lê tudo da marca e pesquisa o mercado), com o foco da tela e o item aberto nela (briefing, planejamento).
 * Cada tela e cada item têm a própria conversa: abrir outro item nunca mistura os assuntos.
 */
export default function MugoIAAssist() {
  const assist = useContext(MugoIAAssistContext);
  const opened = useOpenItem();
  const info = assist ? ASSIST_SCREENS[assist.screen] : undefined;
  if (!assist || !info) return null;
  const item = opened && assist.screen === SCREEN_OF_ITEM[opened.type] ? opened : null;
  const scope = [getActiveClientId(), assist.screen, item?.type || "", item?.id || ""].join(":");
  return <AssistButton key={scope} scope={scope} screen={assist.screen} canCreate={assist.canCreate} info={info} item={item} />;
}

const ITEM_SUGGESTIONS = ["O que falta aqui para ficar pronto?", "Revisa isto e sugere melhorias"];
const SCREEN_OF_ITEM: Record<OpenItem["type"], AppRoute> = { briefing: "briefing", planejamento: "planning", evento: "production" };

function AssistButton({ scope, screen, canCreate, info, item }: { scope: string; screen: AppRoute; canCreate: boolean;
  info: { label: string; suggestions: string[]; button?: string }; item: OpenItem | null }) {
  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<MugoIAMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [live, setLive] = useState({ status: "", text: "" });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);
  const [focused, setFocused] = useState(true);
  const input = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const alive = useRef(true);
  const loaded = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => { if (open && messages.length) end.current?.scrollIntoView?.({ block: "end", behavior: "smooth" }); }, [open, messages.length, busy]);
  const itemType = item?.type;
  const itemId = item?.id;

  const load = useCallback(async () => {
    if (loaded.current || fresh.has(scope)) return;
    loaded.current = true;
    setLoading(true);
    try {
      const r = await getMugoIAForScreen(screen, itemType && itemId ? { type: itemType, id: itemId } : null);
      // Quem já perguntou enquanto carregava não perde a pergunta: o histórico entra antes dela.
      if (alive.current) setMessages((now) => [...r.messages, ...now]);
    } catch {
      loaded.current = false;
      if (alive.current) setError("Não consegui carregar a conversa anterior. Você pode perguntar mesmo assim.");
    } finally { if (alive.current) setLoading(false); }
  }, [scope, screen, itemType, itemId]);

  function show() { setOpen(true); void load(); }
  function restart() {
    fresh.set(scope, crypto.randomUUID());
    setMessages([]); setError(null); input.current?.focus();
  }

  async function send(question = text) {
    const q = question.trim();
    if (!q || busy || loading) return;
    const mine: MugoIAMessage = { id: null, role: "user", content: q };
    setBusy(true); setError(null); setText(""); setLive({ status: "", text: "" });
    setMessages((m) => [...m, mine]);
    try {
      const res = await askMugoIA(q, screen, { conversationId: fresh.get(scope), item: itemType && itemId ? { type: itemType, id: itemId } : null },
        (event) => { if (alive.current) setLive((now) => liveText(now, event)); });
      if (!alive.current) return;
      setFocused(!itemId || Boolean(res.item));
      setMessages((m) => [...m, { id: res.id, role: "assistant", content: res.answer, meta: { sources: res.sources, acao: res.acao, acoes: res.acoes, revisao: res.revisao } }]);
    } catch (cause) {
      if (!alive.current) return;
      setMessages((m) => m.filter((x) => x !== mine)); setText((now) => now || q);
      setError(cause instanceof Error && cause.message ? cause.message : "A Mugô IA não respondeu agora. Tente de novo.");
    } finally { if (alive.current) { setBusy(false); input.current?.focus(); } }
  }

  async function copy(key: string, value: string) {
    try { await navigator.clipboard.writeText(value); setCopied(key); window.setTimeout(() => setCopied(null), 1800); } catch { /* sem permissão */ }
  }

  return <>
    <button type="button" className="miaAssistButton" onClick={show} data-testid="mia-assist">
      <MessageCircleQuestion size={16} aria-hidden="true" /> {info.button || "Pedir à Mugô IA"}
    </button>
    <Drawer open={open} onClose={() => setOpen(false)} width="lg" title={`Mugô IA · ${info.label}`}
      description={item ? `Falando sobre: ${item.title || info.label}. Usa a última versão salva.`
        : "Lê tudo da marca, pesquisa o mercado e ajuda nesta tela. O que ela criar vira rascunho para vocês revisarem."}
      footer={<form className="miaAssistForm" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <textarea ref={input} value={text} rows={2} placeholder={item ? "Pergunte sobre o que está aberto…" : "Pergunte ou peça algo…"} aria-label="Pergunta para a Mugô IA"
          onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }} />
        <button type="submit" className="miaSend" disabled={busy || loading || !text.trim()} aria-label="Enviar"><ArrowUp size={16} aria-hidden="true" /></button>
      </form>}>
      <div className="mia miaAssist">
        {loading ? <p className="miaHint" role="status">Abrindo a conversa…</p> : null}
        {!loading && !messages.length ? <div className="miaStarters">
          {[...(item ? ITEM_SUGGESTIONS : []), ...info.suggestions].map((s) => <button key={s} type="button" disabled={busy} onClick={() => void send(s)}>{s}</button>)}
        </div> : null}
        {messages.map((m, i) => m.role === "user"
          ? <div key={`u${i}`} className="miaUser"><p>{m.content}</p></div>
          : <article key={m.id || `a${i}`} className="miaBot"><div className="miaBotBody">
            <AnswerBody text={m.content} />
            <MugoIAActions messageId={m.id} meta={m.meta} canCreate={canCreate}
              onMeta={(meta) => setMessages((list) => list.map((x) => (x === m ? { ...x, meta } : x)))} />
            <div className="miaAssistTools">
              <button type="button" className="miaGhost" onClick={() => void copy(`a${i}`, m.content)}>
                <Copy size={14} aria-hidden="true" /> {copied === `a${i}` ? "Copiado" : "Copiar texto"}</button>
              {m.meta?.sources?.length ? <small>Com base em: {m.meta.sources.join(", ")}</small> : null}
            </div>
          </div></article>)}
        {busy && live.text ? <article className="miaBot" aria-busy="true"><div className="miaBotBody"><AnswerBody text={live.text} /></div></article> : null}
        {busy ? <p className="miaHint" role="status">{live.text ? "Escrevendo…" : live.status || "A Mugô IA está lendo a marca e o mercado…"}</p> : null}
        {!focused ? <p className="miaHint">Respondi só com os dados da marca: não consegui abrir este item.</p> : null}
        {error ? <p role="alert" className="studioError">{error}</p> : null}
        {messages.length && !busy ? <div className="miaAssistTools">
          <button type="button" className="miaGhost" onClick={restart}><Plus size={14} aria-hidden="true" /> Nova conversa</button>
          <button type="button" className="miaGhost miaAssistContinue" onClick={() => openAppRoute("mugo_ia")}>Abrir na Mugô IA</button>
        </div> : null}
        <div ref={end} />
      </div>
    </Drawer>
  </>;
}
