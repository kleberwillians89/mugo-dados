import { useContext, useEffect, useState, useSyncExternalStore } from "react";
import { createPortal } from "react-dom";
import { MessageCircleQuestion, Sparkles, X } from "lucide-react";
import { getActiveClientId } from "../../app/activeClient";
import type { AppRoute } from "../../app/routes";
import { ASSIST_SCREENS, MugoIAAssistContext } from "./assist";
import MugoIAChat, { type ChatProps } from "./MugoIAChat";
import { useOpenItem, type OpenItem } from "./openItem";
import "../../styles/mugoverso-ia.css";

const SCREEN_OF_ITEM: Record<OpenItem["type"], AppRoute> = { briefing: "briefing", planejamento: "planning", evento: "production" };

/** Tela + item aberto → a conversa certa. null = a pessoa não usa a Mugô IA nesta tela. */
function useChat(): ChatProps | null {
  const assist = useContext(MugoIAAssistContext);
  const opened = useOpenItem();
  const info = assist ? ASSIST_SCREENS[assist.screen] : undefined;
  if (!assist || !info) return null;
  const item = opened && assist.screen === SCREEN_OF_ITEM[opened.type] ? opened : null;
  return { scope: [getActiveClientId(), assist.screen, item?.type || "", item?.id || ""].join(":"), screen: assist.screen,
    canCreate: assist.canCreate, info, item };
}

// Painel fixo na tela (ao lado do plano/briefing): existindo, o botão do cabeçalho leva até ele em vez de abrir outro.
let inlinePanels = 0;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach((fn) => fn());
const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };
const useHasInline = () => useSyncExternalStore(subscribe, () => inlinePanels > 0);

// No computador, o painel aberto acompanha a pessoa de uma tela para a outra (sempre com a conversa da tela atual).
let following = false;
const wide = () => typeof window.matchMedia === "function" && window.matchMedia("(min-width: 1100px)").matches;

/**
 * Mugô IA em todas as telas: o botão fica no cabeçalho e abre um painel à direita, sem cobrir nem travar a tela. Cada
 * tela e cada item têm a própria conversa: abrir outro item nunca mistura os assuntos.
 */
export default function MugoIAAssist() {
  const chat = useChat();
  const inline = useHasInline();
  const [open, setOpen] = useState(() => following && wide());
  const [focus, setFocus] = useState(false);
  const docked = Boolean(chat) && open && !inline;

  useEffect(() => {
    if (!docked) return undefined;
    document.documentElement.classList.add("is-mia-docked");
    return () => document.documentElement.classList.remove("is-mia-docked");
  }, [docked]);
  if (!chat) return null;

  function close() { following = false; setOpen(false); }
  function show() {
    if (inline) {
      const panel = document.querySelector<HTMLElement>(".miaInline");
      panel?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
      panel?.querySelector<HTMLTextAreaElement>("[data-mia-input]")?.focus({ preventScroll: true });
      return;
    }
    following = true; setFocus(true); setOpen(true);
  }

  const { info, item, scope } = chat;
  return <>
    <button type="button" className="miaAssistButton" onClick={show} data-testid="mia-assist">
      <MessageCircleQuestion size={16} aria-hidden="true" /> {info.button || "Pedir à Mugô IA"}
    </button>
    {docked ? createPortal(<aside className="miaDockPanel" role="dialog" aria-label={`Mugô IA · ${info.label}`}
      onKeyDown={(e) => { if (e.key === "Escape") close(); }}>
      <header className="miaPanelHead">
        <div><h2>Mugô IA · {info.label}</h2><p>{item ? `Falando sobre: ${item.title || info.label}. Usa a última versão salva.`
          : "Lê tudo da marca, pesquisa o mercado e ajuda nesta tela."}</p></div>
        <button type="button" className="miaPanelClose" aria-label="Fechar a Mugô IA" onClick={close}><X size={18} aria-hidden="true" /></button>
      </header>
      <MugoIAChat key={scope} {...chat} autoFocus={focus} />
    </aside>, document.body) : null}
  </>;
}

/** A Mugô IA já aberta ao lado do que a pessoa está fazendo (Planejamento, Evento, Briefing). */
export function MugoIAInline() {
  const chat = useChat();
  const active = Boolean(chat);
  useEffect(() => {
    if (!active) return undefined;
    inlinePanels += 1; notify();
    return () => { inlinePanels -= 1; notify(); };
  }, [active]);
  if (!chat) return null;
  return <aside className="miaInline" aria-label="Mugô IA">
    <div className="miaPanelHead"><span className="miaMark" aria-hidden="true"><Sparkles size={14} /></span>
      <div><h3>Mugô IA</h3><p>{chat.item ? `Sobre: ${chat.item.title || chat.info.label}` : `Ajuda em ${chat.info.label}`}</p></div></div>
    <MugoIAChat key={chat.scope} {...chat} />
  </aside>;
}

