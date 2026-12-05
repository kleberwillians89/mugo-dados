import { uiMessage as message } from "../../app/uiMessage";
import { Send, GripVertical } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BRAND_PROFILE_SAVED, getBrandProfile, STUDIO_FORMATS, type BrandProfile, type StudioFormat } from "../../app/studio";
import { useWork } from "../../app/WorkContext";
import { getActiveClientId } from "../../app/activeClient";
import {
  PLATFORM_FORMATS, PLATFORM_LABEL, PLATFORM_ORDER, WEEKDAY_LABEL, createMatrix, getMatrix, listMatrices, matrixWeeks,
  addOpportunity, matrixToCalendar, updateOpportunity,
  completeMatrix, submitMatrixApproval, forwardMatrixFinal, updateMatrixBriefing, updateMatrixPeriod,
  type ContentMatrix as Matrix, type MatrixSummary, type Opportunity, type OpportunityCreate, type OpportunityPatch, type Platform,
} from "../../app/contentOps";
import { listBriefs, type Brief } from "../../app/briefs";
import { linkTaskWork, taskDirection } from "../../app/taskWork";
import KanbanTaskStart from "../work/KanbanTaskStart";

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
  if (!Number.isFinite(days) || days < 0 || days >= 7 * weeks) return null;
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
const linked = (op: Opportunity) => op.status === "exportada" || Boolean(op.calendar_item_id);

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
  const [newCell,setNewCell] = useState<string|null>(null);
  const [adding,setAdding] = useState(false);
  const [highlight,setHighlight] = useState<string|null>(null);
  const dragId=useRef<string|null>(null);
  const [dragging,setDragging]=useState<string|null>(null);
  const [dropCell,setDropCell]=useState<string|null>(null);
  function clearDrag(){dragId.current=null;setDragging(null);setDropCell(null);}
  const editing=adding || Boolean(newCell);
  useEffect(()=>{
    if(!highlight)return;
    const target=Array.from(document.querySelectorAll<HTMLElement>("[data-matrix-pauta]")).find(el=>el.dataset.matrixPauta===highlight);
    target?.scrollIntoView?.({block:"nearest"});
    target?.querySelector("textarea")?.focus();
    setHighlight(null);
  },[highlight,matrix?.id]);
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
        if (opportunity) setHighlight(opportunity.id);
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
    setMonth(value); setList(r.matrices||[]); setAdding(false);setNewCell(null);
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

  async function forwardLegacyApproval() {
    if(!matrix || !matrix.approval_version || !canManage || busy || hasPendingCells || editing || matrix.approval_status!=="aprovada")return;
    const r=await run("approval",()=>forwardMatrixFinal(matrix.id,matrix.approval_version!),"Não foi possível encaminhar a versão aprovada.");
    if(r){setMatrix(r.matrix);setNotice("Versão aprovada internamente encaminhada à Aprovação Final.");}
  }

  async function submitApproval() {
    if (!matrix || !canManage || busy || hasPendingCells || editing || ["em_revisao","aprovada","em_aprovacao_final","aprovada_final"].includes(matrix.approval_status||"")) return;
    const r = await run("approval", () => submitMatrixApproval(matrix.id), "Não foi possível enviar para aprovação interna.");
    if (r) { setMatrix(r.matrix); setNotice(`Matriz v${r.matrix.approval_version || 1} enviada para aprovação interna.`); }
  }

  async function setStatus(op: Opportunity, status: "sugerida" | "selecionada" | "descartada") {
    if (!canManage || hasPendingCells || busy || editing) return;
    if (status === "descartada" && linked(op) && !window.confirm("Descartar apenas da matriz? O conteúdo no Calendário será preservado.")) return;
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
    if (!matrix || !canManage || !ids.length || busy || hasPendingCells || editing) return;
    const r = await run(key, () => matrixToCalendar(matrix.id, ids), "Não foi possível enviar ao Calendário.");
    if (r) {
      setMatrix(r.matrix);
      onCalendarChanged?.();
      if (r.pending_links?.length) {
        setError("A pauta está no Calendário, mas o vínculo com a tarefa não foi confirmado. Use o ícone de envio da pauta para tentar novamente, sem duplicar o conteúdo.");
        return;
      }
      setNotice(r.created
        ? `${r.created} conteúdo(s) no Calendário como rascunho${r.already ? ` (${r.already} já estavam lá)` : ""}. Abra o post no Calendário para anexar a arte e mandar para aprovação.`
        : "Esses conteúdos já estavam no Calendário.");
    }
  }
  const pending = (items: Opportunity[]) => items.filter((o) => o.status !== "descartada" && !linked(o) && o.title.trim()).map((o) => o.id);
  const pendingIds = pending(matrix?.opportunities || []);

  async function copyText(op: Opportunity) {
    const text = op.title;
    try { await navigator.clipboard.writeText(text); setNotice("Tema copiado."); } catch { /* segue na tela */ }
  }

  async function savePauta(op:Opportunity,patch:OpportunityPatch){
    if(!matrix||!canManage||op.matrix_id!==matrix.id||getActiveClientId()!==clientId)return false;
    const result=await run("e:"+op.id,()=>updateOpportunity(op.matrix_id,op.id,patch),"Não foi possível salvar a pauta.");
    if(result){replace(result.opportunity);if(linked(op))onCalendarChanged?.();}
    return Boolean(result);
  }
  async function addPauta(input:OpportunityCreate){
    if(!matrix||!canManage||getActiveClientId()!==clientId)return false;
    const id=matrix.id;
    const result=await run("new-cell",()=>addOpportunity(id,input),"Não foi possível salvar a pauta.");
    if(result){
      setMatrix(current=>current?.id===id?{...current,approval_status:"rascunho",opportunities:[...current.opportunities,result.opportunity]}:current);
      setNewCell(null);setAdding(false);
    }
    return Boolean(result);
  }
  async function movePauta(id:string,targetPlatform:Platform,pillar:string,formats:StudioFormat[]){
    if(!canManage||busy||hasPendingCells||editing||!matrix)return;
    const op=matrix.opportunities.find(item=>item.id===id);
    if(!op||linked(op)||op.status==="descartada")return;
    const format=formats.includes(op.format)?op.format:formats[0];
    if(!format||(op.platform===targetPlatform&&op.pillar===pillar&&op.format===format))return;
    await savePauta(op,{platform:targetPlatform,pillar,format});
  }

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
          <button type="button" role="tab" aria-selected={platform === "todas"} className={platform === "todas" ? "is-active" : ""} disabled={hasPendingCells||Boolean(busy)||editing} onClick={() => setPlatform("todas")}>Todas</button>
          {PLATFORM_ORDER.filter((p) => matrix.platforms.includes(p)).map((p) => <button key={p} type="button" role="tab" aria-selected={platform === p}
            className={platform === p ? "is-active" : ""} disabled={hasPendingCells||Boolean(busy)||editing} onClick={() => setPlatform(p)}>{PLATFORM_LABEL[p]}<span>{counts(p)}</span></button>)}
          <label className="tacticalDiscarded"><input type="checkbox" checked={showDiscarded} onChange={(e) => setShowDiscarded(e.target.checked)} />Mostrar descartadas{discarded ? ` (${discarded})` : ""}</label>
        </div>

        <p className="matrixHint">Edite o tema e a data na célula. Arraste a pauta para outra célula para mudar canal, pilar ou formato.</p>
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
                const key=matrix.id+":"+row.platform+":"+row.pillar+":"+col.key;
                const addInline=async(title:string)=>addPauta({platform:row.platform,pillar:row.pillar,format:supported[0],week:1,weekday:2,title,hook:null,angle:null,caption_draft:null,rationale:null});
                const acceptsDrop=Boolean(dragging&&canManage&&!busy&&!hasPendingCells&&!editing&&!cell.some(op=>op.id===dragging));
                return <td key={col.key} data-matrix-cell={key} className={acceptsDrop&&dropCell===key?"matrixDropTarget":undefined}
                  onDragOver={e=>{if(dragId.current&&canManage&&!busy&&!hasPendingCells&&!editing&&!cell.some(op=>op.id===dragId.current)){e.preventDefault();e.dataTransfer.dropEffect="move";setDropCell(key);}}}
                  onDragLeave={e=>{if(!(e.relatedTarget instanceof Node)||!e.currentTarget.contains(e.relatedTarget))setDropCell(old=>old===key?null:old);}}
                  onDrop={e=>{const id=dragId.current;if(!id)return;e.preventDefault();clearDrag();if(!cell.some(op=>op.id===id))void movePauta(id,row.platform,row.pillar,supported);}}>
                  {cell.map(op=><OpportunityCard key={op.id} op={op} weekStart={matrix.week_start} weeks={matrixWeeks(matrix)} busy={busy} canManage={canManage}
                    canSend={!hasPendingCells&&!editing} canMove={!hasPendingCells&&!editing&&!busy} dragging={dragging===op.id}
                    onDragStart={e=>{dragId.current=op.id;setDragging(op.id);e.dataTransfer.setData("text/plain",op.id);e.dataTransfer.effectAllowed="move";}}
                    onDragEnd={clearDrag} onPending={onCellPending} onStatus={status=>void setStatus(op,status)}
                    onCopy={()=>void copyText(op)} onExport={()=>void exportIds([op.id],"export:"+op.id)}
                    onTitle={title=>savePauta(op,{title})} onDate={slot=>savePauta(op,slot)} />)}
                  {canManage && (!cell.length || newCell===key) ? <NewCell key={key} cellKey={key} onPending={onCellPending} disabled={Boolean(busy)}
                    autoFocus={newCell===key} label={col.label+" em "+PLATFORM_LABEL[row.platform]+", "+row.pillar} onSave={addInline} /> : null}
                  {canManage ? <button type="button" className="matrixCellAdd" aria-label={"Adicionar "+col.label+" em "+PLATFORM_LABEL[row.platform]+", "+row.pillar}
                    disabled={hasPendingCells||Boolean(busy)||adding} onClick={()=>{setNewCell(key);window.requestAnimationFrame(()=>Array.from(document.querySelectorAll<HTMLElement>("[data-matrix-cell]")).find(el=>el.dataset.matrixCell===key)?.querySelector<HTMLTextAreaElement>(".matrixEmptyEditor")?.focus());}}>+</button> : null}
                  {newCell===key&&!hasPendingCells&&!busy ? <button type="button" className="ds-link" onClick={()=>setNewCell(null)}>Cancelar</button>:null}
                </td>;
              })}
            </tr>)}</tbody>;
          })}
        </table></div>
        {canManage && rows.length ? <div className="matrixAddRow">
          {adding ? <InlineNewPauta matrix={matrix} initialPlatform={rows[0].platform} initialPillar={rows[0].pillar} busy={Boolean(busy)} onSave={addPauta} onCancel={()=>setAdding(false)} />
            : <button type="button" className="ds-button" disabled={Boolean(busy)||hasPendingCells||Boolean(newCell)} onClick={()=>setAdding(true)}>+ Nova pauta</button>}
        </div> : null}
        {!rows.length ? <div className="studioEmpty is-slim"><p>Nenhuma oportunidade nesta plataforma.</p></div> : null}
      </section>

      <div className="matrixWorkflowActions" aria-live="polite">
        <span className="matrixHint">{archived ? "Matriz arquivada · consulta preservada" : hasPendingCells ? "Salvando edições…" : "Matriz salva no servidor"} · {matrix.approval_status==="em_revisao"?"Em aprovação interna":matrix.approval_status==="aprovada"?"Aprovada internamente":matrix.approval_status==="em_aprovacao_final"?"Em aprovação final":matrix.approval_status==="aprovada_final"?"Aprovada na etapa final":matrix.approval_status==="ajuste_solicitado"?"Ajuste solicitado":"Rascunho"}</span>
        {matrix.approval_status==="aprovada"?<button type="button" className="ds-button is-primary" disabled={!canManage||Boolean(busy)||hasPendingCells||editing||!activeCount} onClick={()=>void forwardLegacyApproval()}>Enviar para Aprovação Final</button>:<button type="button" className="ds-button is-primary" disabled={!canManage||Boolean(busy)||hasPendingCells||editing||!activeCount||["em_revisao","aprovada","em_aprovacao_final","aprovada_final"].includes(matrix.approval_status||"")} onClick={()=>void submitApproval()}>{busy==="approval"?"Enviando…":"Enviar para Aprovação Interna"}</button>}
        <button type="button" className="ds-button matrixSendCalendar" disabled={!canManage||Boolean(busy)||hasPendingCells||editing||!pendingIds.length} onClick={()=>void exportIds(pendingIds)}>{busy==="export"?"Enviando…":"Enviar para o Calendário"}</button>
        <small className="matrixActionHint">{!canManage?(archived?"Matriz arquivada: somente consulta.":"Sem permissão de edição nesta empresa."):hasPendingCells?"Conclua o salvamento das edições para encaminhar.":editing?"Conclua ou cancele a nova pauta.":matrix.approval_status==="em_revisao"?"A matriz já está em aprovação interna. ":matrix.approval_status==="aprovada"?"Encaminhe a versão já aprovada para a etapa final. ":matrix.approval_status==="em_aprovacao_final"?"Aguardando decisão final da Matriz. ":matrix.approval_status==="aprovada_final"?"A matriz foi aprovada na etapa final. ":""}{canManage&&!pendingIds.length?"Não há pautas novas para enviar ao Calendário.":null}</small>
      </div>
    </> : null}

  </section>;
}

function OpportunityCard({ op, weekStart, busy, canManage, onStatus, onTitle, onCopy, onExport, onPending, canSend, weeks, onDate, canMove, onDragStart, onDragEnd, dragging }: {
  op: Opportunity; weekStart: string; busy: string | null; canManage: boolean; canSend: boolean; weeks:number; canMove:boolean; onDate:(slot:{week:number;weekday:number})=>Promise<boolean>; onDragStart:(e:React.DragEvent<HTMLElement>)=>void;onDragEnd:()=>void; dragging:boolean; onStatus: (s: "sugerida" | "selecionada" | "descartada") => void;
  onPending:(key:string,pending:boolean)=>void; onTitle: (title: string) => Promise<boolean>; onCopy: () => void; onExport: () => void;
}) {
  const locked = linked(op);
  const movable=canManage&&!locked&&op.status!=="descartada"&&canMove;
  return <article className={`matrixCard tacticalCell is-${op.status}${movable?" is-movable":""}${dragging?" is-dragging":""}`} aria-label={op.title} data-matrix-pauta={op.id}
    draggable={movable} onDragStart={e=>{
      // Text selection and interactive controls retain their normal behavior.
      if(!movable||(e.target instanceof Element&&e.target.closest("input,textarea,button,select"))){e.preventDefault();return;}
      onDragStart(e);
    }} onDragEnd={onDragEnd}>
    <header>
      {canManage&&!locked&&op.status!=="descartada" ? <label className="matrixDateInput"><span className="matrixDate">{shortDate(weekStart,op.week,op.weekday)}</span><input type="date" aria-label={"Data da pauta "+op.title} value={opportunityDate(weekStart,op.week,op.weekday)}
        min={weekStart.slice(0,10)} max={opportunityDate(weekStart,weeks,6)} disabled={Boolean(busy)||!canMove} onClick={e=>{try{e.currentTarget.showPicker?.();}catch{/* native picker */}}} onChange={e=>{const slot=slotFromDate(weekStart,e.target.value,weeks);if(slot)void onDate(slot);}}/></label>
        : <small className="matrixDate" title="Data sugerida para publicar">{shortDate(weekStart,op.week,op.weekday)}</small>}
      {op.format === "video" ? <span className="studioChip">{STUDIO_FORMATS[op.format]}</span> : null}
      <span className="tacticalCellActions">
        <button type="button" title="Copiar" aria-label={`Copiar ${op.title}`} onClick={onCopy}>⧉</button>
        {canManage&&!locked&&op.status!=="descartada"?<span className="matrixDragHandle" aria-hidden="true" title="Arraste a pauta para outra célula"><GripVertical size={14}/></span>:null}
        {canManage && op.status !== "descartada" ? <button type="button" title="Enviar ao Calendário" aria-label={`Enviar ${op.title} ao Calendário`}
          disabled={Boolean(busy)||!canSend} onClick={onExport}><Send className="uiGlyph" size={14} aria-hidden="true" /></button> : null}
      </span>
    </header>
    {canManage && op.status!=="descartada" && !linked(op) ? <InlineTitle key={op.title} op={op} disabled={Boolean(busy)} onSave={onTitle} onPending={onPending}/>
      : <p className="matrixCardText">{op.title}</p>}
    <footer>
      {locked ? <span className="studioChip is-on">✓ No Calendário</span> : null}
      {canManage ? op.status==="descartada"
        ? <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={()=>onStatus("sugerida")}>Recuperar</button>
        : <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={()=>onStatus("descartada")}>Descartar</button> : null}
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
function NewCell({ disabled,label,onSave,cellKey,onPending,autoFocus=false }: { disabled:boolean; label:string; onSave:(title:string)=>Promise<boolean>;cellKey:string;onPending:(key:string,pending:boolean)=>void;autoFocus?:boolean }) {
  const {value,change,flush,failed}=useCellSave(cellKey,"",onSave,onPending,disabled);
  return <><textarea className="matrixCellEditor matrixEmptyEditor" aria-label={`Escrever pauta: ${label}`} placeholder="—" autoFocus={autoFocus} rows={2} maxLength={200}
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

function InlineNewPauta({matrix,initialPlatform,initialPillar,busy,onSave,onCancel}:{matrix:Matrix;initialPlatform:Platform;initialPillar:string;busy:boolean;onSave:(input:OpportunityCreate)=>Promise<boolean>;onCancel:()=>void}){
  const [platform,setPlatform]=useState(initialPlatform);
  const [pillar,setPillar]=useState(initialPillar);
  const [format,setFormat]=useState<StudioFormat>(PLATFORM_FORMATS[initialPlatform][0]);
  const [date,setDate]=useState(opportunityDate(matrix.week_start,1,2));
  const [title,setTitle]=useState("");
  const slot=slotFromDate(matrix.week_start,date,matrixWeeks(matrix));
  useEffect(()=>{if(!title.trim())return;const guard=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue="";};window.addEventListener("beforeunload",guard);return()=>window.removeEventListener("beforeunload",guard);},[title]);
  const saving=useRef(false);
  async function save(){
    if(saving.current||busy||!title.trim()||!slot)return;
    saving.current=true;
    try{await onSave({platform,pillar,format,...slot,title:title.trim(),hook:null,angle:null,caption_draft:null,rationale:null});}finally{saving.current=false;}
  }
  return <form className="matrixInlineNew" onSubmit={e=>{e.preventDefault();void save();}}>
    <label>Canal<select disabled={busy} value={platform} onChange={e=>{const next=e.target.value as Platform;setPlatform(next);if(!PLATFORM_FORMATS[next].includes(format))setFormat(PLATFORM_FORMATS[next][0]);}}>{matrix.platforms.map(p=><option key={p} value={p}>{PLATFORM_LABEL[p]}</option>)}</select></label>
    <label>Pilar<select disabled={busy} value={pillar} onChange={e=>setPillar(e.target.value)}>{matrix.pillars.map(p=><option key={p.name}>{p.name}</option>)}</select></label>
    <label>Formato<select disabled={busy} value={format} onChange={e=>setFormat(e.target.value as StudioFormat)}>{PLATFORM_FORMATS[platform].map(f=><option key={f} value={f}>{STUDIO_FORMATS[f]}</option>)}</select></label>
    <label>Data<input disabled={busy} type="date" value={date} min={matrix.week_start.slice(0,10)} max={opportunityDate(matrix.week_start,matrixWeeks(matrix),6)} onChange={e=>setDate(e.target.value)}/></label>
    <label>Tema<input autoFocus required maxLength={200} value={title} disabled={busy} onChange={e=>setTitle(e.target.value)}/></label>
    <button className="ds-button is-primary" disabled={busy||!title.trim()||!slot}>Adicionar</button><button type="button" className="ds-link" disabled={busy} onClick={onCancel}>Cancelar</button>
  </form>;
}
