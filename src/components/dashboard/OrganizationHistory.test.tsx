// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,it,expect,vi} from "vitest";
import OrganizationHistory,{precedingMonths} from "./OrganizationHistory";
import {readFinance,type FinanceMonth} from "../../app/organizationFinance";
import {readOrganizationExecutive} from "../../app/organizations";
vi.mock("../../app/organizationFinance",()=>({readFinance:vi.fn()}));
vi.mock("../../app/organizations",()=>({readOrganizationExecutive:vi.fn()}));
(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
const current={management_model:"agency",portfolio_direct_cost_cents:100000,portfolio_media_spend_cents:200000,external_revenue_cents:150000,external_contribution_cents:50000} as FinanceMonth["calculated"];
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.resetAllMocks();});
it("handles year boundary and supported start date",()=>{expect(precedingMonths("2027-02",3)).toEqual(["2026-12","2027-01","2027-02"]);expect(precedingMonths("2000-01")).toEqual(["2000-01"]);});
it("does not interpolate missing months or mix management models",async()=>{
 vi.mocked(readFinance).mockImplementation(async(_u,_o,m)=>({version:m==="2026-10-01"||m==="2026-11-01"?1:0,calculated:{...current,management_model:m==="2026-11-01"?"network":"agency"}} as FinanceMonth));
 await act(async()=>root.render(<OrganizationHistory org="org" userId="u" month="2026-12" demo={false} agency={true} current={current} onClose={()=>{}}/>));
 expect(readFinance).toHaveBeenCalledTimes(5);expect(readOrganizationExecutive).not.toHaveBeenCalled();
 expect(host.querySelectorAll("svg circle")).toHaveLength(2);
 // Four gridlines, no segment joining points across a missing month.
 expect(host.querySelectorAll("svg line")).toHaveLength(4);
 expect([...host.querySelectorAll(".orgHistoryValues strong")].filter(e=>e.textContent==="—")).toHaveLength(4);
});
it("loads demonstration history without a real finance request",async()=>{
 vi.mocked(readOrganizationExecutive).mockResolvedValue({demo_finance:{...current,management_model:"network"}} as Awaited<ReturnType<typeof readOrganizationExecutive>>);
 await act(async()=>root.render(<OrganizationHistory org="demo" userId="u" month="2026-12" demo agency={false} current={{...current,management_model:"network"}} onClose={()=>{}}/>));
 expect(readOrganizationExecutive).toHaveBeenCalledTimes(5);expect(readFinance).not.toHaveBeenCalled();
 expect(host.querySelectorAll("svg circle")).toHaveLength(6);
 expect(host.textContent).toContain("não representa histórico real");
 expect(host.textContent).not.toContain("Receita própria");
});

it("renders three inline charts from one authorized series and opens detail without another fetch",async()=>{
 vi.mocked(readOrganizationExecutive).mockResolvedValue({demo_finance:{...current,management_model:"network",companies:[{team_cost_cents:80000,other_direct_cost_cents:20000}]}} as unknown as Awaited<ReturnType<typeof readOrganizationExecutive>>);
 await act(async()=>root.render(<OrganizationHistory org="demo" userId="u" month="2026-12" demo agency={false} current={{...current,management_model:"network"}} inline onClose={()=>{}}/>));
 expect(host.querySelectorAll(".orgHistoryMini")).toHaveLength(3);
 expect(readOrganizationExecutive).toHaveBeenCalledTimes(5);
 expect(host.querySelector('[role="dialog"]')).toBeNull();
 await act(async()=>host.querySelector<HTMLButtonElement>('[aria-label="Aprofundar Custo da equipe"]')!.click());
 expect(host.querySelector('[role="dialog"] select')?.getAttribute("value")??(host.querySelector('[role="dialog"] select') as HTMLSelectElement).value).toBe("team");
 expect(readOrganizationExecutive).toHaveBeenCalledTimes(5);
 expect(readFinance).not.toHaveBeenCalled();
});
