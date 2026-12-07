// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
const getSession = vi.hoisted(() => vi.fn());
vi.mock("./supabase", () => ({ isLocalAuthEnabled: () => false, getSupabaseBootstrapError: () => null, supabase: {auth:{getSession}} }));
vi.mock("./activeClient", () => ({ getActiveClientId: () => "tenant-a", getActiveClientName: () => "Empresa", getActiveClientConfigurationWarning: () => null }));
import { readDashboardModelPage, setApiAccessToken } from "./api";
const range={start:"2026-11-01",end:"2026-11-30"};
afterEach(() => {vi.unstubAllGlobals();getSession.mockReset();setApiAccessToken(undefined);});
it("página usa sessão da identidade esperada, sem token genérico em cache", async () => {
  setApiAccessToken("fixture-stale");
  getSession.mockResolvedValue({data:{session:{user:{id:"user-a"},access_token:"fixture-current"}},error:null});
  const fetcher=vi.fn(async()=>new Response(JSON.stringify({rows:[{client_id:"tenant-a"}]})));
  vi.stubGlobal("fetch",fetcher);
  expect(await readDashboardModelPage("tenant-a","user-a","daily",range,1000,1000)).toEqual([{client_id:"tenant-a"}]);
  const [url,init]=fetcher.mock.calls[0] as unknown as [string,RequestInit];
  expect(url).toContain("/api/clients/tenant-a/dashboard/read-model/daily?start=2026-11-01&end=2026-11-30&offset=1000&limit=1000");
  expect(new Headers(init.headers).get("Authorization")).toBe("Bearer fixture-current");
  expect(init.cache).toBe("no-store");
  await expect(readDashboardModelPage("tenant-a","other-user","daily",range,0,1000)).rejects.toThrow("Sessão alterada");
  expect(fetcher).toHaveBeenCalledTimes(1);
});
it("descarta linha de outro tenant", async () => {
  getSession.mockResolvedValue({data:{session:{user:{id:"user-a"},access_token:"fixture-current"}},error:null});
  vi.stubGlobal("fetch",vi.fn(async()=>new Response(JSON.stringify({rows:[{client_id:"foreign"}]}))));
  await expect(readDashboardModelPage("tenant-a","user-a","daily",range,0,1000)).rejects.toThrow("Resposta inválida");
});
