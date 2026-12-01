import { http } from "./api";

/** Interruptores da IA do MUGOVERSO: geral (chave mestra) e por empresa. */
export type PlatformAiSwitch = { enabled: boolean; updated_at: string | null; message: string | null };
export type ClientAiSwitch = { client_id: string; name: string; status?: string | null; enabled: boolean };

export const getPlatformAi = () => http<PlatformAiSwitch>("/api/platform/ai");
export const setPlatformAi = (enabled: boolean) =>
  http<PlatformAiSwitch>("/api/platform/ai", { method: "PUT", body: JSON.stringify({ enabled }) });
export const getClientsAi = () => http<PlatformAiSwitch & { clients: ClientAiSwitch[] }>("/api/platform/ai/clients");
export const setClientAi = (clientId: string, enabled: boolean) =>
  http<PlatformAiSwitch & { client_id: string; client_enabled: boolean }>(
    `/api/platform/ai/clients/${encodeURIComponent(clientId)}`, { method: "PUT", body: JSON.stringify({ enabled }) });
