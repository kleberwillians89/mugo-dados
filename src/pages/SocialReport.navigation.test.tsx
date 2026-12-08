// @vitest-environment jsdom
import {act} from "react";
import {createRoot} from "react-dom/client";
import {expect,it,vi} from "vitest";
const api=vi.hoisted(()=>({getSocialReport:vi.fn(async()=>({built:false})),getMonthlyReport:vi.fn(async()=>({exists:false,status:null}))}));
vi.mock("../app/activeClient",()=>({getActiveClientId:()=>"tenant",getActiveClientName:()=>"Empresa"}));
vi.mock("../app/socialReport",()=>({...api,lastMonth:()=>"2026-11"}));
vi.mock("../app/monthlyReport",()=>api);
vi.mock("../components/Shell",()=>({default:({children}: {children:React.ReactNode})=><>{children}</>}));
vi.mock("../components/data/PageHeader",()=>({default:({title,controls}:{title:string;controls:React.ReactNode})=><header><h1>{title}</h1>{controls}</header>}));
vi.mock("../components/data/PageSkeleton",()=>({default:()=>null}));
vi.mock("../components/intelligence/StrategicReport",()=>({default:({canEdit}:{canEdit:boolean})=><div>Estratégico {canEdit?"editor":"leitor"}</div>}));
import SocialReport from "./SocialReport";
globalThis.IS_REACT_ACT_ENVIRONMENT=true;
it("abre diretamente o estratégico sem buscar o legado; permite alternar sem mudar permissões",async()=>{
 const host=document.createElement("div");document.body.append(host);const root=createRoot(host);
 try{
  await act(async()=>root.render(<SocialReport canEditReport={false}/>));
  expect(host.textContent).toContain("Estratégico leitor");
  expect(api.getSocialReport).not.toHaveBeenCalled();
  const button=(label:string)=>[...host.querySelectorAll("button")].find(b=>b.textContent===label)!;
  await act(async()=>button("Relatório social anterior").click());
  expect(host.querySelector("h1")?.textContent).toBe("Relatório social");
  expect(api.getSocialReport).toHaveBeenCalledWith("2026-11");
  await act(async()=>button("Relatório estratégico").click());
  expect(host.textContent).toContain("Estratégico leitor");
 }finally{await act(async()=>root.unmount());host.remove();}
});

it("modo independente não disponibiliza nem carrega relatórios legados",async()=>{
 api.getSocialReport.mockClear();api.getMonthlyReport.mockClear();
 const host=document.createElement("div");document.body.append(host);const root=createRoot(host);
 try{
  await act(async()=>root.render(<SocialReport restricted canEditReport={true}/>));
  expect(host.textContent).toContain("Estratégico editor");
  expect(host.textContent).not.toContain("Relatório social anterior");
  expect(api.getSocialReport).not.toHaveBeenCalled();
  expect(api.getMonthlyReport).not.toHaveBeenCalled();
 }finally{await act(async()=>root.unmount());host.remove();}
});
