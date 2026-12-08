// @vitest-environment jsdom
import {act} from "react";
import {createRoot,type Root} from "react-dom/client";
import {beforeEach,afterEach,expect,it,vi} from "vitest";
import type {IntelligenceAnalysisRecord} from "../../app/intelligenceTypes";
import type {StrategicState} from "../../app/strategicReport";
const api=vi.hoisted(()=>({getLatestIntelligenceAnalysis:vi.fn(),generateIntelligenceAnalysis:vi.fn()}));
const report=vi.hoisted(()=>({readStrategicReport:vi.fn(),captureStrategicReport:vi.fn(),saveStrategicNote:vi.fn(),loadStrategicPeriod:vi.fn(),prepareStrategicPeriod:vi.fn(),downloadStrategicPdf:vi.fn()}));
vi.mock("../../app/api",()=>api);
vi.mock("../../app/strategicReport",()=>report);
vi.mock("../../app/activeClient",()=>({getActiveClientId:()=>"a"}));
import StrategicReport,{StrategicDocument} from "./StrategicReport";

(globalThis as {IS_REACT_ACT_ENVIRONMENT?:boolean}).IS_REACT_ACT_ENVIRONMENT=true;
let host:HTMLDivElement,root:Root;
beforeEach(()=>{host=document.createElement("div");document.body.appendChild(host);root=createRoot(host);});
afterEach(()=>{act(()=>root.unmount());host.remove();vi.clearAllMocks();});
const row={id:"analysis1",client_id:"a",period_start:"2026-11-01",period_end:"2026-11-30",status:"completed",created_at:"2026-12-01",completed_at:"2026-12-01",data_quality:{message:"Cobertura parcial"},metrics_snapshot:[{id:"sessions",label:"Visitas",source:"ga4",value:120,status:"confirmed",format:"integer",previous_value:100,variation_percent:20}],analysis:{executive:{overall:"Mais visitas, mas vendas não confirmadas.",main_change:"Visitas cresceram.",opportunity:"Investigar.",priority_action:"Revisar jornada."},insights:[{title:"Evidência",interpretation:"Hipótese.",metric_ids:["sessions"],confidence:"medium"},{title:"NÃO EXIBIR",interpretation:"Sem dado",metric_ids:["foreign"]}],actions:[{metric_id:"sessions",recommendation:"Revisar jornada",justification:"Visitas observadas."}]}} as unknown as IntelligenceAnalysisRecord;
const state:StrategicState={captured:true,captured_at:"2026-12-06",evidence:{comments:{status:"no_data"},clipping:{status:"observed",sample_count:3,articles:[{id:"x",title:"Notícia",source:"Jornal",published_at:"2026-11-20",kind:"marca",url:"https://example.com/article"}]},radar:{status:"historical_not_verified"}},notes:[]};
it("cinco tópicos, evidências navegáveis, ausência de dados e análise sem hipótese inventada",async()=>{
 await act(async()=>root.render(<StrategicDocument canEdit={true} record={row} state={state} onSave={()=>{}}/>));
 expect(host.querySelectorAll(".strategicTopic")).toHaveLength(5);
 expect(host.querySelectorAll(".strategicNote")).toHaveLength(5);
 expect(host.textContent).toContain("Mais visitas, mas vendas não confirmadas.");
 expect(host.textContent).toContain("Nenhum registro encontrado no período");
 expect(host.textContent).toContain("não há histórico verificado");
 expect(host.textContent).not.toContain("NÃO EXIBIR");
 expect(host.querySelector('a[href="/google"]')).not.toBeNull();
 expect(host.querySelector('a[href="https://example.com/article"]')).not.toBeNull();
});
it("salva comentário sobre a análise por tópico e versão",async()=>{
 const onSave=vi.fn(),next={...state,notes:[{topic:"market",author_name:"Ana",body:"Contexto local",updated_at:"2026-12-06",mine:true}]};
 report.saveStrategicNote.mockResolvedValue(next);
 await act(async()=>root.render(<StrategicDocument canEdit={true} record={row} state={state} onSave={onSave}/>));
 const topic=host.querySelectorAll(".strategicTopic")[3],area=topic.querySelector("textarea")!;
 await act(async()=>{Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value")!.set!.call(area,"Contexto local");area.dispatchEvent(new Event("input",{bubbles:true}));});
 await act(async()=>topic.querySelector("button")!.click());
 expect(report.saveStrategicNote).toHaveBeenCalledWith("analysis1","market","Contexto local");
 expect(onSave).toHaveBeenCalledWith(next);
});

it("leitura autorizada exibe apenas comentários existentes, sem editar",async()=>{
 await act(async()=>root.render(<StrategicDocument canEdit={false} record={row} state={{...state,notes:[{topic:"market",author_name:"Ana",body:"Contexto local",updated_at:"2026-12-06",mine:false}]}} onSave={()=>{}}/>));
 expect(host.querySelectorAll(".strategicNote")).toHaveLength(1);
 expect(host.textContent).toContain("Comentários sobre a análise");
 expect(host.textContent).toContain("Contexto local");
 expect(host.textContent).not.toContain("especialista");
 expect(host.querySelectorAll("textarea")).toHaveLength(0);
 expect(host.textContent).not.toContain("Salvar comentário");
});

it("exibe hipótese complementar com evidências e descarta referências sem indicador",async()=>{
 const signal={id:"consumer-commerce-v1",topic:"consumer" as const,kind:"hypothesis" as const,title:"Investigar a jornada",interpretation:"Dois sinais observados.",recommendation:"Revisar temas.",limitation:"Não comprova causalidade.",metric_ids:["sessions"],evidence_ids:["comments"]};
 const withSignals={...state,transversal:[signal,{...signal,id:"invalid",title:"NÃO MOSTRAR",metric_ids:["missing"]}]};
 await act(async()=>root.render(<StrategicDocument canEdit={false} record={row} state={withSignals} onSave={()=>{}}/>));
 expect(host.textContent).toContain("Hipótese a investigar");
 expect(host.textContent).toContain("Não comprova causalidade.");
 expect(host.textContent).not.toContain("NÃO MOSTRAR");
});

it("exibe síntese generativa com fonte exata, contexto editorial e descarta referências inválidas",async()=>{
 const finding={id:"ai-a",topic:"market" as const,kind:"hypothesis" as const,title:"Investigar cenário de mercado",interpretation:"A leitura indica uma hipótese.",recommendation:"Revisar o posicionamento.",limitation:"Não comprova causalidade.",metric_ids:["sessions"],evidence_ids:["clipping:a","brand_context"]};
 const withSynthesis:StrategicState={...state,evidence:{...state.evidence!,synthesis:{version:"strategic-transversal-v1",status:"available",references:{"clipping:a":{source:"clipping",title:"Notícia",observed_at:"2026-11-20"},brand_context:{source:"brand_context",fields:{goals:"Fidelizar clientes"}}},findings:[finding,{...finding,id:"ai-b",title:"REFERÊNCIA INVÁLIDA",evidence_ids:["unknown"]}]}}};
 await act(async()=>root.render(<StrategicDocument canEdit={false} record={row} state={withSynthesis} onSave={()=>{}}/>));
 expect(host.textContent).toContain("IA · Hipótese a investigar");
 expect(host.textContent).toContain("Fidelizar clientes");
 expect(host.textContent).toContain("não histórico");
 expect(host.textContent).not.toContain("REFERÊNCIA INVÁLIDA");
 expect(host.querySelectorAll('a[href="https://example.com/article"]').length).toBeGreaterThan(1);
});

const button=(label:string)=>Array.from(host.querySelectorAll("button")).find(b=>b.textContent===label);
async function click(label:string){await act(async()=>button(label)!.click());}
it("informa o consumo e exige confirmação explícita antes de preparar",async()=>{
 report.prepareStrategicPeriod.mockResolvedValue({analysis:null});
 await act(async()=>root.render(<StrategicReport clientId="a" canEdit={true} canGenerate={true}/>));
 expect(host.textContent).toContain("não consomem novos créditos de IA");
 await click("Preparar relatório");
 expect(report.prepareStrategicPeriod).not.toHaveBeenCalled();
 expect(host.textContent).toContain("Se precisar gerar uma nova");
 await click("Cancelar");
 expect(button("Confirmar preparação")).toBeUndefined();
 expect(report.prepareStrategicPeriod).not.toHaveBeenCalled();
 await click("Preparar relatório");
 await click("Confirmar preparação");
 expect(report.prepareStrategicPeriod).toHaveBeenCalledTimes(1);
 expect(button("Confirmar preparação")).toBeUndefined();
});
it("consulta sem confirmação e cancela uma preparação pendente",async()=>{
 report.loadStrategicPeriod.mockResolvedValue({analysis:null});
 await act(async()=>root.render(<StrategicReport clientId="a" canEdit={true} canGenerate={true}/>));
 await click("Preparar relatório");
 await click("Consultar");
 expect(report.loadStrategicPeriod).toHaveBeenCalledTimes(1);
 expect(report.prepareStrategicPeriod).not.toHaveBeenCalled();
 expect(button("Confirmar preparação")).toBeUndefined();
});
it("trocar período invalida confirmação e leitura não permite preparação",async()=>{
 await act(async()=>root.render(<StrategicReport clientId="a" canEdit={true} canGenerate={true}/>));
 await click("Preparar relatório");
 const select=host.querySelector("select")!;
 await act(async()=>{select.value="weekly";select.dispatchEvent(new Event("change",{bubbles:true}));});
 expect(button("Confirmar preparação")).toBeUndefined();
 expect(report.prepareStrategicPeriod).not.toHaveBeenCalled();
 await act(async()=>root.render(<StrategicReport clientId="a" canEdit={false}/>));
 expect(button("Preparar relatório")).toBeUndefined();
 expect(button("Consultar")).toBeDefined();
});

it("contribuição não autoriza geração, e geração não exige edição",async()=>{
 report.prepareStrategicPeriod.mockResolvedValue({analysis:null});
 await act(async()=>root.render(<StrategicReport clientId="a" canEdit={true} canGenerate={false}/>));
 expect(button("Preparar relatório")).toBeUndefined();
 expect(button("Consultar")).toBeDefined();
 await act(async()=>root.render(<StrategicReport clientId="a" canEdit={false} canGenerate={true}/>));
 await click("Preparar relatório");
 await click("Confirmar preparação");
 expect(report.prepareStrategicPeriod).toHaveBeenCalledTimes(1);
});

const scopedRow={...row,data_quality:{...row.data_quality,commercial_report_scope:"commercial-report-v1:ga4,google_ads"}} as IntelligenceAnalysisRecord;
it("relatório restrito mantém os cinco capítulos sem pressupor comentários, clipping ou radar",async()=>{
 const scopedState:StrategicState={captured:true,captured_at:"2026-12-06",notes:[],evidence:{memory:{status:"not_requested",items:[],truncated:false}}};
 await act(async()=>root.render(<StrategicDocument canEdit={true} restricted allowedRoutes={["google"]} record={scopedRow} state={scopedState} onSave={()=>{}}/>));
 expect(host.querySelectorAll(".strategicTopic")).toHaveLength(5);
 expect(host.querySelectorAll(".strategicNote")).toHaveLength(5);
 expect(host.textContent).toContain("Comentários não incluídos nesta análise.");
 expect(host.textContent).toContain("Clipping não incluído nesta análise.");
 expect(host.textContent).toContain("Fontes ausentes não representam resultado zero.");
 expect(host.textContent).not.toContain("Radar: tendências atuais");
 expect(host.textContent).toContain("Acompanhar recomendações desta versão");
 const links=Array.from(host.querySelectorAll("a")).map(a=>a.getAttribute("href"));
 expect(links.length).toBeGreaterThan(0);
 expect(new Set(links)).toEqual(new Set(["/google"]));
});

it("evidência congelada permanece legível sem link interno não autorizado",async()=>{
 const finding={id:"scoped",topic:"market" as const,kind:"hypothesis" as const,title:"Hipótese preservada",interpretation:"Leitura.",recommendation:"Investigar.",limitation:"Não comprova causalidade.",metric_ids:["sessions"],evidence_ids:["clipping:a"]};
 const scopedState:StrategicState={...state,evidence:{clipping:state.evidence!.clipping,synthesis:{version:"strategic-transversal-v1",status:"available",references:{"clipping:a":{source:"clipping",title:"Notícia"}},findings:[finding]}}};
 await act(async()=>root.render(<StrategicDocument canEdit={false} restricted allowedRoutes={[]} record={scopedRow} state={scopedState} onSave={()=>{}}/>));
 expect(host.textContent).toContain("Hipótese preservada");
 expect(host.textContent).toContain("Notícia");
 expect(host.querySelector('a[href="https://example.com/article"]')).not.toBeNull();
 expect(Array.from(host.querySelectorAll("a")).every(a=>a.getAttribute("href")==="https://example.com/article")).toBe(true);
});

it("não carrega evidências de versão sem marcador no modo independente",async()=>{
 report.loadStrategicPeriod.mockResolvedValue({analysis:row});
 await act(async()=>root.render(<StrategicReport clientId="a" restricted canEdit={false}/>));
 await click("Consultar");
 expect(report.readStrategicReport).not.toHaveBeenCalled();
 expect(host.textContent).toContain("não corresponde ao escopo autorizado");
 expect(host.querySelector(".strategicDocument")).toBeNull();
});

it("nova consulta restrita sem autorização limpa relatório previamente exibido",async()=>{
 report.loadStrategicPeriod.mockResolvedValueOnce({analysis:scopedRow}).mockRejectedValueOnce(new Error("Sem acesso"));
 report.readStrategicReport.mockResolvedValue({captured:true,evidence:{},notes:[]});
 await act(async()=>root.render(<StrategicReport clientId="a" restricted canEdit={false}/>));
 await click("Consultar");
 expect(host.querySelector(".strategicDocument")).not.toBeNull();
 await click("Consultar");
 expect(host.querySelector(".strategicDocument")).toBeNull();
 expect(host.textContent).toContain("Sem acesso");
});
