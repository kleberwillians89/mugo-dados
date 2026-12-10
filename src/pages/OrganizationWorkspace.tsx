import { useEffect, useState } from "react";
import type { OrganizationContext } from "../app/api";
import { cancelOrganizationProvisioning, createOrganizationInvitation, revokeOrganizationInvitation, readOrganizationOverview, readOrganizationRoster, readOrganizationOperationalState, type OrganizationOverview, type OrganizationRoster, type OrganizationOperationalState, type OperationalCompany } from "../app/organizations";
import PageHeader from "../components/data/PageHeader";
import StatusBadge from "../components/StatusBadge";
import Drawer from "../components/Drawer";
import OrganizationPermissionsEditor from "../components/team/OrganizationPermissionsEditor";
import OrganizationMemberCreate from "../components/team/OrganizationMemberCreate";
import "../styles/users.css";
import OrganizationDashboard from "../components/dashboard/OrganizationDashboard";
import {OrganizationFinanceCadastro} from "../components/dashboard/OrganizationFinance";

const roles:Record<string,string>={platform_admin:"Administração Mugô",organization_admin:"Administrador",organization_manager:"Gestor geral",organization_member:"Funcionário"};
const states:Record<string,string>={member_not_ready:"Habilitação pendente",self_protected:"Acesso próprio protegido",company_not_active:"Empresa inativa",organization_managed:"Concedido pela organização",direct_access_protected:"Vínculo direto protegido",latent_permissions_protected:"Permissões preexistentes protegidas",contract_review_required:"Contrato pendente de revisão",unassigned:"Sem acesso"};
export default function OrganizationWorkspace({organization,userId}:{organization:OrganizationContext;userId:string}) {
  const org=organization.organization_id;
  const admin=organization.role!=="organization_manager";
  const [overview,setOverview]=useState<OrganizationOverview|null>(null);
  const [roster,setRoster]=useState<OrganizationRoster|null>(null);
  const [tab,setTab]=useState<"dashboard"|"companies"|"users">("dashboard");
  const [error,setError]=useState(false);
  const [revision,setRevision]=useState(0);
  const [target,setTarget]=useState<string|null>(null);
  const [access,setAccess]=useState<OrganizationOperationalState|null>(null);
  const [accessError,setAccessError]=useState(false);
  const [editing,setEditing]=useState<OperationalCompany|null>(null);
  const [accessRevision,setAccessRevision]=useState(0);
  const [creating,setCreating]=useState(false);
  const [inviteEmail,setInviteEmail]=useState("");
  const [inviteCode,setInviteCode]=useState<string|null>(null);
  const [actionBusy,setActionBusy]=useState(false);
  const [actionError,setActionError]=useState<string|null>(null);
  async function runAction(action:()=>Promise<unknown>,confirmText?:string){
    if(actionBusy||(confirmText&&!window.confirm(confirmText)))return;
    setActionBusy(true);setActionError(null);
    try{await action();setRevision(r=>r+1);}catch{setActionError("Operação não confirmada. Atualize o Cadastro antes de repetir.");}
    finally{setActionBusy(false);}
  }

  useEffect(()=>{
    let alive=true;
    const abort=new AbortController();
    setOverview(null);setRoster(null);setError(false);setTarget(null);
    readOrganizationOverview(userId,org,abort.signal).then(value=>{if(alive)setOverview(value);}).catch(()=>{if(alive)setError(true);});
    if(admin)readOrganizationRoster(userId,org,abort.signal).then(value=>{if(alive)setRoster(value);}).catch(()=>{if(alive)setError(true);});
    return ()=>{alive=false;abort.abort();};
  },[org,userId,admin,revision]);
  useEffect(()=>{
    setAccess(null);setAccessError(false);setEditing(null);
    if(!target||!admin)return;
    let alive=true;
    const abort=new AbortController();
    readOrganizationOperationalState(userId,org,target,abort.signal).then(value=>{if(alive)setAccess(value);}).catch(()=>{if(alive)setAccessError(true);});
    return ()=>{alive=false;abort.abort();};
  },[org,userId,target,admin,accessRevision]);

  // A roster does not confer operational access. No setActiveClient or
  // navigation into company routes originates in this management view.
  if(error)return <main className="ds-page usersPage"><PageHeader title={organization.name} back={false}/><p role="alert">Não foi possível verificar a organização. Nenhum acesso foi concedido.</p><button className="ds-button" onClick={()=>setRevision(r=>r+1)}>Atualizar</button></main>;
  return <main className="ds-page usersPage">
    <PageHeader title={organization.name} back={false} controls={<button className="ds-button" onClick={()=>setRevision(r=>r+1)}>Atualizar</button>}/>
    <p className="usersIntro">Visão gerencial · {roles[organization.role]}. Os acessos operacionais continuam vinculados às autorizações individuais.</p>
    <div className="usersToolbar">
      <button className={"ds-button"+(tab==="dashboard"?" is-primary":"")} onClick={()=>setTab("dashboard")} aria-pressed={tab==="dashboard"}>Dashboard</button>
      <button className={"ds-button"+(tab==="companies"?" is-primary":"")} onClick={()=>setTab("companies")} aria-pressed={tab==="companies"}>Empresas</button>
      {admin?<button className={"ds-button"+(tab==="users"?" is-primary":"")} onClick={()=>setTab("users")} aria-pressed={tab==="users"}>Cadastro</button>:null}
    </div>
    {tab==="dashboard"?<OrganizationDashboard org={org} userId={userId} revision={revision}/>:tab==="companies"||!admin ? (!overview?<p role="status">Carregando empresas…</p>:<div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Empresa</th><th>Status</th></tr></thead><tbody>{overview.clients.map(c=><tr key={c.client_id}><td><b>{c.name}</b></td><td><StatusBadge label={c.status==="active"?"Ativa":"Não ativa"} tone={c.status==="active"?"success":"neutral"}/></td></tr>)}</tbody></table>{!overview.clients.length?<p>Nenhuma empresa vinculada.</p>:null}</div>):
      !roster?<p role="status">Carregando Cadastro…</p>:<>
      <div className="usersToolbar">
        <button className="ds-button is-primary" onClick={()=>setCreating(true)}>Novo funcionário</button>
        <form className="usersToolbar" onSubmit={e=>{e.preventDefault();const email=inviteEmail.trim();void runAction(async()=>{const r=await createOrganizationInvitation(userId,org,email);setInviteCode(r.token);setInviteEmail("");});}}>
          <label className="ds-field">Convidar conta existente (e-mail)<input type="email" maxLength={254} value={inviteEmail} onChange={e=>setInviteEmail(e.target.value)}/></label>
          <button className="ds-button" disabled={actionBusy||!inviteEmail.trim()}>Convidar</button>
        </form>
      </div>
      {inviteCode?<p role="status">Código do convite (exibido uma única vez, válido por 72 h): <code>{inviteCode}</code> <button className="ds-button" onClick={()=>setInviteCode(null)}>Ocultar</button></p>:null}
      {actionError?<p role="alert">{actionError}</p>:null}
      {roster.provisioning.some(p=>p.status==="reserved"||p.status==="pending_first_access")||roster.invitations?.length?<div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Pendência</th><th>Status</th><th aria-label="Ações"/></tr></thead><tbody>
        {roster.provisioning.filter(p=>p.status==="reserved"||p.status==="pending_first_access").map(p=><tr key={p.request_id}><td><b>{p.login}</b></td><td>{p.status==="reserved"?"Criação não confirmada":"Aguardando primeiro acesso"}</td><td><button className="ds-button usersDanger" disabled={actionBusy} onClick={()=>void runAction(()=>cancelOrganizationProvisioning(userId,org,p.request_id),"Cancelar este cadastro? A conta não receberá acessos.")}>Cancelar</button></td></tr>)}
        {(roster.invitations||[]).map(i=><tr key={i.invitation_id}><td><b>{i.email}</b></td><td>Convite pendente</td><td><button className="ds-button usersDanger" disabled={actionBusy} onClick={()=>void runAction(()=>revokeOrganizationInvitation(userId,org,i.invitation_id),"Revogar este convite?")}>Revogar</button></td></tr>)}
      </tbody></table></div>:null}
      <div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Nome</th><th>Perfil</th><th>Status</th><th aria-label="Ações"/></tr></thead><tbody>{roster.members.map(m=><tr key={m.user_id}><td><b>{m.name||roster.provisioning.find(p=>p.user_id===m.user_id)?.login||m.user_id}</b>{m.name&&roster.provisioning.find(p=>p.user_id===m.user_id)?.login?<small>{roster.provisioning.find(p=>p.user_id===m.user_id)?.login}</small>:null}</td><td>{roles[m.role]||"Funcionário"}</td><td><StatusBadge label={m.status==="active"?"Ativo":"Inativo"} tone={m.status==="active"?"success":"neutral"}/></td><td><button className="ds-button" onClick={()=>setTarget(m.user_id)}>Acessos</button></td></tr>)}</tbody></table></div><OrganizationFinanceCadastro key={org+":"+userId} org={org} userId={userId} revision={revision}/></>}
    {admin?<Drawer open={creating} title="Novo funcionário" description="Login e senha temporária. Os acessos são liberados após o primeiro acesso." onClose={()=>setCreating(false)}>
      {creating?<OrganizationMemberCreate actor={userId} org={org} onClose={()=>setCreating(false)} onCreated={()=>{setCreating(false);setRevision(r=>r+1);}}/>:null}
    </Drawer>:null}
    {admin?<Drawer open={Boolean(target)} title="Acessos por empresa" description="Selecione a empresa. As permissões preexistentes são protegidas." onClose={()=>{setEditing(null);setTarget(null);}}>
      {accessError?<p role="alert">Não foi possível verificar os acessos.</p>:!access||access.user_id!==target?<p role="status">Carregando acessos…</p>:editing?<OrganizationPermissionsEditor key={editing.client_id} actor={userId} state={access} company={editing} onClose={()=>setEditing(null)} onSaved={()=>{setEditing(null);setAccess(null);setAccessRevision(r=>r+1);}}/>:<div className="usersScroll"><table className="ds-table usersTable"><thead><tr><th>Empresa</th><th>Acesso</th></tr></thead><tbody>{access.clients.map(c=><tr key={c.client_id}><td>{c.name}</td><td>{states[c.state]||"Indisponível"}{c.organization_codes?.length?<small>{c.organization_codes.length} permissões</small>:null}{c.organization_departments?.length?<small>{c.organization_departments.join(", ")}</small>:null}{(c.editable_permissions?.length||c.can_revoke)?<button type="button" className="ds-button" onClick={()=>setEditing(c)}>{c.editable_permissions?.length?"Permissões":"Revogar"}</button>:null}</td></tr>)}</tbody></table></div>}
    </Drawer>:null}
  </main>;
}
