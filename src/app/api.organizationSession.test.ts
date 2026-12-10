// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
const fixture=vi.hoisted(()=>({getSession:vi.fn(),local:false}));
vi.mock("./supabase",()=>({supabase:{auth:{getSession:fixture.getSession}},isLocalAuthEnabled:()=>fixture.local,getSupabaseBootstrapError:()=>null}));
vi.mock("./activeClient",()=>({getActiveClientId:()=>"operational-company",getActiveClientConfigurationWarning:()=>null}));
import { readOrganizationSession, patchOrganizationSession } from "./api";
afterEach(()=>{vi.unstubAllGlobals();vi.resetAllMocks();fixture.local=false;});
describe("organization session isolation",()=>{
  it("uses the current verified session and never inherits a company header",async()=>{
    fixture.getSession.mockResolvedValue({data:{session:{user:{id:"actor"},access_token:"fixture-token"}},error:null});
    const fetchMock=vi.fn(async()=>new Response(JSON.stringify({ok:true}),{status:200}));
    vi.stubGlobal("fetch",fetchMock);
    await readOrganizationSession("actor","/mine");
    await patchOrganizationSession("actor","/org/members/member",{status:"inactive"});
    for(const [,options] of fetchMock.mock.calls as unknown as [string,RequestInit][]){
      const headers=new Headers(options.headers);
      expect(headers.get("Authorization")).toBe("Bearer fixture-token");
      expect(headers.get("X-Client-Id")).toBeNull();
      expect(options.cache).toBe("no-store");
    }
  });
  it("refuses a changed session or local authentication before making requests",async()=>{
    fixture.getSession.mockResolvedValue({data:{session:{user:{id:"other"},access_token:"fixture-token"}},error:null});
    const fetchMock=vi.fn();vi.stubGlobal("fetch",fetchMock);
    await expect(readOrganizationSession("actor","/mine")).rejects.toThrow();
    fixture.local=true;
    await expect(patchOrganizationSession("other","/org/members/member",{})).rejects.toThrow();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
