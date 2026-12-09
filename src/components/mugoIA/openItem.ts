import { useEffect, useSyncExternalStore } from "react";
import type { MugoIAItem } from "../../app/studio";

/** O que a pessoa tem aberto na tela (briefing, planejamento, evento). A página avisa; a Mugô IA do cabeçalho lê. */
export type OpenItem = MugoIAItem & { title: string };

let current: OpenItem | null = null;
const listeners = new Set<() => void>();
function set(next: OpenItem | null) { current = next; listeners.forEach((fn) => fn()); }
const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };

export function useOpenItem(): OpenItem | null { return useSyncExternalStore(subscribe, () => current); }

/** Chame na página com o item aberto (ou null). Sai da tela ou fecha o item: a Mugô IA volta ao contexto só da tela. */
export function usePublishOpenItem(type: OpenItem["type"], id?: string | null, title?: string | null) {
  useEffect(() => {
    if (!id) return undefined;
    const mine: OpenItem = { type, id, title: title || "" };
    set(mine);
    return () => { if (current === mine) set(null); };
  }, [type, id, title]);
}
