import { useEffect, useRef, useState } from "react";
import { updateProject, type Project, type ProjectInputs, type StrategyPlan } from "../../app/projects";

const TEXT_FIELDS: { key: keyof Pick<StrategyPlan, "big_idea" | "context" | "challenge" | "insight" | "strategy">; label: string; rows: number }[] = [
  { key: "big_idea", label: "Grande ideia", rows: 2 }, { key: "context", label: "Contexto", rows: 3 }, { key: "challenge", label: "Desafio", rows: 2 },
  { key: "insight", label: "Insight", rows: 2 }, { key: "strategy", label: "Estratégia", rows: 4 },
];
const INPUT_FIELDS: { key: keyof Pick<ProjectInputs, "objective" | "audience" | "budget">; label: string }[] = [
  { key: "objective", label: "Objetivo de negócio" }, { key: "audience", label: "Público" }, { key: "budget", label: "Verba" },
];
const SAVE_DELAY = 1200;
type Draft = { text: Record<string, string>; inputs: Record<string, string>; messages: string[]; channels: NonNullable<StrategyPlan["channels"]>; phases: NonNullable<StrategyPlan["phases"]>; kpis: NonNullable<StrategyPlan["kpis"]>; };

function fromProject(p: Project): Draft {
  const plan = (p.plan || {}) as StrategyPlan;
  const inputs = p.inputs || {};
  return { text: Object.fromEntries(TEXT_FIELDS.map((f) => [f.key, String(plan[f.key] || "")])),
    inputs: Object.fromEntries(INPUT_FIELDS.map((f) => [f.key, String(inputs[f.key] || "")])),
    messages: plan.messages || [], channels: plan.channels || [], phases: plan.phases || [], kpis: plan.kpis || [] };
}
const same = (a: Draft, b: Draft) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Planejamento editável com salvamento automático (sem botão "Salvar"): objetivo, público, verba e os textos do plano.
 * Mostra quando foi salvo. Refazer com IA ou restaurar uma versão substitui o rascunho pelo conteúdo novo.
 * Mensagens, canais, fases e KPIs usam o mesmo salvamento automático.
 */
export default function EditableStrategy({ project, onSaved, disabled, onPending }: { project: Project; onSaved: (p: Project) => void; disabled?: boolean; onPending?: (pending: boolean) => void }) {
  const [draft, setDraft] = useState<Draft>(() => fromProject(project));
  const [state, setState] = useState<{ kind: "idle" | "saving" | "saved" | "error"; at?: string }>({ kind: "idle" });
  const [base, setBase] = useState<Draft>(() => fromProject(project));  // o que já está salvo
  const pending = !same(draft, base) || state.kind === "saving";
  useEffect(() => { onPending?.(pending); }, [pending, onPending]);
  useEffect(()=>{
    if(!pending)return;
    const guard=(event:BeforeUnloadEvent)=>{event.preventDefault();event.returnValue="";};
    window.addEventListener("beforeunload",guard);
    return ()=>window.removeEventListener("beforeunload",guard);
  },[pending]);
  const onSavedRef = useRef(onSaved);
  useEffect(() => { onSavedRef.current = onSaved; }, [onSaved]);

  // Conteúdo novo vindo de fora (IA refez, versão restaurada): troca o rascunho se não houver edição pendente.
  const incoming = fromProject(project);
  if (!same(incoming, base) && same(draft, base)) {
    setBase(incoming);
    setDraft(incoming);
  }

  useEffect(() => {
    if (same(draft, base) || state.kind === "saving" || state.kind === "error") return undefined;
    const timer = window.setTimeout(async () => {
      setState({ kind: "saving" });
      const plan = { ...(project.plan || {}), ...draft.text, messages: draft.messages,
        channels: draft.channels, phases: draft.phases, kpis: draft.kpis };
      const inputs = { ...(project.inputs || {}), ...Object.fromEntries(Object.entries(draft.inputs)) };
      try {
        const r = await updateProject("planejamento", project.id, { plan, inputs });
        setBase(draft);
        setState({ kind: "saved", at: new Date().toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" }) });
        onSavedRef.current(r.project);
      } catch { setState({ kind: "error" }); }
    }, SAVE_DELAY);
    return () => window.clearTimeout(timer);
  }, [draft, base, project.id, project.plan, project.inputs, state.kind]);

  const plan = (project.plan || {}) as StrategyPlan;
  const status = state.kind === "saving" ? "Salvando…" : state.kind === "saved" && !pending ? `Salvo às ${state.at}` : state.kind === "error"
    ? "Não foi possível salvar. Suas alterações continuam aqui; tente de novo em instantes." : same(draft, base) ? "Tudo salvo" : "Alterações pendentes…";

  return <div className="projStrategy projEditable">
    <p className={`projSaveState is-${state.kind}`} role="status" aria-live="polite">{status}</p>
    {state.kind === "error" ? <button type="button" className="ds-button" onClick={()=>setState({kind:"idle"})}>Tentar salvar novamente</button> : null}
    <fieldset disabled={disabled} className="projEditFields">
      <div className="projEditInputs">{INPUT_FIELDS.map((f) => <label key={f.key}>{f.label}
        <input value={draft.inputs[f.key]} maxLength={600} onChange={(e) => setDraft((d) => ({ ...d, inputs: { ...d.inputs, [f.key]: e.target.value } }))} /></label>)}</div>
      {TEXT_FIELDS.map((f) => <label key={f.key}>{f.label}
        <textarea rows={f.rows} value={draft.text[f.key]} maxLength={4000} onChange={(e) => setDraft((d) => ({ ...d, text: { ...d.text, [f.key]: e.target.value } }))} /></label>)}
      <label>Mensagens<textarea rows={5} value={draft.messages.join("\n")} onChange={e => setDraft(d => ({...d,messages:e.target.value.split("\n")}))} /></label>
      <div className="projEditList"><h3>Canais</h3>{draft.channels.map((c,i) => <div className="projEditRow" key={i}>
        <label>Canal<input value={c.channel} onChange={e => setDraft(d => ({...d,channels:d.channels.map((x,j)=>i===j?{...x,channel:e.target.value}:x)}))}/></label>
        <label>Função do canal<textarea rows={2} value={c.role} onChange={e => setDraft(d => ({...d,channels:d.channels.map((x,j)=>i===j?{...x,role:e.target.value}:x)}))}/></label>
        <button type="button" className="ds-link" onClick={()=>setDraft(d=>({...d,channels:d.channels.filter((_,j)=>j!==i)}))}>Remover canal</button>
      </div>)}<button type="button" className="ds-button" onClick={()=>setDraft(d=>({...d,channels:[...d.channels,{channel:"",role:""}]}))}>+ Canal</button></div>
      <div className="projEditList"><h3>Fases</h3>{draft.phases.map((f,i)=><div className="projEditRow" key={i}>
        {(["phase","when","what"] as const).map((k,j)=><label key={k}>{["Fase","Período","Atividades"][j]}<textarea rows={2} value={f[k]} onChange={e=>setDraft(d=>({...d,phases:d.phases.map((x,n)=>n===i?{...x,[k]:e.target.value}:x)}))}/></label>)}
        <button type="button" className="ds-link" onClick={()=>setDraft(d=>({...d,phases:d.phases.filter((_,j)=>j!==i)}))}>Remover fase</button>
      </div>)}<button type="button" className="ds-button" onClick={()=>setDraft(d=>({...d,phases:[...d.phases,{phase:"",when:"",what:""}]}))}>+ Fase</button></div>
      <div className="projEditList projKpis"><h3>KPIs</h3>{draft.kpis.map((k,i)=><div className="projEditRow" key={i}>
        <label>Indicador<input value={k.kpi} onChange={e=>setDraft(d=>({...d,kpis:d.kpis.map((x,j)=>i===j?{...x,kpi:e.target.value}:x)}))}/></label>
        <label>Meta<textarea rows={2} value={k.target} onChange={e=>setDraft(d=>({...d,kpis:d.kpis.map((x,j)=>i===j?{...x,target:e.target.value}:x)}))}/></label>
        <button type="button" className="ds-link" onClick={()=>setDraft(d=>({...d,kpis:d.kpis.filter((_,j)=>j!==i)}))}>Remover KPI</button>
      </div>)}<button type="button" className="ds-button" onClick={()=>setDraft(d=>({...d,kpis:[...d.kpis,{kpi:"",target:""}]}))}>+ KPI</button></div>
    </fieldset>

    {plan.risks?.length ? <><h3>Riscos</h3><ul className="projList">{plan.risks.map((r) => <li key={r}>{r}</li>)}</ul></> : null}
  </div>;
}
