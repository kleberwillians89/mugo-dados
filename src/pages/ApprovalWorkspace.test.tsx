// @vitest-environment jsdom
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import ApprovalWorkspace from "./ApprovalWorkspace";

const plans=vi.hoisted(()=>({listCalendarPlans:vi.fn(),actCalendarPlan:vi.fn()}));
vi.mock("../app/calendarPlan",async original=>({...await original<typeof import("../app/calendarPlan")>(),...plans}));
const matrices=vi.hoisted(()=>({listMatrices:vi.fn(),getMatrix:vi.fn(),decideMatrixApproval:vi.fn(),listFinalMatrices:vi.fn(),getFinalMatrix:vi.fn(),decideFinalMatrix:vi.fn()}));
vi.mock("../app/contentOps",async original=>({...await original<typeof import("../app/contentOps")>(),...matrices}));
const studio = vi.hoisted(() => ({
  getPipeline: vi.fn(), decideCalendarItem: vi.fn(), updateCalendarItem: vi.fn(), sendForApproval: vi.fn(), getItemHistory: vi.fn(),
  deleteApprovalContent: vi.fn(),
}));
const crm = vi.hoisted(() => ({ listCrmTasks: vi.fn(), taskApproval: vi.fn(), taskHistory: vi.fn(), cancelTask: vi.fn() }));
const email = vi.hoisted(() => ({ listEmailReviews: vi.fn(), decideEmailReview: vi.fn() }));
const redacao = vi.hoisted(() => ({ listRedacaoReviews: vi.fn(), decideRedacaoReview: vi.fn() }));
vi.mock("../app/taskWork", async (original) => ({ ...(await original<typeof import("../app/taskWork")>()), ...redacao }));
vi.mock("../app/emailMarketing", async (original) => ({ ...(await original<typeof import("../app/emailMarketing")>()), ...email }));
vi.mock("../app/studio", async (original) => ({ ...(await original<typeof import("../app/studio")>()), ...studio }));
vi.mock("../app/crm", async (original) => ({ ...(await original<typeof import("../app/crm")>()), ...crm }));
vi.mock("../app/activeClient", () => ({ getActiveClientId: () => "tenant-a", getActiveClientName: () => "Marca A" }));
vi.mock("../components/Shell", () => ({ default: ({ children }: { children: React.ReactNode }) => <>{children}</> }));
vi.mock("../components/data/PageHeader", () => ({ default: ({ title, controls }: { title: string; controls?: React.ReactNode }) => <header><h1>{title}</h1>{controls}</header> }));
vi.mock("../components/studio/ArtCarousel", () => ({ default: ({ images }: { images: string[] }) => <img src={images[0]} alt="Arte" /> }));
vi.mock("../components/studio/PostComments", () => ({ default: ({ itemId }: { itemId: string }) => <div data-testid="comments">Comentários {itemId}</div> }));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
const item = (id: string, stage: "revisao_interna" | "com_cliente", title: string) => ({
  id, client_id: "tenant-a", month: "2026-11", scheduled_at: "2026-11-20T12:00:00Z", format: "imagem" as const,
  channel: "instagram" as const, pillar: "Marca", title, hook: "Gancho", caption_draft: "Legenda", rationale: null, signals: {},
  status: "em_revisao" as const, review_note: null, origin: "manual" as const, art_url: "https://cdn.test/arte.jpg", reviewed_by: null,
  reviewed_at: null, stage, request: null, client_feedback: null,
});
const task = (id: string, title: string, calendarItemId: string | null = null, status: "internal_review" | "client_review" = "internal_review") => ({
  id, title, status, priority: "high", due_date: "2026-11-25", due_time: null,
  starts_at: null, category: "Redação", task_type: null, tags: [], notes: "Orientações do job", updated_at: "2026-11-20T12:00:00Z",
  assignee: { name: "Ana", color: null }, assignees: [], visible_to_client: false, deliverable_url: "https://example.test/material",
  needs_client_approval: false, approval_round: 1, approved_at: null, calendar_item_id: calendarItemId,
});

describe("ApprovalWorkspace", () => {
  let host: HTMLDivElement; let root: ReturnType<typeof createRoot>;
  beforeEach(() => {
    host = document.createElement("div"); document.body.appendChild(host); root = createRoot(host);
    plans.listCalendarPlans.mockResolvedValue({reviews:[]});
    email.listEmailReviews.mockResolvedValue({ campaigns: [] });
    redacao.listRedacaoReviews.mockResolvedValue({ reviews: [] });
    studio.getPipeline.mockResolvedValue({ items: [item("i1", "revisao_interna", "Interna"), item("f1", "com_cliente", "Final")] });
    studio.getItemHistory.mockResolvedValue({ events: [] }); studio.updateCalendarItem.mockResolvedValue({ item: {} });
    studio.decideCalendarItem.mockResolvedValue({ item: {} }); studio.sendForApproval.mockResolvedValue({ link: "https://example.test/aprovar/token" });
    studio.deleteApprovalContent.mockResolvedValue({ ok: true });
    crm.listCrmTasks.mockResolvedValue({ available: true, tasks: [] });
    crm.taskApproval.mockResolvedValue({ task: task("t1", "Job"), events: [] }); crm.taskHistory.mockResolvedValue({ events: [] });
    crm.cancelTask.mockResolvedValue({ ok: true, task: { ...task("t1", "Job"), status: "cancelled" } });
  });
  afterEach(async () => { await act(async () => root.unmount()); host.remove(); vi.clearAllMocks(); vi.restoreAllMocks(); });

  async function render(mode: "internal" | "final", isAgency = mode === "internal", canDeleteCalendarContent = false, canDeleteTaskContent = false) {
    await act(async () => root.render(<ApprovalWorkspace mode={mode} isAgency={isAgency} canDeleteCalendarContent={canDeleteCalendarContent} canDeleteTaskContent={canDeleteTaskContent} onOpenCalendar={vi.fn()} />));
    await act(async () => { await Promise.resolve(); });
  }

  it("aprova e encaminha a mesma versão do calendário sem alterar peças",async()=>{
    const plan={id:"p1",period_start:"2026-12-01",period_end:"2027-01-01",version:2,status:"internal_review",history:[],snapshot:[{id:"i1",day:"2026-12-07",time:"19:00",channel:"instagram",format:"imagem",title:"Tema da versão"}]};
    plans.listCalendarPlans.mockResolvedValueOnce({reviews:[plan]}).mockResolvedValue({reviews:[]});
    plans.actCalendarPlan.mockResolvedValueOnce({review:{...plan,status:"internal_approved"}}).mockResolvedValueOnce({review:{...plan,status:"final_review"}});
    await act(async()=>root.render(<ApprovalWorkspace mode="internal" isAgency canReviewCalendarPlan canDeleteCalendarContent={false} canDeleteTaskContent={false}/>));
    expect(host.querySelector(".calendarPlanGrid")?.textContent).toContain("Tema da versão");
    await act(async()=>[...host.querySelectorAll("button")].find(b=>b.textContent==="Aprovar e encaminhar")!.click());
    expect(plans.actCalendarPlan).toHaveBeenCalledWith("2026-12-01","2027-01-01",2,"internal_approve","");
    expect(studio.updateCalendarItem).not.toHaveBeenCalled();
    expect(studio.sendForApproval).not.toHaveBeenCalled();
    expect(plans.actCalendarPlan).toHaveBeenNthCalledWith(2,"2026-12-01","2027-01-01",2,"forward");
    expect(host.textContent).toContain("encaminhado à Aprovação Final");
  });

  it("recupera versão já aprovada internamente e encaminha na própria fila",async()=>{
    const plan={id:"p1",period_start:"2026-12-01",period_end:"2027-01-01",version:1,status:"internal_approved",history:[],snapshot:[]};
    plans.listCalendarPlans.mockResolvedValueOnce({reviews:[plan]}).mockResolvedValue({reviews:[]});
    plans.actCalendarPlan.mockResolvedValue({review:{...plan,status:"final_review"}});
    await act(async()=>root.render(<ApprovalWorkspace mode="internal" isAgency canReviewCalendarPlan canDeleteCalendarContent={false} canDeleteTaskContent={false}/>));
    expect(host.textContent).toContain("Aguardando encaminhamento");
    await act(async()=>[...host.querySelectorAll("button")].find(b=>b.textContent==="Enviar para Aprovação Final")!.click());
    expect(plans.actCalendarPlan).toHaveBeenCalledTimes(1);
    expect(plans.actCalendarPlan).toHaveBeenCalledWith("2026-12-01","2027-01-01",1,"forward");
    expect(studio.sendForApproval).not.toHaveBeenCalled();
  });

  it("cliente vê apenas a versão encaminhada e decide o planejamento final",async()=>{
    const plan={id:"p1",period_start:"2026-12-07",period_end:"2026-12-14",version:1,status:"final_review",history:[],snapshot:[{id:"i1",day:"2026-12-07",time:"19:00",channel:"instagram",format:"imagem",title:"Pauta semanal"}]};
    plans.listCalendarPlans.mockResolvedValueOnce({reviews:[plan]}).mockResolvedValue({reviews:[]});
    plans.actCalendarPlan.mockResolvedValue({review:{...plan,status:"approved"}});
    await act(async()=>root.render(<ApprovalWorkspace mode="final" isAgency={false} canReviewCalendarPlan canDecideFinalMatrix canDeleteCalendarContent={false} canDeleteTaskContent={false}/>));
    expect(host.querySelector(".calendarPlanGrid")?.textContent).toContain("Pauta semanal");
    await act(async()=>[...host.querySelectorAll("button")].find(b=>b.textContent==="Aprovar Calendário")!.click());
    expect(plans.actCalendarPlan).toHaveBeenCalledWith("2026-12-07","2026-12-14",1,"final_approve","");
    expect(studio.decideCalendarItem).not.toHaveBeenCalled();
  });

  it("revisa a versão inteira da matriz e encaminha para a etapa final",async()=>{
    const summary={id:"m1",approval_status:"em_revisao",approval_version:2,week_start:"2026-12-01"};
    matrices.listMatrices.mockResolvedValueOnce({matrices:[summary]}).mockResolvedValue({matrices:[]});
    matrices.getMatrix.mockResolvedValue({matrix:{...summary,approval_events:[{id:"e1",version:2,action:"enviada",created_at:"2026-12-05",snapshot:{matrix:{summary:"Direção submetida"},opportunities:[{id:"p1",title:"Pauta da versão",platform:"instagram",pillar:"Marca",format:"imagem"}]}}]}});
    studio.getPipeline.mockResolvedValue({items:[]});
    await act(async()=>root.render(<ApprovalWorkspace mode="internal" isAgency canReviewMatrix canDeleteCalendarContent={false} canDeleteTaskContent={false}/>));
    expect(host.textContent).toContain("Pauta da versão");
    const approve=[...host.querySelectorAll("button")].find(b=>b.textContent==="Aprovar agora")!;
    expect(approve.disabled).toBe(false);
    await act(async()=>approve.click());
    expect(matrices.decideMatrixApproval).toHaveBeenCalledWith("m1","aprovar","",2);
    expect(host.textContent).toContain("Matriz aprovada internamente");
    expect(studio.sendForApproval).not.toHaveBeenCalled();
  });

  it("mostra a versão da matriz encaminhada na aprovação final sem enviar posts ou aprovar tarefa",async()=>{
    const summary={id:"m1",approval_status:"em_aprovacao_final",approval_version:2,week_start:"2026-12-01"};
    matrices.listFinalMatrices.mockResolvedValueOnce({matrices:[summary]}).mockResolvedValue({matrices:[]});
    matrices.getFinalMatrix.mockResolvedValue({matrix:{...summary,approval_events:[{id:"e1",version:2,action:"enviada",created_at:"2026-12-05",snapshot:{matrix:{},opportunities:[{id:"p1",title:"Pauta aprovada internamente",platform:"instagram",pillar:"Marca",format:"imagem"}]}}]}});
    studio.getPipeline.mockResolvedValue({items:[]});
    await act(async()=>root.render(<ApprovalWorkspace mode="final" isAgency={false} canReviewMatrix canDecideFinalMatrix canDeleteCalendarContent={false} canDeleteTaskContent={false}/>));
    expect(host.textContent).toContain("Pauta aprovada internamente");
    const approve=[...host.querySelectorAll("button")].find(b=>b.textContent==="Aprovar agora")!;
    expect(approve.disabled).toBe(false);
    await act(async()=>approve.click());
    expect(matrices.decideFinalMatrix).toHaveBeenCalledWith("m1","aprovar","",2);
    expect(matrices.decideMatrixApproval).not.toHaveBeenCalled();
    expect(studio.sendForApproval).not.toHaveBeenCalled();
    expect(crm.taskApproval).not.toHaveBeenCalled();
  });

  it("prioriza pendências da etapa e mantém peças encaminhadas para consulta", async () => {
    await render("internal");
    expect(host.textContent).toContain("Aprovação Interna"); expect(host.textContent).toContain("Interna");
    expect(host.querySelector(".approvalQueue button.is-active strong")?.textContent).toBe("Interna");
    expect(host.textContent).toContain("Aguardando aprovação final"); expect(host.textContent).not.toContain("Abrir Editável");
    expect(host.textContent).toContain("Solicitar ajuste"); expect(host.textContent).toContain("Aprovar agora");
  });

  it.each(["internal","final"] as const)("preserva peças aprovadas, agendadas e publicadas no mês em %s sem reabrir decisão", async mode => {
    const base = item("pending", mode === "internal" ? "revisao_interna" : "com_cliente", "Pendente");
    const approved = {...item("approved","com_cliente","Aprovada simples"), status:"aprovado",stage:"aprovado"};
    const scheduled = {...approved,id:"scheduled",title:"Agendada",schedule_confirmed_at:"2026-11-19T12:00:00Z"};
    const published = {...approved,id:"published",title:"Publicada",stage:"publicado",status:"publicado",publish_status:"publicado"};
    const failed = {...approved,id:"failed",title:"Falhou",publish_status:"falhou"};
    const simulated = {...approved,id:"simulated",title:"Simulada",publish_status:"simulado"};
    const draft = {...approved,id:"draft",title:"Rascunho privado",stage:"rascunho",status:"rascunho"};
    const internal = item("internal-only","revisao_interna","Revisão privada");
    const internalRejected = {...approved,id:"internal-rejected",title:"Ajuste interno privado",stage:"ajuste",status:"rejeitado",review_note:"Rever"};
    studio.getPipeline.mockResolvedValue({items:[approved,published,scheduled,failed,simulated,draft,internalRejected,base,...(mode==="final"?[internal]:[])]});
    await render(mode, mode==="internal", true, true);
    const queue = host.querySelector(".approvalQueue")!;
    expect(queue.querySelector("button.is-active strong")?.textContent).toBe("Pendente");
    expect(queue.textContent).toContain("1 aguardando ação · 5 para acompanhamento");
    expect(queue.textContent).not.toContain("Rascunho privado");
    expect(queue.textContent).not.toContain("Ajuste interno privado");
    expect(queue.textContent).not.toContain("Revisão privada");
    for (const [title,status] of [["Aprovada simples","Aprovada"],["Agendada","Agendado"],["Publicada","Publicado"],["Falhou","Não publicou"],["Simulada","Teste (simulado)"]]) {
      const entry = [...queue.querySelectorAll("button")].find(b=>b.querySelector("strong")?.textContent===title)!;
      expect(entry.querySelector(".approvalQueueStatus")?.textContent).toContain(status);
      await act(async()=>entry.click());
      expect(host.querySelector(".approvalDecisionBar")).toBeNull();
      expect(host.querySelector(".approvalNotes textarea")).toBeNull();
      expect(host.querySelector(".approvalReadOnly")?.textContent).toContain(status);
    }
    expect(studio.sendForApproval).not.toHaveBeenCalled();
    expect(studio.decideCalendarItem).not.toHaveBeenCalled();
    expect(studio.deleteApprovalContent).not.toHaveBeenCalled();
  });

  it.each(["internal","final"] as const)("mantém a mesma peça depois da aprovação em %s e mostra ausência de pendências", async mode => {
    const before=item("p1",mode==="internal"?"revisao_interna":"com_cliente","Peça do mês");
    const after={...before,stage:mode==="internal"?"com_cliente":"aprovado",status:mode==="internal"?"em_revisao":"aprovado"};
    studio.getPipeline.mockResolvedValueOnce({items:[before]}).mockResolvedValue({items:[after]});
    await render(mode);
    await act(async()=>[...host.querySelectorAll("button")].find(b=>b.textContent==="Aprovar agora")!.click());
    expect(host.querySelector(".approvalQueue strong")?.textContent).toBe("Peça do mês");
    expect(host.textContent).toContain("Nenhuma decisão pendente");
    expect(host.querySelector(".approvalDecisionBar")).toBeNull();
    expect(host.querySelector(".approvalQueueStatus")?.textContent).toContain(mode==="internal"?"Aguardando aprovação final":"Aprovada");
  });

  it("retém ajuste solicitado pelo cliente sem expor rejeição interna na aprovação final",async()=>{
    const base=item("p1","com_cliente","Pendente");
    studio.getPipeline.mockResolvedValue({items:[
      {...base,id:"external",title:"Devolvida pelo cliente",stage:"ajuste",status:"rejeitado",review_note:"Cliente (Ana): trocar arte"},
      {...base,id:"internal",title:"Rejeição interna",stage:"ajuste",status:"rejeitado",review_note:"Trocar arte"}
    ]});
    await render("final",false,true);
    expect(host.querySelector(".approvalQueue")?.textContent).toContain("Devolvida pelo cliente");
    expect(host.querySelector(".approvalQueueStatus")?.textContent).toBe("Ajuste solicitado");
    expect(host.querySelector(".approvalQueue")?.textContent).not.toContain("Rejeição interna");
    expect(host.querySelector(".approvalDecisionBar")).toBeNull();
  });

  it("não mistura meses quando respostas do Calendário chegam fora de ordem",async()=>{
    let resolveOld:(value:unknown)=>void=()=>{};
    studio.getPipeline.mockImplementationOnce(()=>new Promise(resolve=>{resolveOld=resolve;}))
      .mockResolvedValueOnce({items:[{...item("new","com_cliente","Peça do mês selecionado"),stage:"aprovado",status:"aprovado"}]});
    await render("internal");
    await act(async()=>host.querySelector<HTMLButtonElement>('button[aria-label="Mês anterior"]')!.click());
    expect(host.querySelector(".approvalQueue")?.textContent).toContain("Peça do mês selecionado");
    await act(async()=>resolveOld({items:[item("old","revisao_interna","Peça de resposta antiga")]}));
    expect(host.querySelector(".approvalQueue")?.textContent).not.toContain("Peça de resposta antiga");
    expect(host.querySelector(".approvalQueue")?.textContent).toContain("Peça do mês selecionado");
  });

  it("mostra o retrato submetido e decide a versão, sem aprovar o job genérico", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValue({ available: true, tasks: [task("t1", "Job")] });
    redacao.listRedacaoReviews.mockResolvedValueOnce({ reviews: [{ id: "v1", task_id: "t1", version: 1,
      snapshot: { title: "Versão enviada", content_html: "<p>Texto submetido</p>" }, history: [] }] }).mockResolvedValue({ reviews: [] });
    redacao.decideRedacaoReview.mockResolvedValue({ version: {} });
    await render("internal");
    expect([...host.querySelectorAll(".approvalQueue strong")].map((el) => el.textContent)).toEqual(["Versão enviada"]);
    expect(host.querySelector("iframe")?.getAttribute("srcdoc")).toBe("<p>Texto submetido</p>");
    await act(async () => { [...host.querySelectorAll("button")].find((el) => el.textContent?.includes("Aprovar agora"))!.click(); await Promise.resolve(); });
    expect(redacao.decideRedacaoReview).toHaveBeenCalledWith("t1", "v1", "approved", "");
    expect(crm.taskApproval).not.toHaveBeenCalled();
  });

  it("solicita ajustes da versão de redação selecionada", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    redacao.listRedacaoReviews.mockResolvedValue({ reviews: [{ id: "v2", task_id: "t1", version: 2,
      snapshot: { title: "Texto", content_html: "<p>Versão submetida</p>" }, history: [] }] });
    await render("internal");
    const textarea = host.querySelector<HTMLTextAreaElement>(".approvalNotes>label textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(textarea, "Revisar título");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });
    await act(async () => { [...host.querySelectorAll("button")].find((el) => el.textContent?.includes("Solicitar ajuste"))!.click(); await Promise.resolve(); });
    expect(redacao.decideRedacaoReview).toHaveBeenCalledWith("t1", "v2", "changes_requested", "Revisar título");
    expect(crm.taskApproval).not.toHaveBeenCalled();
  });

  it.each(["2026-11", "2026-11-01"])("aprova internamente e normaliza o mês %s", async (itemMonth) => {
    studio.getPipeline.mockResolvedValueOnce({ items: [{ ...item("i1", "revisao_interna", "Interna"), month: itemMonth }] }).mockResolvedValueOnce({ items: [] });
    await render("internal");
    const button = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Aprovar agora"))!;
    await act(async () => { button.click(); await Promise.resolve(); });
    expect(studio.sendForApproval).toHaveBeenCalledWith({ month: "2026-11", item_ids: ["i1"] });
    expect(host.textContent).toContain("Peça aprovada internamente"); expect(host.querySelector(".approvalQueue strong")?.textContent).not.toBe("Interna");
  });

  it("inclui jobs em revisão interna sem limitar pelo mês e evita duplicar os vinculados ao Calendário", async () => {
    studio.getPipeline.mockResolvedValue({ items: [item("i1", "revisao_interna", "Peça do Calendário")] });
    crm.listCrmTasks.mockResolvedValue({ available: true, tasks: [task("t1", "Job independente"), task("t2", "Job vinculado", "i1")] });
    await render("internal");
    expect(crm.listCrmTasks).toHaveBeenCalledWith("internal_review");
    const titles = [...host.querySelectorAll(".approvalQueue strong")].map((node) => node.textContent);
    expect(titles).toEqual(["Peça do Calendário", "Job independente"]);
  });

  it("revisa e-mail sem agendamento com prévia segura e decide a versão selecionada", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    email.listEmailReviews.mockResolvedValueOnce({ campaigns: [{
      id: "e1", version: 2, name: "Seleção de novembro", preheader: "Veja a curadoria",
      sender: "contato@marca.test", audience: { segment: "consentimento" },
      preview: { subject: "Vinhos de novembro", html: "<img src='https://cdn.test/vinhos.png'>" },
      versions: [{ version: 2, requested_at: "2026-11-21T12:00:00Z", requested_by: "autora" }],
    }] }).mockResolvedValueOnce({ campaigns: [] });
    await render("internal");
    expect(host.querySelector(".approvalQueue strong")?.textContent).toBe("Seleção de novembro");
    expect(host.textContent).toContain("Veja a curadoria");
    await act(async () => { await new Promise((resolve) => setTimeout(resolve, 500)); });
    const iframe = host.querySelector("iframe")!;
    expect(iframe.getAttribute("sandbox")).toBe("");
    expect(iframe.getAttribute("srcdoc")).toContain("vinhos.png");
    const mobile = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Mobile"))!;
    await act(async () => mobile.click());
    expect(host.querySelector(".emFrameWrap.is-mobile")).not.toBeNull();
    const approve = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Aprovar agora"))!;
    await act(async () => approve.click());
    expect(email.decideEmailReview).toHaveBeenCalledWith("e1", 2, "approved", "");
    expect(studio.sendForApproval).not.toHaveBeenCalled();
  });

  it("não consulta campanhas internas no perfil Cliente", async () => {
    await render("internal", false);
    expect(email.listEmailReviews).not.toHaveBeenCalled();
  });

  it("aprova um job pelo serviço de tarefas e atualiza a fila", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValueOnce({ available: true, tasks: [task("t1", "Job para aprovar")] })
      .mockResolvedValueOnce({ available: true, tasks: [] });
    await render("internal");
    const approve = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Aprovar agora"))!;
    await act(async () => { approve.click(); await Promise.resolve(); });
    expect(crm.taskApproval).toHaveBeenCalledWith("t1", "internal_approve");
    expect(studio.sendForApproval).not.toHaveBeenCalled();
    expect(host.textContent).toContain("Job aprovado internamente e concluído");
    expect(host.querySelector(".approvalQueue strong")).toBeNull();
  });

  it("devolve um job para ajustes pelo fluxo de tarefas", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValueOnce({ available: true, tasks: [task("t1", "Job para ajustar")] })
      .mockResolvedValueOnce({ available: true, tasks: [] });
    await render("internal");
    const textarea = host.querySelector<HTMLTextAreaElement>(".approvalNotes>label textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(textarea, "Revisar a redação");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const adjust = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Solicitar ajuste"))!;
    await act(async () => { adjust.click(); await Promise.resolve(); });
    expect(crm.taskApproval).toHaveBeenCalledWith("t1", "internal_changes", "Revisar a redação");
    expect(studio.updateCalendarItem).not.toHaveBeenCalled();
    expect(host.textContent).toContain("O job saiu desta fila");
  });

  it("mantém peças de mês anterior acessíveis pelo seletor mensal", async () => {
    studio.getPipeline.mockResolvedValueOnce({ items: [] }).mockResolvedValueOnce({ items: [item("old", "revisao_interna", "Peça anterior")] });
    await render("internal");
    const previous = [...host.querySelectorAll("button")].find((node) => node.getAttribute("aria-label") === "Mês anterior")!;
    await act(async () => { previous.click(); await Promise.resolve(); });
    expect(studio.getPipeline).toHaveBeenCalledTimes(2);
    expect(studio.getPipeline.mock.calls[1][0]).not.toBe(studio.getPipeline.mock.calls[0][0]);
    expect(host.textContent).toContain("Peça anterior");
  });

  it("aprova na etapa final e solicita ajuste com comentário obrigatório", async () => {
    await render("final", false);
    const textarea = host.querySelector<HTMLTextAreaElement>(".approvalNotes>label textarea")!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(textarea, "Trocar a imagem");
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
    });
    const adjust = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Solicitar ajuste"))!;
    await act(async () => { adjust.click(); await Promise.resolve(); });
    expect(studio.decideCalendarItem).toHaveBeenCalledWith("f1", "rejeitado", "Trocar a imagem");
    expect(crm.listCrmTasks).toHaveBeenCalledWith("client_review");
  });

  it("vincula a decisão final à revisão recebida, sem alterar a fila", async () => {
    const revision = "2026-11-20T12:00:00Z";
    studio.getPipeline.mockResolvedValue({ items: [{ ...item("f1", "com_cliente", "Final"), review_revision: revision }] });
    await render("final", false);
    const approve = [...host.querySelectorAll("button")].find(node => node.textContent?.trim() === "Aprovar agora")!;
    await act(async () => { approve.click(); await Promise.resolve(); });
    expect(studio.decideCalendarItem).toHaveBeenCalledWith("f1", "aprovado", undefined, revision);
    expect(studio.updateCalendarItem).not.toHaveBeenCalled();
  });

  it("alterna visualização e abre o Calendário existente", async () => {
    const open = vi.fn();
    await act(async () => root.render(<ApprovalWorkspace mode="final" isAgency={false} canDeleteCalendarContent={false} canDeleteTaskContent={false} onOpenCalendar={open} />));
    await act(async () => { await Promise.resolve(); });
    const mobile = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Mobile"))!;
    await act(async () => mobile.click());
    expect(mobile.getAttribute("aria-pressed")).toBe("true");
    const calendar = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Calendário"))!;
    await act(async () => calendar.click()); expect(open).toHaveBeenCalledTimes(1);
  });

  it.each(["internal", "final"] as const)("exclui conteúdo da fila %s somente com permissão específica", async (mode) => {
    const target = mode === "internal" ? "i1" : "f1";
    const title = mode === "internal" ? "Interna" : "Final";
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    await render(mode, true, true);
    const remove = [...host.querySelectorAll("button")].find((node) => node.textContent === "Excluir conteúdo")!;
    await act(async () => { remove.click(); await Promise.resolve(); });
    expect(confirm).toHaveBeenCalledWith(`Excluir o conteúdo “${title}” da fila de aprovação? O histórico será preservado.`);
    expect(studio.deleteApprovalContent).toHaveBeenCalledWith(target);
    expect(host.textContent).toContain("O histórico da peça foi preservado");
    expect([...host.querySelectorAll(".approvalQueue strong")].some((node) => node.textContent === title)).toBe(false);
    expect(host.textContent).not.toContain("Aprovar agora");
  });

  it("não oferece exclusão de job a quem apenas aprova", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValue({ available: true, tasks: [task("t1", "Job protegido")] });
    await render("internal", true, false, false);
    expect(host.textContent).toContain("Aprovar agora");
    expect(host.textContent).toContain("Job protegido");
    expect(host.textContent).not.toContain("Excluir conteúdo");
    expect(studio.deleteApprovalContent).not.toHaveBeenCalled();
    expect(crm.cancelTask).not.toHaveBeenCalled();
  });

  it("cancela o job preservando o histórico sem exigir permissão do Calendário", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValue({ available: true, tasks: [task("t1", "Job de teste")] });
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    await render("internal", true, false, true);
    const remove = [...host.querySelectorAll("button")].find((node) => node.textContent === "Excluir conteúdo")!;
    await act(async () => { remove.click(); await Promise.resolve(); });
    expect(confirm).toHaveBeenCalledWith("Excluir o conteúdo “Job de teste” da fila de aprovação? O histórico será preservado.");
    expect(crm.cancelTask).toHaveBeenCalledWith("t1");
    expect(studio.deleteApprovalContent).not.toHaveBeenCalled();
    expect(host.textContent).toContain("O job foi cancelado e seu histórico foi preservado");
    expect(host.querySelector(".approvalQueue strong")).toBeNull();
  });

  it("não permite excluir job somente com permissão do Calendário", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValue({ available: true, tasks: [task("t1", "Job protegido")] });
    await render("internal", true, true, false);
    expect(host.textContent).toContain("Aprovar agora");
    expect(host.textContent).not.toContain("Excluir conteúdo");
    expect(crm.cancelTask).not.toHaveBeenCalled();
  });

  it("inclui jobs genéricos na aprovação final e usa a decisão do Kanban", async () => {
    studio.getPipeline.mockResolvedValue({ items: [] });
    crm.listCrmTasks.mockResolvedValueOnce({ available: true, tasks: [task("t-final", "Job do cliente", null, "client_review")] })
      .mockResolvedValueOnce({ available: true, tasks: [] });
    await render("final", false);
    expect(host.textContent).toContain("Job do cliente");
    const approve = [...host.querySelectorAll("button")].find((node) => node.textContent?.includes("Aprovar agora"))!;
    await act(async () => { approve.click(); await Promise.resolve(); });
    expect(crm.taskApproval).toHaveBeenCalledWith("t-final", "client_approve");
    expect(host.textContent).toContain("decisão foi registrada no Kanban");
  });
});
