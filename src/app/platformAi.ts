import { http } from "./api";

/** Interruptor geral da IA do MUGOVERSO (vale para todas as empresas). */
export type PlatformAiSwitch = { enabled: boolean; updated_at: string | null; message: string | null };

export const getPlatformAi = () => http<PlatformAiSwitch>("/api/platform/ai");
export const setPlatformAi = (enabled: boolean) =>
  http<PlatformAiSwitch>("/api/platform/ai", { method: "PUT", body: JSON.stringify({ enabled }) });
