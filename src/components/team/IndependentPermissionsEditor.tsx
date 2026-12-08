import { useEffect, useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { readIndependentDelegation, saveIndependentDelegation, readIndependentAdminPermissions, saveIndependentAdminPermissions, readIndependentSupportPermissions, saveIndependentSupportPermissions, type IndependentDelegation, type TeamCatalog, type TeamMember } from "../../app/team";
import { uiMessage as message } from "../../app/uiMessage";
import Drawer from "../Drawer";

export default function IndependentPermissionsEditor({clientId,member,catalog,onClose,onSaved,support=false}:{support?:boolean;clientId:string;member:TeamMember;catalog:TeamCatalog;onClose:()=>void;onSaved:()=>void}) {
  const adminSpecial=member.access_total===true;
  const [state,setState]=useState<IndependentDelegation|null>(null);
  const [picked,setPicked]=useState<string[]>([]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState<string|null>(null);
  useEffect(()=>{
    let alive=true;
    (support?readIndependentSupportPermissions:adminSpecial?readIndependentAdminPermissions:readIndependentDelegation)(clientId,member.user_id).then(result=>{
      if(!alive||getActiveClientId()!==clientId)return;
      if(result.client_id!==clientId||result.user_id!==member.user_id||Boolean(result.admin_special)!==adminSpecial)throw new Error("Resposta de outra empresa ou usuário.");
      setState(result);
      setPicked(result.codes.filter(c=>result.eligible_codes.includes(c)&&
        (adminSpecial||c!=="social_report.generate"||result.codes.includes("social_report.view"))));
    }).catch(cause=>{if(alive)setError(message(cause,"Não foi possível consultar as permissões."));});
    return()=>{alive=false;};
  },[clientId,member.user_id,adminSpecial,support]);
  async function save(e:React.FormEvent){
    e.preventDefault();
    if(!state||busy||state.requires_admin_cleanup||getActiveClientId()!==clientId)return;
    if(support&&!window.confirm("Salvar os acessos selecionados nesta empresa? A operação será auditada e a geração de relatório com IA pode consumir créditos."))return;
    setBusy(true);setError(null);
    try{await (support?saveIndependentSupportPermissions:adminSpecial?saveIndependentAdminPermissions:saveIndependentDelegation)(clientId,member.user_id,state.revision,picked);if(getActiveClientId()===clientId)onSaved();}
    catch(cause){setError(message(cause,"Não foi possível salvar. Reabra a edição para atualizar as permissões."));}
    finally{setBusy(false);}
  }
  const cleanup=state?.codes.some(c=>!state.eligible_codes.includes(c)||(!adminSpecial&&c==="social_report.generate"&&!state.codes.includes("social_report.view")));
  return <Drawer open width="lg" title={`Permissões de ${member.name||member.login}`} description={adminSpecial?"A administração é preservada. Autorize separadamente os recursos especiais contratados.":"Selecione os acessos dentro dos módulos contratados. Alterações exigem também a visualização."} onClose={()=>{if(!busy)onClose();}}>
    {error?<p role="alert" className="studioError">{error}</p>:null}
    {!state&&!error?<p role="status">Carregando permissões…</p>:null}
    {state?<form className="usersForm" onSubmit={save}>
      {state.requires_admin_cleanup?<p role="alert">Um administrador da empresa precisa revisar os acessos anteriores antes desta edição.</p>:cleanup?<p>Ao salvar, as permissões antigas fora do contrato ou sem os requisitos serão removidas. Revise a seleção antes de confirmar.</p>:null}
      <fieldset className="usersGrid" disabled={busy||state.requires_admin_cleanup}>
        <legend>{adminSpecial?"Autorizações especiais":"Permissões por tela"}</legend>
        {catalog.modules.map(group=>{
          const items=catalog.permissions.filter(p=>p.module===group.code&&state.eligible_codes.includes(p.code));
          return items.length?<div key={group.code} className="usersModule"><b>{group.label}</b>
            {items.map(p=><label key={p.code} className="usersCheck"><input type="checkbox" checked={picked.includes(p.code)}
              disabled={!state.editable_codes.includes(p.code)}
              onChange={e=>setPicked(old=>e.target.checked?[...new Set([...old,p.code])]:old.filter(c=>c!==p.code))}/>{p.label}</label>)}
          </div>:null;
        })}
      </fieldset>
      <small className="usersHint">{adminSpecial?"Para editar Social Media, autorize também sua visualização. A geração de relatório com IA pode consumir créditos.":"Para conceder o Calendário, marque também a Aprovação Final. A geração de relatório com IA precisa de autorização individual e pode consumir créditos."}</small>
      <div className="usersFormActions"><button type="button" className="ds-button" disabled={busy} onClick={onClose}>Cancelar</button>
        <button className="ds-button is-primary" disabled={busy||state.requires_admin_cleanup}>{busy?"Salvando…":"Salvar permissões"}</button></div>
    </form>:null}
  </Drawer>;
}
