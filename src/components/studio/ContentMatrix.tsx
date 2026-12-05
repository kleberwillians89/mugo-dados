import { uiMessage as message } from "../../app/uiMessage";
import { Send, Sparkles, TriangleAlert } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Drawer from "../Drawer";
import { BRAND_PROFILE_SAVED, getBrandProfile, STUDIO_FORMATS, type BrandProfile, type StudioFormat } from "../../app/studio";
import { useWork } from "../../app/WorkContext";
import { getActiveClientId } from "../../app/activeClient";
import {
  PLATFORM_FORMATS, PLATFORM_LABEL, PLATFORM_ORDER, WEEKDAY_LABEL, createMatrix, getMatrix, listMatrices, matrixWeeks,
  addOpportunity, createOpportunityContent, deleteOpportunity, matrixToCalendar, refineOpportunity, updateOpportunity,
  completeMatrix, submitMatrixApproval, updateMatrixBriefing, updateMatrixPeriod,
  type ContentMatrix as Matrix, type MatrixSummary, type Opportunity, type OpportunityCreate, type OpportunityPatch, type Platform,
} from "../../app/contentOps";
import { listBriefs, type Brief } from "../../app/briefs";
import { linkTaskWork, taskDirection } from "../../app/taskWork";
import KanbanTaskStart from "../work/KanbanTaskStart";

const NEW_OPPORTUNITY_ID = "__new_opportunity__";
// Await in-flight writes when the same user returns to the same company.
// Keep only promises, not copies of brand content, in browser memory.
const matrixWrites = new Map<string,Set<Promise<unknown>>>();
function trackWrite<T>(scope:string,request:Promise<T>):Promise<T>{
  const pending=matrixWrites.get(scope)||new Set<Promise<unknown>>();
  matrixWrites.set(scope,pending);pending.add(request);
  const done=()=>{pending.delete(request);if(!pending.size)matrixWrites.delete(scope);};
  void request.then(done,done);
  return request;
}
const pad = (n: number) => String(n).padStart(2, "0");
const isoDay = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** "16/11 a 22/11" da semana N a partir da segunda inicial. */
function weekRange(weekStart: string, week: number): string {
  const [y, m, d] = weekStart.slice(0, 10).split("-").map(Number);
  const first = new Date(y, m - 1, d + 7 * (week - 1));
  const last = new Date(y, m - 1, d + 7 * (week - 1) + 6);
  return `${pad(first.getDate())}/${pad(first.getMonth() + 1)} a ${pad(last.getDate())}/${pad(last.getMonth() + 1)}`;
}

function opportunityDate(weekStart: string, week: number, weekday: number): string {
  const [year, month, day] = weekStart.slice(0, 10).split("-").map(Number);
  return isoDay(new Date(year, month - 1, day + 7 * (week - 1) + weekday));
}

function slotFromDate(weekStart: string, value: string, weeks = 4): { week: number; weekday: number } | null {
  const start = new Date(`${weekStart.slice(0, 10)}T12:00:00`);
  const chosen = new Date(`${value}T12:00:00`);
  const days = Math.round((chosen.getTime() - start.getTime()) / 86_400_000);
  if (days < 0 || days >= 7 * weeks) return null;
  return { week: Math.floor(days / 7) + 1, weekday: days % 7 };
}

/** Colunas da matriz: formatos (modelo iAgência). Reels e vídeo dividem a coluna. */
const FORMAT_COLUMNS: { key: string; label: string; formats: StudioFormat[] }[] = [
  { key: "carrossel", label: "Carrossel", formats: ["carrossel"] },
  { key: "reels", label: "Reels / Vídeo", formats: ["reels", "video"] },
  { key: "stories", label: "Stories", formats: ["stories"] },
  { key: "imagem", label: "Imagem única", formats: ["imagem"] },
];

function shortDate(weekStart: string, week: number, weekday: number): string {
  const [y, m, d] = opportunityDate(weekStart, week, weekday).split("-").map(Number);
  const date = new Date(y, m - 1, d);
  return `${WEEKDAY_LABEL[weekday].slice(0, 3)} ${pad(date.getDate())}/${pad(date.getMonth() + 1)}`;
}
const shiftMonth=(month:string,delta:number)=>isoDay(new Date(Number(month.slice(0,4)),Number(month.slice(5))-1+delta,1)).slice(0,7);
const hasContent = (op: Opportunity) => Boolean(op.script || op.visual_idea);

type Props = {
  canManage: boolean;
  /** Abre o cadastro canônico das premissas editoriais. */
  onOpenBrandProfile?: () => void;
  onCalendarChanged?: () => void;
};

/**
 * Matriz de Conteúdo (trazida da iAgência): a IA sugere oportunidades por plataforma, pilar e semanas (1 a 8; 4 por padrão),
 * a partir dos pilares do Perfil de Marca e do contexto da marca. A equipe edita, refina, seleciona e
 * descarta; as selecionadas vão para o Calendário como rascunho e seguem a aprovação de sempre.
 */
export default function ContentMatrix({ canManage: permittedManage, onOpenBrandProfile, onCalendarChanged }: Props) {
  const clientId = getActiveClientId();
  const userId = useWork()?.userId;
  const writeScope=(userId||"anonymous")+":"+clientId;
  const pointerKey = userId && clientId ? "mugo:matrix-selection:"+userId+":"+clientId : null;
  function readPointer(): {month:string;id?:string} | null {
    try {const raw=pointerKey && sessionStorage.getItem(pointerKey); const p=raw && JSON.parse(raw); return p && /^\d{4}-\d{2}$/.test(p.month) ? p : null;}catch{return null;}
  }
  function remember(month:string,id?:string) {
    try {if(pointerKey)sessionStorage.setItem(pointerKey,JSON.stringify({month,id}));}catch{/* optional preference */}
  }
  const [list, setList] = useState<MatrixSummary[]>([]);
  const [matrix, setMatrix] = useState<Matrix | null>(null);
  const [month, setMonth] = useState(()=>isoDay(new Date()).slice(0,7));
  const archived = matrix?.status === "arquivada";
  const canManage = permittedManage && !archived;

  const [profile, setProfile] = useState<BrandProfile | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [pendingCells,setPendingCells]=useState<Set<string>>(()=>new Set());
  const onCellPending=useCallback((key:string,pending:boolean)=>{
    setPendingCells(old=>{if(old.has(key)===pending)return old;const next=new Set(old);if(pending)next.add(key);else next.delete(key);return next;});
  },[]);
  const hasPendingCells=pendingCells.size>0;
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [platform, setPlatform] = useState<Platform | "todas">("todas");
  const [showDiscarded, setShowDiscarded] = useState(false);
  const [editing, setEditing] = useState<Opportunity | null>(null);
  const [weeks, setWeeks] = useState(4);
  const [start, setStart] = useState("");
  const [briefs, setBriefs] = useState<Brief[]>([]);
  const [briefMode, setBriefMode] = useState<"none" | "existing" | "direction">("none");
  // Tarefa do Kanban escolhida como insumo: a matriz gerada fica ligada a ela.
  const [pickingTask, setPickingTask] = useState(false);
  const [fromTask, setFromTask] = useState<{ id: string; title: string; deliverable: string } | null>(null);
  const [briefId, setBriefId] = useState("");
  const [direction, setDirection] = useState("");


  const run = useCallback(async <T,>(key: string, fn: () => Promise<T>, fallback: string): Promise<T | null> => {
    setBusy(key); setError(null); setNotice(null);
    try { const request=fn(); return await (/^(month|open:)/.test(key)?request:trackWrite(writeScope,request)); } catch (cause) { setError(message(cause, fallback)); return null; } finally { setBusy(null); }
  }, [writeScope]);

  const load = useCallback(async () => {
    setLoading(true); setError(null);
    try {
      await Promise.allSettled([...(matrixWrites.get(writeScope)||[])]);
      if(getActiveClientId()!==clientId)return;
      const url=new URL(window.location.href);
      const requested=url.searchParams.get("matriz");
      const opportunityId=url.searchParams.get("pauta");
      const previous=readPointer();
      const reference=previous?.month || isoDay(new Date()).slice(0,7);
      const [data, profile, briefData] = await Promise.all([listMatrices({month:reference,includeArchived:true}), getBrandProfile().catch(() => null), listBriefs().catch(() => null)]);
      if (getActiveClientId() !== clientId) return;
      setList(data.matrices || []);
      setProfile(profile?.profile || null);
      setBriefs((briefData?.briefs || []).filter((item) => item.status !== "arquivado"));
      // ?matriz=<id>: abre essa matriz (ex.: "Ir para o job" no detalhe da tarefa); senão, a mais recente.
      const firstId = requested || data.matrices?.find(m=>m.id===previous?.id)?.id || data.matrices?.find(m=>m.status!=="arquivada")?.id || data.matrices?.[0]?.id;
      if (firstId) {
        const opened = (await getMatrix(firstId)).matrix;
        if (getActiveClientId() !== clientId) return;
        const chosenMonth=requested ? opened.week_start.slice(0,7) : reference;
        if(chosenMonth!==reference){const other=await listMatrices({month:chosenMonth,includeArchived:true});if(getActiveClientId()!==clientId)return;setList([opened,...other.matrices.filter(m=>m.id!==opened.id)]);}
        else setList(l=>[opened,...l.filter(m=>m.id!==opened.id)]);
        setMatrix(opened); syncBriefControls(opened); setMonth(chosenMonth); remember(chosenMonth,opened.id);
        // Deep links are one-shot; leave other query parameters for their own consumers.
        const currentUrl=new URL(window.location.href);
        if(requested && currentUrl.searchParams.get("matriz")===requested){
          currentUrl.searchParams.delete("matriz");currentUrl.searchParams.delete("pauta");
          window.history.replaceState(window.history.state,"",currentUrl);
        }
        const opportunity = opened.opportunities.find((item) => item.id === opportunityId);
        if (opportunity) setEditing(opportunity);
      } else { setMatrix(null); setMonth(reference); remember(reference); setStart(reference===isoDay(new Date()).slice(0,7)?"":reference+"-01"); }
    } catch (cause) { setError(message(cause, "Não foi possível carregar a matriz.")); }
    finally { setLoading(false); }
  }, [clientId,pointerKey,writeScope]);
  useEffect(() => { void load(); }, [load]);
  // Perfil salvo na aba Calendário (ou em outra tela): usa o novo na hora, sem recarregar a página.
  useEffect(() => {
    const onSaved = (event: Event) => {
      const next = (event as CustomEvent<BrandProfile>).detail;
      if (next) setProfile(next); else void getBrandProfile().then((r) => setProfile(r?.profile || null)).catch(() => undefined);
    };
    const onFocus = () => { void getBrandProfile().then((r) => { if (getActiveClientId() === clientId) setProfile(r?.profile || null); }).catch(() => undefined); };
    window.addEventListener(BRAND_PROFILE_SAVED, onSaved);
    window.addEventListener("focus", onFocus);
    return () => { window.removeEventListener(BRAND_PROFILE_SAVED, onSaved); window.removeEventListener("focus", onFocus); };
  }, [clientId]);

  async function createContent(op: Opportunity, instruction?: string) {
    const r = await run(`c:${op.id}`, () => createOpportunityContent(op.matrix_id, op.id, instruction), "Não foi possível criar o conteúdo.");
    if (r && r.opportunity.manual_reason) {
      // Sem IA: nada foi alterado; a pauta abre para escrever gancho, legenda e roteiro à mão.
      const plain = { ...r.opportunity, manual: undefined, manual_reason: undefined };
      setEditing(plain); setNotice(`${r.opportunity.manual_reason} Escreva o conteúdo desta pauta no editor.`);
      return;
    }
    if (r) { replace(r.opportunity); setEditing((current) => (current && current.id === op.id ? r.opportunity : current)); }
  }
  const replace = (op: Opportunity) => setMatrix((m) => (m?.id === op.matrix_id ? { ...m, approval_status:"rascunho", opportunities: m.opportunities.map((o) => (o.id === op.id ? op : o)) } : m));

  function syncBriefControls(opened: Matrix) {
    setWeeks(matrixWeeks(opened)); setStart(opened.week_start || "");
    if (opened.brief_id) { setBriefMode("existing"); setBriefId(opened.brief_id); setDirection(""); }
    else if (opened.focus) { setBriefMode("direction"); setDirection(opened.focus); setBriefId(""); }
    else { setBriefMode("none"); setBriefId(""); setDirection(""); }
  }

  async function chooseMonth(value: string) {
    if (!value) return;
    const r=await run("month",()=>listMatrices({month:value,includeArchived:true}),"Não foi possível consultar o mês.");
    if (!r || getActiveClientId()!==clientId) return;
    setMonth(value); setList(r.matrices||[]); setEditing(null);
    const first=r.matrices?.find(m=>m.status!=="arquivada")||r.matrices?.[0];
    if(first) { remember(value,first.id); setMatrix(null); await open(first.id,value); }
    else {remember(value);setMatrix(null);setStart(value===isoDay(new Date()).slice(0,7)?"":value+"-01");setWeeks(4);setBriefMode("none");setBriefId("");setDirection("");setFromTask(null);}
  }
  async function generate(manual = false) {
    const input = { ...(manual ? { manual: true } : {}), ...(weeks === 4 ? {} : { weeks }), ...(start ? { start } : {}),
      ...(briefMode === "existing" && briefId ? { brief_id: briefId } : {}),
      ...(briefMode === "direction" && direction.trim() ? { focus: direction.trim() } : {}) };
    const r = await run(manual ? "manual" : "generate", () => createMatrix(input), "Não foi possível criar a matriz.");
    if (r) {
      if (getActiveClientId() !== clientId) return;
      const chosen=start?start.slice(0,7):r.matrix.week_start.slice(0,7);
      setMatrix(r.matrix); syncBriefControls(r.matrix); setMonth(chosen); remember(chosen,r.matrix.id); setPlatform("todas");
      // Reload the complete month instead of mixing historical and new results.
      try{const fresh=await listMatrices({month:chosen,includeArchived:true});if(getActiveClientId()===clientId)setList([r.matrix,...fresh.matrices.filter(m=>m.id!==r.matrix.id)]);}catch{/* returned matrix is already persisted */}
      setNotice("Matriz salva automaticamente. Você pode voltar a ela pelo mês.");
      setList((l) => [r.matrix, ...l.filter((x) => x.id !== r.matrix.id)]);
      if (fromTask && getActiveClientId()===clientId) {
        const task = fromTask;
        setFromTask(null);
        try {
          await linkTaskWork(task.id, { module: "social_media", record_id: r.matrix.id, deliverable: task.deliverable || "Matriz de conteúdo" });
          setNotice(`Matriz criada a partir da tarefa "${task.title}" e ligada a ela.`);
        } catch { setNotice("Matriz gerada. Não foi possível ligar à tarefa agora."); }
      }
    }
  }

  async function open(id: string, reference=month) {
    const r = await run(`open:${id}`, () => getMatrix(id), "Não foi possível abrir a matriz.");
    if (r && getActiveClientId()===clientId) { setMatrix(r.matrix); syncBriefControls(r.matrix); setPlatform("todas"); remember(reference,r.matrix.id); }
  }

  async function completeMissing() {
    if (!matrix) return;
    const r = await run("complete", () => completeMatrix(matrix.id), "Não foi possível gerar as pautas restantes.");
    if (r) { setMatrix(r.matrix); setNotice(`${Math.max(0, (r.matrix.generated_count || 0) - (matrix.generated_count || 0))} pauta(s) nova(s) adicionada(s); as anteriores foram preservadas.`); }
  }

  async function saveBriefingLink() {
    if (!matrix) return;
    const input = briefMode === "existing" ? { brief_id: briefId || null }
      : briefMode === "direction" ? { focus: direction.trim() || null }
        : { brief_id: null, focus: null };
    const r = await run("briefing", () => updateMatrixBriefing(matrix.id, input), "Não foi possível atualizar o direcionamento.");
    if (r) { setMatrix(r.matrix); syncBriefControls(r.matrix); setNotice("Direcionamento da matriz atualizado."); }
  }

  async function savePeriod() {
    if (!matrix || !start) return;
    const r = await run("period", () => updateMatrixPeriod(matrix.id, { weeks, start }), "Não foi possível atualizar o período.");
    if (r) { setMatrix(r.matrix); syncBriefControls(r.matrix); setNotice("Período da matriz atualizado; as pautas foram preservadas."); remember(month,r.matrix.id); }
  }

  async function submitApproval() {
    if (!matrix || hasPendingCells || editing) return;
    const r = await run("approval", () => submitMatrixApproval(matrix.id), "Não foi possível enviar para aprovação interna.");
    if (r) { setMatrix(r.matrix); setNotice(`Matriz v${r.matrix.approval_version || 1} enviada para aprovação interna.`); }
  }

  async function setStatus(op: Opportunity, status: "sugerida" | "selecionada" | "descartada") {
    const r = await run(`s:${op.id}`, () => updateOpportunity(op.matrix_id, op.id, { status }), "Não foi possível atualizar.");
    if (r) replace(r.opportunity);
  }

  const visible = useMemo(() => (matrix?.opportunities || []).filter((o) =>
    (platform === "todas" || o.platform === platform) && (showDiscarded || o.status !== "descartada")), [matrix, platform, showDiscarded]);
  const exported = (matrix?.opportunities || []).filter((o) => o.status === "exportada").length;
  const discarded = (matrix?.opportunities || []).filter((o) => o.status === "descartada").length;
  const rows = useMemo(() => {
    if (!matrix) return [];
    const platforms = matrix.platforms.filter((item) => platform === "todas" || item === platform);
    const pillars = [...new Set([...(matrix.pillars || []).map((item) => item.name), ...visible.map((item) => item.pillar)])];
    return platforms.flatMap((rowPlatform) => pillars.map((pillar) => ({ platform: rowPlatform, pillar })));
  }, [matrix, platform, visible]);
  /** Envia ao Calendário como rascunho. Repetir não duplica (o servidor guarda a pauta de cada oportunidade). */
  async function exportIds(ids: string[], key = "export") {
    if (!matrix || !ids.length) return;
    const r = await run(key, () => matrixToCalendar(matrix.id, ids), "Não foi possível enviar ao Calendário.");
    if (r) {
      setMatrix(r.matrix);
      onCalendarChanged?.();
      if (r.pending_links?.length) {
        setError("A pauta está no Calendário, mas o vínculo com a tarefa não foi confirmado. Use ‘Revisar vínculo’ na pauta para tentar novamente.");
        return;
      }
      setNotice(r.created
        ? `${r.created} conteúdo(s) no Calendário como rascunho${r.already ? ` (${r.already} já estavam lá)` : ""}. Abra o post no Calendário para anexar a arte e mandar para aprovação.`
        : "Esses conteúdos já estavam no Calendário.");
    }
  }
  const pending = (items: Opportunity[]) => items.filter((o) => o.status !== "descartada" && o.status !== "exportada").map((o) => o.id);

  async function copyText(op: Opportunity) {
    const text = [op.title, op.hook, op.caption_draft].filter(Boolean).join("\n\n");
    try { await navigator.clipboard.writeText(text); setNotice("Texto copiado."); } catch { /* segue na tela */ }
  }

  const newOpportunity = (rowPlatform: Platform, pillar: string, format: StudioFormat): Opportunity | null => matrix ? {
    id: NEW_OPPORTUNITY_ID, matrix_id: matrix.id, platform: rowPlatform, pillar, week: 1, weekday: 2,
    format, title: "", hook: null, angle: null, caption_draft: null, rationale: null,
    status: "sugerida", edited: true, position: matrix.opportunities.length, calendar_item_id: null, guard: [] } : null;

  const counts = (p: Platform) => (matrix?.opportunities || []).filter((o) => o.platform === p && o.status !== "descartada").length;
  const pillars = (profile?.pillars || []).map((pillar) => pillar.name).filter(Boolean);
  const missingProfile = [!pillars.length ? "pilares editoriais" : "", !(profile?.editorial_platforms || []).length ? "plataformas" : ""].filter(Boolean);

  const period = matrix ? `${weekRange(matrix.week_start, 1).slice(0, 5)} a ${weekRange(matrix.week_start, matrixWeeks(matrix)).slice(-5)} · ${matrixWeeks(matrix)} semana${matrixWeeks(matrix) > 1 ? "s" : ""}` : "";
  const activeCount = (matrix?.opportunities || []).filter((op) => op.status !== "descartada").length;

  return <section className="matrixPanel" aria-label="Matriz de conteúdo">
    <div className="matrixTop">
      <div className="matrixTopInfo">
        {matrix ? <>
          <p className="matrixPeriod">{period}</p>
          <ul className="matrixStats" aria-label="Resumo da matriz">
            <li><b>{matrix.pillars.length}</b> pilares</li>
            <li><b>{activeCount}</b> oportunidades</li>
            <li><b>{exported}</b> no Calendário</li>
          </ul>
        </> : <p className="matrixIntro">Planeje à mão ou gere sugestões com IA. Edite as células e envie ao Calendário somente o que escolher.</p>}
      </div>
      <div className="matrixMonthNav" aria-label="Mês da matriz">
          <button type="button" className="ds-button" aria-label="Mês anterior da matriz" disabled={Boolean(busy)||loading||Boolean(editing)||hasPendingCells} onClick={()=>void chooseMonth(shiftMonth(month,-1))}>‹</button>
          <strong>{new Date(month+"-02T12:00:00").toLocaleDateString("pt-BR",{month:"long",year:"numeric"}).replace(" de "," ")}</strong>
          <button type="button" className="ds-button" aria-label="Próximo mês da matriz" disabled={Boolean(busy)||loading||Boolean(editing)||hasPendingCells} onClick={()=>void chooseMonth(shiftMonth(month,1))}>›</button>
        </div>
      <div className="matrixTopActions">
        {list.length > 1 ? <label className="matrixPick"><span>Matriz</span><select value={matrix?.id || ""} disabled={Boolean(busy)||loading||Boolean(editing)||hasPendingCells} onChange={(e) => void open(e.target.value)}>
          {list.map((m) => <option key={m.id} value={m.id}>{weekRange(m.week_start, 1).slice(0, 5)} a {weekRange(m.week_start, matrixWeeks(m)).slice(-5)} · {m.platforms.map((p) => PLATFORM_LABEL[p]).join(", ")}{m.status==="arquivada"?" · Arquivada":""}</option>)}
        </select></label> : null}
        {permittedManage ? <details className="matrixPeriodSettings"><summary>Período</summary><div className="matrixPeriodOptions">
        {permittedManage ? <label className="matrixPick"><span>Período</span><select aria-label="Semanas da nova matriz" value={weeks} disabled={Boolean(busy)}
          onChange={(e) => setWeeks(Number(e.target.value))}>{[1, 2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n} semana{n > 1 ? "s" : ""}</option>)}</select></label> : null}
        {permittedManage ? <label className="matrixPick"><span>Início</span><input aria-label="Início do período da nova matriz" type="date" value={start} disabled={Boolean(busy)}
          onChange={(e) => setStart(e.target.value)} /></label> : null}
        {canManage && matrix ? <button type="button" className="ds-button" disabled={Boolean(busy) || !start} onClick={() => void savePeriod()}>
          {busy === "period" ? "Salvando período…" : "Salvar período"}</button> : null}
        </div></details> : null}
        {permittedManage ? <button type="button" className={`ds-button${matrix ? "" : " is-primary"}`} disabled={Boolean(busy) || hasPendingCells || Boolean(editing) || Boolean(missingProfile.length)} onClick={() => void generate()}>
          {busy === "generate" ? "Gerando…" : matrix ? "Gerar nova matriz com IA" : "Gerar com IA"}</button> : null}
        {permittedManage ? <button type="button" className="ds-button" disabled={Boolean(busy) || hasPendingCells || Boolean(editing) || Boolean(missingProfile.length)} onClick={() => void generate(true)}>{busy === "manual" ? "Criando matriz…" : "Nova matriz em branco"}</button> : null}
        {canManage && matrix ? <button type="button" className="ds-button is-primary" disabled={Boolean(busy) || hasPendingCells || Boolean(editing) || matrix.approval_status==="em_revisao" || !pending(visible).length} onClick={() => void exportIds(pending(visible))}
          title="Os conteúdos visíveis que ainda não estão no Calendário viram rascunho">
          {busy === "export" ? "Enviando…" : `Enviar ${platform === "todas" ? "tudo" : PLATFORM_LABEL[platform]} ao Calendário (${pending(visible).length})`}</button> : null}
      </div>
    </div>
    {canManage ? <details className="matrixAdvanced"><summary>Direcionamento e vínculos (opcional)</summary><div className="matrixBriefSetup" aria-label="Direcionamento da matriz">
      <label className="matrixPick"><span>Insumo da geração</span><select aria-label="Briefing da matriz" value={briefMode} disabled={Boolean(busy)}
        onChange={(e) => setBriefMode(e.target.value as "none" | "existing" | "direction")}>
        <option value="none">Sem briefing</option><option value="existing">Briefing existente</option><option value="direction">Novo direcionamento</option>
      </select></label>
      {briefMode === "existing" ? <label className="matrixPick is-wide"><span>Briefing cadastrado</span><select value={briefId} disabled={Boolean(busy)} onChange={(e) => setBriefId(e.target.value)}>
        <option value="">Selecione…</option>{briefs.map((item) => <option key={item.id} value={item.id}>{item.brief?.title || item.request}</option>)}
      </select></label> : null}
      {briefMode === "direction" ? <label className="matrixPick is-wide"><span>Orientação específica</span><textarea value={direction} maxLength={1000} disabled={Boolean(busy)}
        placeholder="Campanha, datas, lançamento, público, prioridades e o que não comunicar" onChange={(e) => setDirection(e.target.value)} /></label> : null}
      {matrix ? <button type="button" className="ds-button" disabled={Boolean(busy) || (briefMode === "existing" && !briefId) || (briefMode === "direction" && !direction.trim())}
        onClick={() => void saveBriefingLink()}>{busy === "briefing" ? "Salvando…" : briefMode === "none" ? "Remover vínculo" : "Atualizar vínculo"}</button> : null}
      <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => setPickingTask((v) => !v)}>Selecionar tarefa do Kanban</button>
      {fromTask ? <p className="matrixHint">Insumo: tarefa “{fromTask.title}”. A próxima matriz gerada fica ligada a ela. <button type="button" className="ds-link is-quiet" onClick={() => setFromTask(null)}>Tirar</button></p> : null}
      <p className="matrixHint">O briefing orienta a IA e fica vinculado à nova matriz. Trocar ou remover exige escolher outra opção antes de gerar.</p>
      {pickingTask ? <KanbanTaskStart module="social_media" onCancel={() => setPickingTask(false)}
        actions={(ctx, deliverable) => <div className="kwActions">
          <button type="button" className="ds-button is-primary" onClick={() => {
            if (ctx.brief_id) { setBriefMode("existing"); setBriefId(ctx.brief_id); }
            else { setBriefMode("direction"); setDirection(taskDirection(ctx, deliverable)); }
            setFromTask({ id: ctx.task.id, title: ctx.task.title, deliverable }); setPickingTask(false);
          }}>Usar o briefing desta tarefa</button>
          <small className="matrixHint">Crie uma matriz em branco ou gere com IA. A matriz fica ligada à tarefa.</small>
        </div>} /> : null}
    </div></details> : null}
    {error ? <div className="ds-notice is-negative" role="alert"><p className="ds-noticeTitle">{error}</p></div> : null}
    {notice ? <div className="ds-notice is-positive" role="status"><p className="ds-noticeTitle">{notice}</p></div> : null}
    {busy === "generate" ? <div className="ds-notice" role="status"><p className="ds-noticeTitle">Montando a matriz com os pilares e os dados da marca… pode levar até 3 minutos.</p></div> : null}
    {loading ? <p className="matrixMuted">Carregando…</p> : null}
    {!loading && !error && !matrix ? <div className="studioEmpty"><p>Nenhuma matriz neste período.{canManage ? <> Crie uma matriz em branco ou use a IA.</> : null}</p>
      {missingProfile.length ? <p className="libHint">Falta configurar {missingProfile.join(" e ")} no Perfil da marca.
        {onOpenBrandProfile ? <> <button type="button" className="studioLink" onClick={onOpenBrandProfile}>Abrir Perfil da marca</button></> : null}</p> : null}</div> : null}

    {matrix ? <>
      {(matrix.brief_snapshot || matrix.focus) ? <div className="matrixLinkedBrief">
        <span>Direcionamento vinculado</span>
        <b>{matrix.brief_snapshot?.title || "Orientação específica"}</b>
        <p>{matrix.brief_snapshot?.summary || matrix.focus}</p>
      </div> : null}
      {(matrix.missing_count || 0) > 0 ? <div className="ds-notice is-warning" role="status"><p className="ds-noticeTitle">
        Foram criadas {matrix.generated_count || activeCount} de {matrix.target_count} pautas. Faltam {matrix.missing_count}.</p>
        {canManage ? <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => void completeMissing()}>
          {busy === "complete" ? "Gerando restantes…" : `Gerar somente as ${matrix.missing_count} restantes`}</button> : null}
      </div> : null}
      {matrix.summary || (matrix.notes || []).length ? <div className="matrixBrief">
        {matrix.summary ? <div className="matrixSummary"><span>Direção do mês</span><p>{matrix.summary}</p></div> : null}
        {(matrix.notes || []).length ? <ul className="matrixNotes">{(matrix.notes || []).map((n) => <li key={n}>{n}</li>)}</ul> : null}
      </div> : null}

      <section className="tacticalMatrix" aria-label="Matriz Tática de Conteúdo">
        <div className="tacticalPlatforms" role="tablist" aria-label="Plataforma">
          <button type="button" role="tab" aria-selected={platform === "todas"} className={platform === "todas" ? "is-active" : ""} disabled={hasPendingCells||Boolean(busy)} onClick={() => setPlatform("todas")}>Todas</button>
          {PLATFORM_ORDER.filter((p) => matrix.platforms.includes(p)).map((p) => <button key={p} type="button" role="tab" aria-selected={platform === p}
            className={platform === p ? "is-active" : ""} disabled={hasPendingCells||Boolean(busy)} onClick={() => setPlatform(p)}>{PLATFORM_LABEL[p]}<span>{counts(p)}</span></button>)}
          <label className="tacticalDiscarded"><input type="checkbox" checked={showDiscarded} onChange={(e) => setShowDiscarded(e.target.checked)} />Mostrar descartadas{discarded ? ` (${discarded})` : ""}</label>
        </div>

        <p className="matrixHint">Escreva diretamente nas células. Abra os detalhes quando precisar de legenda, roteiro ou imagem.</p>
        <div className="matrixGridWrap"><table className="matrixGrid tacticalGrid">
          <thead><tr><th scope="col">Canal</th><th scope="col">Pilar</th>
            {FORMAT_COLUMNS.map((col) => <th key={col.key} scope="col">{col.label}</th>)}</tr></thead>
          {matrix.platforms.filter((p) => platform === "todas" || p === platform).map((rowPlatform) => {
            const pillarRows = rows.filter((row) => row.platform === rowPlatform);

            return <tbody key={rowPlatform} className={`tacticalGroup is-${rowPlatform}`}>{pillarRows.map((row) => <tr key={`${row.platform}:${row.pillar}`}>
              <th scope="row" className="tacticalChannel">
                <span className={`studioChip is-platform is-${rowPlatform}`}>{PLATFORM_LABEL[rowPlatform]}</span>
              </th>
              <th scope="row" className="tacticalPillar">{row.pillar}</th>
              {FORMAT_COLUMNS.map((col) => {
                const supported = col.formats.filter((f) => PLATFORM_FORMATS[row.platform].includes(f));
                if (!supported.length) return <td key={col.key} className="is-unavailable" aria-label={`${PLATFORM_LABEL[row.platform]} não tem ${col.label}`}><span className="matrixNa">—</span></td>;
                const cell = visible.filter((o) => o.platform === row.platform && o.pillar === row.pillar && col.formats.includes(o.format))
                  .sort((a, b) => a.week * 7 + a.weekday - (b.week * 7 + b.weekday));
                return <td key={col.key}>{cell.map((op) =>
                  <OpportunityCard key={op.id} op={op} weekStart={matrix.week_start} busy={busy} canManage={canManage} onEdit={() => {if(!hasPendingCells&&!busy)setEditing(op);}} onPending={onCellPending} onStatus={(status) => void setStatus(op, status)}
                    onCopy={() => void copyText(op)} onExport={() => {if(!hasPendingCells&&matrix.approval_status!=="em_revisao")void exportIds([op.id], `export:${op.id}`);}}
                    onCreate={() => void createContent(op)}
                    onTitle={async (title) => { if(getActiveClientId()!==clientId)return false; const result = await run(`e:${op.id}`, () => updateOpportunity(op.matrix_id, op.id, { title }), "Não foi possível salvar a pauta."); if (result) replace(result.opportunity); return Boolean(result); }} />)}
                  {canManage && !cell.length ? <NewCell key={matrix.id+":"+row.platform+":"+row.pillar+":"+col.key} cellKey={matrix.id+":"+row.platform+":"+row.pillar+":"+col.key} onPending={onCellPending} disabled={Boolean(busy)} label={`${col.label} em ${PLATFORM_LABEL[row.platform]}, ${row.pillar}`} onSave={async (title) => {
                    if(getActiveClientId()!==clientId)return false;
                    const draft = newOpportunity(row.platform, row.pillar, supported[0]);
                    if (!draft) return false;
                    const result = await run("new-cell", () => addOpportunity(draft.matrix_id, { platform: draft.platform, pillar: draft.pillar, format: draft.format, week: draft.week, weekday: draft.weekday, title, hook: null, angle: null, caption_draft: null, rationale: null }), "Não foi possível salvar a pauta.");
                    if (result) setMatrix((current) => current?.id === draft.matrix_id ? { ...current, approval_status:"rascunho", opportunities: [...current.opportunities, result.opportunity] } : current);
                    return Boolean(result);
                  }} /> : null}
                  {canManage ? <button type="button" className="matrixCellAdd" aria-label={`Adicionar ${col.label} em ${PLATFORM_LABEL[row.platform]}, ${row.pillar}`}
                    disabled={hasPendingCells||Boolean(busy)} onClick={() => setEditing(newOpportunity(row.platform, row.pillar, supported[0]))}>+</button> : null}</td>;
              })}
            </tr>)}</tbody>;
          })}
        </table></div>
        {canManage && rows.length ? <div className="matrixAddRow"><button type="button" className="ds-button" disabled={Boolean(busy)||hasPendingCells} onClick={() => { const row = rows[0]; setEditing(newOpportunity(row.platform, row.pillar, PLATFORM_FORMATS[row.platform][0])); }}>+ Adicionar pauta</button></div> : null}
        {!rows.length ? <div className="studioEmpty is-slim"><p>Nenhuma oportunidade nesta plataforma.</p></div> : null}
      </section>

      <div className="matrixWorkflowActions" aria-live="polite">
        <span className="matrixHint">{archived ? "Matriz arquivada · consulta preservada" : hasPendingCells ? "Salvando edições…" : "Matriz salva no servidor"} · {matrix.approval_status==="em_revisao"?"Em aprovação interna":matrix.approval_status==="aprovada"?"Aprovada internamente":matrix.approval_status==="ajuste_solicitado"?"Ajuste solicitado":"Rascunho"}</span>
        {canManage && matrix.approval_status!=="em_revisao" && matrix.approval_status!=="aprovada" ? <button type="button" className="ds-button is-primary" disabled={Boolean(busy)||hasPendingCells||Boolean(editing)||!activeCount} onClick={()=>void submitApproval()}>{busy==="approval"?"Enviando…":"Enviar para Aprovação Interna"}</button> : null}
      </div>
    </> : null}

    <OpportunityDrawer key={editing?.id || "none"} op={editing} busy={busy} canManage={canManage} pillars={[...new Set([...(matrix?.pillars || []).map((p) => p.name), ...pillars])]}
      platforms={matrix?.platforms || PLATFORM_ORDER} weekStart={matrix?.week_start || ""} weeks={matrixWeeks(matrix)} isNew={editing?.id === NEW_OPPORTUNITY_ID} onClose={() => setEditing(null)}
      onSave={async (patch, close = true) => {
        if (!editing || getActiveClientId()!==clientId) throw new Error("Empresa alterada.");
        if (editing.id === NEW_OPPORTUNITY_ID) {
          const draft = { ...editing, ...patch };
          const input: OpportunityCreate = { platform: draft.platform, pillar: draft.pillar, week: draft.week, weekday: draft.weekday,
            format: draft.format, title: draft.title, hook: draft.hook, angle: draft.angle,
            caption_draft: draft.caption_draft, rationale: draft.rationale, script: draft.script || null, visual_idea: draft.visual_idea || null };
          const r = await run(`e:${NEW_OPPORTUNITY_ID}`, () => addOpportunity(editing.matrix_id, input), "Não foi possível acrescentar a oportunidade.");
          if (r) { setMatrix((current) => current?.id===editing.matrix_id ? { ...current, approval_status:"rascunho", opportunities: [...current.opportunities, r.opportunity] } : current); setEditing(close?null:r.opportunity); } else throw new Error("Não foi possível salvar.");
        } else {
          const r = await run(`e:${editing.id}`, () => updateOpportunity(editing.matrix_id, editing.id, patch), "Não foi possível salvar.");
          if (r) { replace(r.opportunity); setEditing(close ? null : r.opportunity); } else throw new Error("Não foi possível salvar.");
        }
      }}
      onRefine={async (instruction) => {
        if (!editing) return;
        const r = await run(`r:${editing.id}`, () => refineOpportunity(editing.matrix_id, editing.id, instruction), "Não foi possível refinar.");
        if (r) { replace(r.opportunity); setEditing(r.opportunity); }
      }} onCreate={async (instruction) => { if (editing) await createContent(editing, instruction); }} onDelete={async () => {
        if (!editing || editing.id === NEW_OPPORTUNITY_ID) { setEditing(null); return; }
        if (!window.confirm("Excluir esta oportunidade da matriz?")) return;
        const r = await run(`d:${editing.id}`, () => deleteOpportunity(editing.matrix_id, editing.id), "Não foi possível excluir a oportunidade.");
        if (r) { setMatrix((current) => current ? { ...current, approval_status:"rascunho", opportunities: current.opportunities.filter((op) => op.id !== editing.id) } : current); setEditing(null); }
      }} />
  </section>;
}

function OpportunityCard({ op, weekStart, busy, canManage, onEdit, onStatus, onTitle, onCopy, onExport, onCreate, onPending }: {
  op: Opportunity; weekStart: string; busy: string | null; canManage: boolean; onEdit: () => void; onStatus: (s: "sugerida" | "selecionada" | "descartada") => void;
  onPending:(key:string,pending:boolean)=>void; onTitle: (title: string) => Promise<boolean>; onCopy: () => void; onExport: () => void; onCreate: () => void;
}) {
  const locked = op.status === "exportada";
  return <article className={`matrixCard tacticalCell is-${op.status}`} aria-label={op.title}>
    <header>
      <small className="matrixDate" title="Data sugerida para publicar">{shortDate(weekStart, op.week, op.weekday)}</small>
      {op.format === "video" ? <span className="studioChip">{STUDIO_FORMATS[op.format]}</span> : null}
      <span className="tacticalCellActions">
        <button type="button" title="Copiar" aria-label={`Copiar ${op.title}`} onClick={onCopy}>⧉</button>
        <button type="button" title="Legenda, roteiro e detalhes" aria-label={`Detalhes de ${op.title}`} onClick={onEdit}>✎</button>
        {canManage && !locked && op.status !== "descartada" ? <button type="button" title="Enviar ao Calendário" aria-label={`Enviar ${op.title} ao Calendário`}
          disabled={Boolean(busy)} onClick={onExport}><Send className="uiGlyph" size={14} aria-hidden="true" /></button> : null}
      </span>
    </header>
    {canManage ? <InlineTitle key={op.title} op={op} disabled={Boolean(busy)} onSave={onTitle} onPending={onPending}/>
      : <p className="matrixCardText">{op.title}</p>}
    {op.guard?.length ? <p className="clipWarn"><TriangleAlert className="uiGlyph" size={14} aria-hidden="true" /> {op.guard[0].fix}</p> : null}
    {hasContent(op) ? <button type="button" className="matrixContentReady" onClick={onEdit}>✓ Legenda, roteiro e ideia de imagem</button>
      : canManage && op.status !== "exportada" && op.status !== "descartada"
        ? <button type="button" className="matrixCreate" disabled={Boolean(busy)} onClick={onCreate}>{busy === `c:${op.id}` ? "Criando…" : <><Sparkles className="uiGlyph" size={14} aria-hidden="true" /> Criar conteúdo</>}</button> : null}
    <footer>
      {locked ? <><span className="studioChip is-on">✓ No Calendário</span>{canManage ? <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={onExport}>Revisar vínculo</button> : null}</> : canManage ? <>

        {op.status === "descartada"
          ? <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={() => onStatus("sugerida")}>Recuperar</button>
          : <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={() => onStatus("descartada")}>Descartar</button>}
      </> : null}
    </footer>
  </article>;
}

/** Save cell text after typing stops, on blur, or on SPA unmount.
 * No content is cached in browser storage. Failed writes retain the field and
 * remain visibly pending; they are not blindly retried on unmount. */
function useCellSave(key:string,initial:string,onSave:(value:string)=>Promise<boolean>,onPending:(key:string,pending:boolean)=>void,disabled:boolean){
  const [value,setValue]=useState(initial);
  const [failed,setFailed]=useState(false);
  const saved=useRef(initial);
  const current=useRef(initial);
  const saving=useRef(false);
  const timer=useRef<number|undefined>(undefined);
  const callbacks=useRef({onSave,onPending,disabled});
  callbacks.current={onSave,onPending,disabled};
  const failedRef=useRef(false);
  const active=useRef(true);
  async function flush(){
    window.clearTimeout(timer.current);
    const next=current.current.trim();
    if(!next || next===saved.current || saving.current)return;
    saving.current=true;
    try{
      if(await callbacks.current.onSave(next)){
        saved.current=next;failedRef.current=false;
        if(active.current){setFailed(false);callbacks.current.onPending(key,current.current.trim()!==saved.current);}
      }else{failedRef.current=true;if(active.current)setFailed(true);}
    }catch{failedRef.current=true;if(active.current)setFailed(true);}
    finally{saving.current=false;}
  }
  function change(next:string){
    current.current=next;setValue(next);setFailed(false);failedRef.current=false;
    window.clearTimeout(timer.current);
    callbacks.current.onPending(key,Boolean(next.trim()&&next.trim()!==saved.current));
    if(next.trim()&&next.trim()!==saved.current)timer.current=window.setTimeout(()=>void flush(),900);
  }
  useEffect(()=>{
    active.current=true;
    const guard=(event:BeforeUnloadEvent)=>{if(current.current.trim()&&current.current.trim()!==saved.current){event.preventDefault();event.returnValue="";}};
    window.addEventListener("beforeunload",guard);
    return ()=>{
      active.current=false;window.clearTimeout(timer.current);window.removeEventListener("beforeunload",guard);
      callbacks.current.onPending(key,false);
      if(!failedRef.current&&!callbacks.current.disabled)void flush();
    };
  },[key]);
  return {value,change,flush,failed};
}
function NewCell({ disabled,label,onSave,cellKey,onPending }: { disabled:boolean; label:string; onSave:(title:string)=>Promise<boolean>;cellKey:string;onPending:(key:string,pending:boolean)=>void }) {
  const {value,change,flush,failed}=useCellSave(cellKey,"",onSave,onPending,disabled);
  return <><textarea className="matrixCellEditor matrixEmptyEditor" aria-label={`Escrever pauta: ${label}`} placeholder="—" rows={3} maxLength={200}
    value={value} disabled={disabled} onChange={e=>change(e.target.value)} onBlur={()=>void flush()}
    onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();e.currentTarget.blur();}}}/>
    {failed?<button type="button" className="ds-link" onClick={()=>void flush()}>Tentar salvar novamente</button>:null}</>;
}
function InlineTitle({op,disabled,onSave,onPending}:{op:Opportunity;disabled:boolean;onSave:(title:string)=>Promise<boolean>;onPending:(key:string,pending:boolean)=>void}){
  const {value,change,flush,failed}=useCellSave(op.id,op.title,onSave,onPending,disabled);
  const ref=useRef<HTMLTextAreaElement>(null);
  useEffect(()=>{const el=ref.current;if(el){el.style.height="auto";el.style.height=el.scrollHeight+"px";}},[value]);
  return <><textarea ref={ref} className="matrixCellEditor" aria-label={`Editar texto da pauta ${op.title}`} rows={3} maxLength={200}
    value={value} disabled={disabled} title="Salva automaticamente" onChange={e=>change(e.target.value)} onBlur={()=>{if(!value.trim())change(op.title);else void flush();}}
    onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();e.currentTarget.blur();}if(e.key==="Escape"){change(op.title);e.currentTarget.blur();}}}/>
    {failed?<button type="button" className="ds-link" onClick={()=>void flush()}>Tentar salvar novamente</button>:null}</>;
}

function OpportunityDrawer({ op, busy, canManage, pillars, platforms, weekStart, weeks = 4, isNew, onClose, onSave, onRefine, onCreate, onDelete }: {
  op: Opportunity | null; busy: string | null; canManage: boolean; pillars: string[]; platforms: Platform[];
  weekStart: string; weeks?: number; isNew: boolean; onClose: () => void; onSave: (patch: OpportunityPatch, close?: boolean) => Promise<void>;
  onRefine: (instruction: string) => Promise<void>; onCreate: (instruction: string) => Promise<void>; onDelete: () => Promise<void>;
}) {
  // O componente é recriado (key) a cada oportunidade aberta ou refinada: o rascunho nasce dela.
  const [draft, setDraft] = useState<Opportunity | null>(op);
  const [ask, setAsk] = useState("");
  const locked = !op || op.status === "exportada" || !canManage;
  const formats = draft ? PLATFORM_FORMATS[draft.platform] : [];
  const set = (patch: Partial<Opportunity>) => setDraft((d) => (d ? { ...d, ...patch } : d));
  const changed: OpportunityPatch = {};
  if (draft && op) (["platform", "pillar", "week", "weekday", "format", "title", "hook", "angle", "caption_draft", "rationale", "script", "visual_idea"] as const).forEach((k) => {
    if (draft[k] !== op[k]) (changed as Record<string, unknown>)[k] = draft[k] ?? "";
  });
  const dirty = Object.keys(changed).length > 0;
  const savingRef = useRef(false);
  const [saveError,setSaveError] = useState(false);
  useEffect(()=>{setDraft(op);setSaveError(false);},[op]);
  useEffect(()=>{
    if (!dirty || locked) return;
    const guard=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue="";};
    window.addEventListener("beforeunload",guard);
    return ()=>window.removeEventListener("beforeunload",guard);
  },[dirty,locked]);
  async function saveDraft(close: boolean) {
    if (savingRef.current || busy || locked || !draft?.title.trim()) return;
    savingRef.current = true;
    setSaveError(false);
    try { await onSave(changed,close); } catch {setSaveError(true);} finally {savingRef.current=false;}
  }
  const latest=useRef({dirty,locked,saveError,valid:false,saveDraft});
  latest.current={dirty,locked,saveError,valid:Boolean(draft?.title.trim()),saveDraft};
  useEffect(()=>()=>{const last=latest.current;if(last.dirty&&!last.locked&&!last.saveError&&last.valid)void last.saveDraft(false);},[]);
  // Save both existing and new titled entries after typing stops.
  useEffect(()=>{
    if (!dirty || locked || busy || saveError || !draft?.title.trim()) return;
    const timer=window.setTimeout(()=>void saveDraft(false),1200);
    return ()=>window.clearTimeout(timer);
  },[draft,op,dirty,locked,isNew,busy,saveError]);
  if (!op || !draft) return <Drawer open={false} title="" onClose={onClose}><span /></Drawer>;
  const closeDrawer=()=>{if(busy||savingRef.current)return;if(dirty&&!locked){if(draft.title.trim())void saveDraft(true);else if(window.confirm("Descartar pauta sem título?"))onClose();}else onClose();};
  return <Drawer open title={isNew ? "Nova pauta" : locked && op.status === "exportada" ? "No Calendário" : "Pauta"} width="lg" onClose={closeDrawer}
    description={op.status === "exportada" ? "Já virou post no Calendário: edite por lá (arte, aprovação e agendamento)." : "Crie o conteúdo com a IA ou edite à mão. Depois envie ao Calendário para publicar."}>
    <form className="studioForm" onSubmit={(e) => { e.preventDefault(); if (dirty || isNew) void saveDraft(true); }}>
      {!locked ? <p className="matrixHint" role="status">{saveError ? "Não foi possível salvar. Use Salvar para tentar novamente." : busy ? "Salvando…" : dirty ? "Alterações pendentes" : "Tudo salvo"}</p> : null}
      <div className="studioRow">
        <label>Plataforma<select value={draft.platform} disabled={locked || Boolean(busy)} onChange={(e) => {
          const p = e.target.value as Platform; set({ platform: p, format: PLATFORM_FORMATS[p].includes(draft.format) ? draft.format : PLATFORM_FORMATS[p][0] });
        }}>{PLATFORM_ORDER.filter((p) => platforms.includes(p) || p === draft.platform).map((p) => <option key={p} value={p}>{PLATFORM_LABEL[p]}</option>)}</select></label>
        <label>Formato<select value={draft.format} disabled={locked || Boolean(busy)} onChange={(e) => set({ format: e.target.value as StudioFormat })}>
          {formats.map((f) => <option key={f} value={f}>{STUDIO_FORMATS[f]}</option>)}</select></label>
      </div>
      <div className="studioRow">
        <label>Pilar<select value={draft.pillar} disabled={locked || Boolean(busy)} onChange={(e) => set({ pillar: e.target.value })}>
          {[...new Set([draft.pillar, ...pillars])].map((p) => <option key={p} value={p}>{p}</option>)}</select></label>
        <label>Data sugerida para publicar<input type="date" value={opportunityDate(weekStart, draft.week, draft.weekday)} disabled={locked || Boolean(busy)}
          min={weekStart.slice(0, 10)} max={opportunityDate(weekStart, weeks, 6)} onChange={(e) => { const slot = slotFromDate(weekStart, e.target.value, weeks); if (slot) set(slot); }} /></label>
      </div>
      <label>Pauta<input required maxLength={200} value={draft.title} disabled={locked || Boolean(busy)} onChange={(e) => set({ title: e.target.value })} /></label>
      <label>Gancho<input maxLength={400} value={draft.hook || ""} disabled={locked || Boolean(busy)} onChange={(e) => set({ hook: e.target.value })} /></label>
      <label>Ângulo<textarea rows={2} maxLength={600} value={draft.angle || ""} disabled={locked || Boolean(busy)} onChange={(e) => set({ angle: e.target.value })} /></label>
      {!locked && !isNew ? <div className="matrixCreatePanel">
        <div><b>Criar o conteúdo com a IA</b><small>Legenda, roteiro ({draft.format === "carrossel" ? "texto de cada slide" : draft.format === "stories" ? "telas" : draft.format === "imagem" ? "texto da arte" : "cenas"}) e ideia de imagem, no tom da marca. Use o campo abaixo para pedir algo específico.</small></div>
        <button type="button" className="ds-button is-primary" disabled={Boolean(busy) || dirty} title={dirty ? "Salve ou descarte as edições antes" : undefined}
          onClick={() => void onCreate(ask)}>{busy === `c:${op.id}` ? "Criando…" : hasContent(op) ? <><Sparkles className="uiGlyph" size={14} aria-hidden="true" /> Criar de novo</> : <><Sparkles className="uiGlyph" size={14} aria-hidden="true" /> Criar conteúdo</>}</button>
      </div> : null}
      <label>Legenda<textarea rows={6} maxLength={4000} value={draft.caption_draft || ""} disabled={locked || Boolean(busy)} onChange={(e) => set({ caption_draft: e.target.value })} /></label>
      <label>Roteiro<textarea rows={7} maxLength={4000} value={draft.script || ""} disabled={locked || Boolean(busy)} placeholder="Cenas do vídeo, slides do carrossel, telas do Stories ou texto da arte" onChange={(e) => set({ script: e.target.value })} /></label>
      <label>Ideia de imagem<textarea rows={4} maxLength={2000} value={draft.visual_idea || ""} disabled={locked || Boolean(busy)} placeholder="Direção da arte: cena, enquadramento, cores, texto na arte" onChange={(e) => set({ visual_idea: e.target.value })} /></label>
      <label>Por que esta pauta<textarea rows={2} maxLength={1200} value={draft.rationale || ""} disabled={locked || Boolean(busy)} onChange={(e) => set({ rationale: e.target.value })} /></label>
      {(op.guard || []).map((g) => <p key={`${g.type}:${g.text}`} className="clipWarn"><TriangleAlert className="uiGlyph" size={14} aria-hidden="true" /> {g.fix}</p>)}
      {!locked ? <>
        {!isNew ?
        <div className="pieceAsk">
          <input placeholder="Pedido para a IA (opcional): mais direto, citar o frete grátis, tom mais leve…" value={ask} maxLength={600} onChange={(e) => setAsk(e.target.value)} />
          <button type="button" className="ds-button" disabled={Boolean(busy) || dirty} title={dirty ? "Salve ou descarte as edições antes de refinar" : "Troca a ideia da pauta (título, gancho, ângulo)"}
            onClick={() => void onRefine(ask)}>{busy === `r:${op.id}` ? "Refinando…" : "Trocar a ideia"}</button>
        </div> : null}
        <div className="studioActions">
          {!isNew ? <button type="button" className="studioLink is-danger" disabled={Boolean(busy)} onClick={() => void onDelete()}>Excluir</button> : null}
          <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={closeDrawer}>Fechar</button>
          <button className="ds-button is-primary" disabled={Boolean(busy) || !draft.title.trim() || (!dirty && !isNew)}>{busy === `e:${op.id}` ? "Salvando…" : "Salvar"}</button>
        </div>
      </> : null}
    </form>
  </Drawer>;
}
