import { useEffect, useState, useRef } from "react";
import { saveOrganizationAccess, type OrganizationOperationalState, type OperationalCompany } from "../../app/organizations";

export default function OrganizationPermissionsEditor({actor,state,company,onClose,onSaved}:{actor:string;state:OrganizationOperationalState;company:OperationalCompany;onClose:()=>void;onSaved:()=>void}) {
  const permissions=company.editable_permissions||[];
  const [picked,setPicked]=useState(()=>[...(company.organization_codes||[])].filter(c=>permissions.some(p=>p.code===c)));
  const [departments,setDepartments]=useState(()=>[...(company.organization_departments||[])]);
  const [busy,setBusy]=useState(false);
  const [uncertain,setUncertain]=useState(false);
  const running=useRef(false);
  const mounted=useRef(false);
  useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
  const eligible=new Set(permissions.map(p=>p.code));
  const chosen=new Set(picked);
  const valid=picked.length>0&&picked.every(c=>eligible.has(c)&&(!(c.endsWith(".edit")||["tasks.all","tasks.approve"].includes(c))||chosen.has(c.split(".")[0]+".view")))&&(!chosen.has("calendar.view")||(chosen.has("final_approval.view")&&chosen.has("final_approval.edit")));
  async function save(codes:string[]|null) {
    if(running.current||uncertain||(codes!==null&&!valid)||(codes===null&&!company.can_revoke))return;
    if(!window.confirm(codes===null?"Revogar somente os acessos concedidos pela organização nesta empresa?":"Salvar as permissões selecionadas nesta empresa?"))return;
    running.current=true;setBusy(true);
    try{await saveOrganizationAccess(actor,state,company,codes,...(codes!==null&&company.department_options?.length?[departments]:[]));if(mounted.current)onSaved();}
    catch{if(mounted.current)setUncertain(true);}
    finally{running.current=false;if(mounted.current)setBusy(false);}
  }
  return <form className="usersForm" onSubmit={e=>{e.preventDefault();void save(picked);}}>
    <h3>{company.name}</h3>
    {uncertain?<p role="alert">Alteração não confirmada. Atualize os acessos antes de tentar novamente.</p>:null}
    {permissions.length?<fieldset className="usersGrid" disabled={busy||uncertain}>
      <legend>Permissões por tela</legend>
      {[...new Set(permissions.map(p=>p.module))].map(module=><div key={module} className="usersModule">{permissions.filter(p=>p.module===module).map(p=><label key={p.code} className="usersCheck"><input type="checkbox" checked={chosen.has(p.code)} onChange={e=>setPicked(old=>e.target.checked?[...new Set([...old,p.code])]:old.filter(c=>c!==p.code))}/>{p.label}</label>)}</div>)}
    </fieldset>:null}
    {company.organization_codes?.some(c=>!eligible.has(c))&&permissions.length?<p>Ao salvar, as permissões anteriores que não estão mais disponíveis serão retiradas. Revise a seleção.</p>:null}
    {permissions.length&&company.department_options?.length?<fieldset className="usersGrid" disabled={busy||uncertain}>
      <legend>Áreas nesta empresa</legend>
      {company.department_options.map(d=><label className="usersCheck" key={d}><input type="checkbox" checked={departments.includes(d)} onChange={e=>setDepartments(old=>e.target.checked?[...new Set([...old,d])]:old.filter(v=>v!==d))}/>{d}</label>)}
    </fieldset>:null}
    <small className="usersHint">Para editar, marque também a visualização. Para liberar Calendário, autorize a visualização e a edição da Aprovação Final.</small>
    <div className="usersFormActions">
      <button type="button" className="ds-button" disabled={busy} onClick={uncertain?onSaved:onClose}>{uncertain?"Atualizar acessos":"Voltar"}</button>
      {company.can_revoke?<button type="button" className="ds-button usersDanger" disabled={busy||uncertain} onClick={()=>void save(null)}>Revogar acesso</button>:null}
      {permissions.length?<button className="ds-button is-primary" disabled={busy||uncertain||!valid}>{busy?"Salvando…":"Salvar permissões"}</button>:null}
    </div>
  </form>;
}
