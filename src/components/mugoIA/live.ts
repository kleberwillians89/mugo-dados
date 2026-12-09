import type { MugoIALive } from "../../app/studio";

/** Junta os avisos da resposta ao vivo no que a tela mostra. */
export function liveText(now: { status: string; text: string }, event: MugoIALive) {
  if (event.type === "status") return { ...now, status: event.text };
  if (event.type === "delta") return { ...now, text: now.text + event.text };
  return { ...now, text: "" };
}
