import { uiMessage as message } from "../app/uiMessage";
import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import {
  OPT_IN_CODES, USERNAME_RE, getIndependentSupportConfig, readIndependentSupportAdmin, changeIndependentSupportAdmin, readIndependentSupportLifecycle, changeIndependentSupportLifecycle, readIndependentSupportResponsible, changeIndependentSupportResponsible, type IndependentSupportConfig, changeIndependentMemberLifecycle, changeIndependentLocalAdmin, createIndependentMember, createIndependentSupportMember, recoverIndependentSupportMember, createTeamMember, generatePassword, getTeamCatalog, getTeamDepartments, listTeamMembers, removeTeamMember,
  renameTeamMember, resetTeamMemberPassword, setTeamMemberStatus, updateTeamMember,
  type PermissionInput, type TeamCatalog, type TeamMember, type TeamPreset,
} from "../app/team";
import { REPORT_GENERATE } from "../app/teamRules";
import Drawer from "../components/Drawer";
import Shell from "../components/Shell";
import StatusBadge from "../components/StatusBadge";
import PageHeader from "../components/data/PageHeader";
import SegmentedControl from "../components/data/SegmentedControl";
import MemberDepartmentsEditor, { DepartmentChips } from "../components/team/MemberDepartments";
import IndependentPermissionsEditor from "../components/team/IndependentPermissionsEditor";
import LinkExistingDrawer from "../components/team/LinkExistingDrawer";
import "../styles/users.css";


type Editing = { creationClient?: string; supportCreate?: boolean; member: TeamMember | null; name: string; login: string; password: string } & PermissionInput;

/**
 * Usuários da empresa ativa (modelo "Equipe e acessos" do CRM Ruah): quem entra e o que cada pessoa pode
 * ver e alterar, tela por tela. Login por usuário e senha definidos aqui. Esconder botão é só conveniência:
 * o servidor confere cada ação (team.view / team.edit e as permissões que o próprio admin tem).
 */
export default function Users({ canManage = false, myCodes, isTeam = false, myAccessTotal = false, independentPilot = false, myUserId = "" }: { independentPilot?: boolean; myUserId?: string; canManage?: boolean; myCodes?: string[]; isTeam?: boolean; myAccessTotal?: boolean }) {
  const clientId = getActiveClientId();
  const clientName = getActiveClientName() || "empresa";
  const [catalog, setCatalog] = useState<TeamCatalog | null>(null);
  const [canRename, setCanRename] = useState(false);
  const [renaming, setRenaming] = useState<{ member: TeamMember; name: string } | null>(null);
  const [nameError, setNameError] = useState("");
  const [members, setMembers] = useState<TeamMember[] | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [secret, setSecret] = useState<{ login: string; password: string } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [filter, setFilter] = useState<"active" | "inactive" | "all">("active");
  const [areas, setAreas] = useState<{ catalog: string[]; by_user: Record<string, string[]>; can_edit_internal?: boolean } | null>(null);
  const [areasFor, setAreasFor] = useState<TeamMember | null>(null);
  const [linking, setLinking] = useState<{clientId:string;support:boolean}|null>(null);
  const [delegating,setDelegating]=useState<{member:TeamMember;clientId:string;support:boolean}|null>(null);
  const [support,setSupport]=useState<IndependentSupportConfig|null>(null);
  const [supportError,setSupportError]=useState(false);
  const [recovery,setRecovery]=useState<{clientId:string;login:string;status?:string}|null>(null);
  const supportCreate=isTeam && support?.client_id===clientId && support.independent && support.can_support;
  const legacyAvailable=!isTeam || (support?.client_id===clientId && !support.guarded);

  const load = useCallback(async () => {
    setError(null);
    try {
      const [cat, list] = await Promise.all([getTeamCatalog(), listTeamMembers()]);
      if (getActiveClientId() !== clientId) return;
      setCatalog(cat); setMembers(list.items); setCanRename(Boolean(list.can_rename));
      if(isTeam){
        try{const config=await getIndependentSupportConfig(clientId);if(getActiveClientId()===clientId){if(config.client_id!==clientId)throw new Error("Empresa divergente");setSupport(config);setSupportError(false);}}
        catch{if(getActiveClientId()===clientId){setSupport(null);setSupportError(true);}}
      }
      if (!independentPilot) getTeamDepartments().then((d) => { if (getActiveClientId() === clientId) setAreas(d); }).catch(() => setAreas(null));
    } catch (cause) { setError(message(cause, "Não foi possível carregar os usuários.")); }
  }, [clientId,independentPilot,isTeam]);
  useEffect(() => { void load(); }, [load]);

  async function run(key: string, fn: () => Promise<unknown>, fallback: string): Promise<boolean> {
    setBusy(key); setError(null); setNotice(null);
    try { await fn(); return true; } catch (cause) { setError(message(cause, fallback)); return false; } finally { setBusy(null); }
  }

  async function saveName(event: FormEvent) {
    event.preventDefault();
    if (!renaming?.name.trim() || busy) return;
    setBusy("rename"); setNameError("");
    try {
      const saved = await renameTeamMember(clientId, renaming.member.user_id, renaming.name.trim());
      if (getActiveClientId() !== clientId) return;
      setMembers(current => current?.map(member => member.user_id === saved.user_id ? { ...member, name: saved.name } : member) ?? null);
      setRenaming(null);
      setNotice("Nome atualizado.");
    } catch (cause) {
      setNameError(message(cause, "Não foi possível atualizar o nome."));
    } finally {
      setBusy(null);
    }
  }

  const presetOf = (code: TeamPreset) => catalog?.presets.find((p) => p.code === code);
  const mine = useMemo(() => new Set(myCodes || []), [myCodes]);
  const canGrant = (code: string) => isTeam || myAccessTotal || mine.has(code);

  function openNew() {
    const restricted=independentPilot || supportCreate;
    const preset = presetOf("visualizacao");
    setSecret(null);
    setEditing({ member: null, creationClient:clientId, supportCreate:Boolean(supportCreate), name: "", login: "", password: generatePassword(), preset: "visualizacao",
      view_all: restricted ? false : preset?.view_all ?? true, access_total: false, codes: restricted ? [] : preset?.codes ?? [] });
  }

  function openEdit(member: TeamMember) {
    setSecret(null);
    setEditing({ member, name: member.name || "", login: member.login, password: "", preset: member.preset,
      view_all: member.view_all, access_total: member.access_total, codes: member.codes });
  }

  function choosePreset(code: TeamPreset) {
    const preset = presetOf(code);
    if (!editing || !preset) return;
    // Social Media (liberado pela Mugô) não faz parte de preset: trocar o perfil mantém o que já estava liberado.
    const kept = editing.codes.filter((c) => OPT_IN_CODES.has(c) || c === REPORT_GENERATE);
    setEditing({ ...editing, preset: code, view_all: preset.view_all, access_total: preset.access_total,
      codes: code === "personalizado" ? editing.codes : [...new Set([...preset.codes, ...kept])] });
  }

  function toggleCode(code: string) {
    if (!editing) return;
    const codes = new Set(editing.codes);
    if (codes.has(code)) {
      codes.delete(code);
      if (code.endsWith(".view")) codes.delete(code.replace(/\.view$/, ".edit")); // sem ver, não altera
        if (code === "social_report.view") codes.delete(REPORT_GENERATE);
    } else {
      codes.add(code);
      if (code.endsWith(".edit")) codes.add(code.replace(/\.edit$/, ".view"));
      if (code === REPORT_GENERATE) codes.add("social_report.view");
    }
    setEditing({ ...editing, codes: [...codes] });
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!editing) return;
    const input: PermissionInput = { preset: editing.preset, view_all: editing.view_all, access_total: editing.access_total, codes: editing.codes };
    if (editing.member) {
      const ok = await run("save", () => updateTeamMember(editing.member!.user_id, input), "Não foi possível salvar as permissões.");
      if (ok) { setEditing(null); setNotice("Permissões atualizadas. Valem a partir do próximo carregamento da pessoa."); await load(); }
      return;
    }
    if (editing.creationClient!==clientId || getActiveClientId()!==clientId || (editing.supportCreate && !supportCreate) || (!editing.supportCreate && supportCreate)) {
      setEditing(null); setError("A empresa ou a configuração administrativa mudou. Abra o cadastro novamente."); return;
    }
    const restricted=independentPilot || editing.supportCreate;
    const login = editing.login.trim().toLowerCase();
    if (!login.includes("@") && !USERNAME_RE.test(login)) {
      setError("Usuário: 3 a 32 caracteres, só letras minúsculas, números, ponto, hífen ou _."); return;
    }
    if (restricted && !/^[a-z0-9._-]{3,14}$/.test(login)) { setError("Use um nome de usuário interno de 3 a 14 caracteres, sem e-mail."); return; }
    if (editing.supportCreate && !window.confirm(`Criar um login novo e sem permissões em ${clientName}? A operação será auditada.`)) return;
    const password = editing.password;
    const results: Awaited<ReturnType<typeof createTeamMember>>[] = [];
    const ok = await run("save", async () => {
      results.push(editing.supportCreate ? await createIndependentSupportMember(clientId,{name:editing.name.trim(),alias:login,password}) : independentPilot ? await createIndependentMember(clientId,{name:editing.name.trim(),alias:login,password}) : await createTeamMember({ ...input, name: editing.name.trim(), login, password }));
    }, "Não foi possível criar o usuário.");
    const created = results[0];
    if (getActiveClientId()!==clientId) { setEditing(null); return; }
    if (!ok || !created) {
      if (editing.supportCreate) { setEditing(null); return; }
      await load();
      return;
    }
    setEditing(null);
    if (created.password_applied) {
      setSecret({ login: created.login, password });
      if (restricted) setNotice(editing.supportCreate ? "Usuário criado sem acessos a módulos. Defina a administração local ou solicite a concessão de acessos ao administrador da empresa." : "Usuário criado sem acessos a módulos. Use Permissões para liberar os acessos contratados.");
    } else if (created.email_confirmed === false) {
      setNotice(`${created.login} foi vinculado a ${clientName}. A pessoa precisa confirmar o e-mail pelo link de ativação antes do primeiro acesso.`);
    } else {
      setNotice(`${created.login} já tinha conta: foi vinculada a ${clientName} sem alterar a senha. A pessoa entra com a senha que já usa.`);
    }
    await load();
  }

  async function resetPassword(member: TeamMember) {
    if (!window.confirm(`Gerar uma senha nova para ${member.name || member.login}? A senha atual deixa de funcionar.`)) return;
    const password = generatePassword();
    const ok = await run(`p:${member.user_id}`, () => resetTeamMemberPassword(member.user_id, password), "Não foi possível redefinir a senha.");
    if (ok) setSecret({ login: member.login, password });
  }

  function supportResponsibleAllowed(member:TeamMember) {
    return Boolean(canManage && supportCreate && member.is_global_role && member.role==="account_manager" && member.user_id!==myUserId);
  }

  async function unlinkSupportResponsible(member:TeamMember){
    if(!supportResponsibleAllowed(member)||getActiveClientId()!==clientId)return;
    const ok=await run(`support-responsible:${member.user_id}`,async()=>{
      const state=await readIndependentSupportResponsible(clientId,member.user_id);
      if(getActiveClientId()!==clientId||state.client_id!==clientId||state.user_id!==member.user_id||state.linked!==true)throw new Error("Vínculo mudou. Atualize a lista.");
      if(!window.confirm(`Desvincular ${member.name||member.login} de ${clientName}? A conta, as áreas gerais Mugô e os outros vínculos serão preservados. A operação será auditada.`))return;
      if(getActiveClientId()!==clientId)throw new Error("Empresa ativa mudou.");
      const result=await changeIndependentSupportResponsible(clientId,member.user_id,state.revision,"unlink");
      if(result.client_id!==clientId||result.user_id!==member.user_id||result.action!=="unlink"||result.account_preserved!==true)throw new Error("Desvinculação não confirmada.");
      if(getActiveClientId()===clientId)setNotice("Responsável desvinculado desta empresa.");
    },"Não foi possível desvincular o responsável.");
    if(ok&&getActiveClientId()===clientId)await load();
  }

  function supportPermissionsAllowed(member:TeamMember) {
    return Boolean(canManage && supportCreate && member.status==="active" && !member.is_global_role && member.user_id!==myUserId && ((member.role==="viewer" && !member.access_total)||(["client_admin","owner","admin"].includes(member.role)&&member.access_total&&member.preset==="administrador")));
  }

  function supportLifecycleAllowed(member: TeamMember) {
    return Boolean(canManage && supportCreate && member.role==="viewer" && !member.access_total && !member.is_global_role && member.user_id!==myUserId);
  }

  async function supportLifecycle(member:TeamMember,action:"deactivate"|"reactivate"|"remove") {
    if(!supportLifecycleAllowed(member)||getActiveClientId()!==clientId)return;
    const who=member.name||member.login;
    const ok=await run(`support-lifecycle:${member.user_id}`,async()=>{
      const current=await readIndependentSupportLifecycle(clientId,member.user_id);
      if(getActiveClientId()!==clientId||current.client_id!==clientId||current.user_id!==member.user_id||current.status!==member.status)throw new Error("Empresa ou vínculo mudou. Atualize a lista.");
      const question=action==="reactivate"
        ? `Reativar ${who} em ${clientName}? As permissões antigas serão removidas, inclusive as de IA. O administrador local deverá conceder os novos acessos.`
        : action==="deactivate"
          ? `Desativar ${who} em ${clientName}? O acesso a esta empresa será suspenso.`
          : `Remover o vínculo de ${who} com ${clientName}? As permissões e áreas desta empresa serão removidas; a conta e outros vínculos permanecem.`;
      if(!window.confirm(question+" A operação será auditada."))return;
      if(getActiveClientId()!==clientId)throw new Error("A empresa ativa mudou.");
      const result=await changeIndependentSupportLifecycle(clientId,member.user_id,current.revision,action);
      if(result.client_id!==clientId||result.user_id!==member.user_id||result.action!==action||result.account_preserved!==true||result.explicit_grants_reset!==(action==="reactivate")||result.status!==(action==="remove"?null:action==="reactivate"?"active":"inactive"))throw new Error("Alteração não confirmada. Atualize a lista.");
      if(getActiveClientId()===clientId)setNotice(action==="reactivate"?"Vínculo reativado sem permissões. Solicite a revisão de acessos ao administrador local.":"Vínculo atualizado.");
    },"Não foi possível alterar o vínculo.");
    if(ok&&getActiveClientId()===clientId)await load();
  }

  async function toggleStatus(member: TeamMember) {
    const next = member.status === "active" ? "inactive" : "active";
    if (next === "inactive" && !window.confirm(`Desativar ${member.name || member.login}? A pessoa deixa de entrar em ${clientName}.`)) return;
    const ok = await run(`s:${member.user_id}`, () => independentPilot ? changeIndependentMemberLifecycle(clientId,member.user_id,next==="active"?"reactivate":"deactivate",member.status) : setTeamMemberStatus(member.user_id, next), "Não foi possível alterar o status.");
    if (ok) await load();
  }

  async function remove(member: TeamMember) {
    if (!window.confirm(`Remover o acesso de ${member.name || member.login} a ${clientName}? A conta continua existindo para outras empresas.`)) return;
    const ok = await run(`r:${member.user_id}`, () => independentPilot ? changeIndependentMemberLifecycle(clientId,member.user_id,"remove",member.status) : removeTeamMember(member.user_id), "Não foi possível remover.");
    if (ok) await load();
  }

  async function changeLocalAdmin(member: TeamMember, action: "promote"|"demote") {
    const who=member.name || member.login;
    const description=action==="promote"
      ? `Tornar ${who} administrador de ${clientName}? A pessoa poderá gerenciar usuários e acessos da empresa. As permissões individuais anteriores, inclusive geração de relatórios com IA, serão redefinidas.`
      : `Retirar a administração de ${who} em ${clientName}? A pessoa continuará cadastrada, mas sem permissões individuais. Conceda novamente os acessos necessários.`;
    if (!window.confirm(description)) return;
    const ok=await run(`admin:${member.user_id}`,()=>changeIndependentLocalAdmin(clientId,member.user_id,action),"Não foi possível alterar a administração.");
    if (ok && getActiveClientId()===clientId) { setNotice(action==="promote"?"Administrador da empresa definido.":"Administração retirada. Revise os acessos individuais."); await load(); }
  }

  async function supportAdmin(member:TeamMember,action:"promote"|"demote"){
    if(getActiveClientId()!==clientId || !support?.can_support || support.client_id!==clientId)return;
    const who=member.name||member.login;
    const ok=await run(`support:${member.user_id}`,async()=>{
      const current=await readIndependentSupportAdmin(clientId,member.user_id);
      if(getActiveClientId()!==clientId||current.client_id!==clientId||current.user_id!==member.user_id)throw new Error("Empresa ou usuário divergente.");
      if(!window.confirm(`${action==="promote"?"Definir":"Retirar"} a administração local de ${who} em ${clientName}? As permissões individuais anteriores, inclusive geração de relatórios com IA, serão removidas. A operação será auditada.`))return;
      if(getActiveClientId()!==clientId)throw new Error("A empresa ativa mudou.");
      await changeIndependentSupportAdmin(clientId,member.user_id,current.revision,action);
      if(getActiveClientId()===clientId)setNotice("Administração local atualizada.");
    },"Não foi possível alterar a administração local.");
    if(ok&&getActiveClientId()===clientId)await load();
  }

  async function recoverLink(event:FormEvent){
    event.preventDefault();
    if(!recovery||!supportCreate||recovery.clientId!==clientId||getActiveClientId()!==clientId)return;
    const login=recovery.login.trim().toLowerCase();
    if(!/^mgi-[a-z0-9._-]{3,14}-[0-9a-f]{12}$/.test(login)){setError("Informe o login interno completo da tentativa de criação.");return;}
    const action=recovery.status==="identified"?"recover":"inspect";
    if(action==="recover"&&!window.confirm(`Recuperar o vínculo de ${login} em ${clientName}, sem alterar a senha ou liberar permissões?`))return;
    if(getActiveClientId()!==clientId)return;
    const ok=await run("recover",async()=>{
      const result=await recoverIndependentSupportMember(clientId,login,action);
      if(result.client_id!==clientId||result.login!==login||!["pending","identified","completed","recovered"].includes(result.status))throw new Error("Recuperação não confirmada.");
      if(getActiveClientId()!==clientId)return;
      if(result.status==="recovered"){setRecovery(null);setNotice("Vínculo recuperado sem permissões. A senha não foi alterada.");}
      else setRecovery({clientId,login,status:result.status});
    },"Não foi possível recuperar o vínculo.");
    if(getActiveClientId()!==clientId){setRecovery(null);return;}
    if(ok&&action==="recover")await load();
  }

  const shown = (members || []).filter((m) => filter === "all" || m.status === filter);
  const isOptIn = (code: string) => OPT_IN_CODES.has(code);
  const groups = useMemo(() => (catalog?.modules || []).map((m) => ({
    ...m, items: (catalog?.permissions || []).filter((p) => p.module === m.code && !OPT_IN_CODES.has(p.code)),
  })).filter((g) => g.items.length), [catalog]);
  const optInItems = (catalog?.permissions || []).filter((p) => OPT_IN_CODES.has(p.code));
  const selected = new Set([
    ...(editing?.access_total ? (catalog?.permissions || []).map((p) => p.code).filter((c) => !isOptIn(c) && c !== REPORT_GENERATE) : (editing?.codes || []).filter((c) => !isOptIn(c))),
    ...(editing?.codes || []).filter((c) => isOptIn(c) || c === REPORT_GENERATE),
  ]);

  return <Shell title="Usuários" variant="editorial"><div className="ds-page usersPage">
    <PageHeader company={clientName} title="Usuários" />
    <p className="usersIntro">Quem entra na Mugô por {clientName} e o que cada pessoa pode ver e alterar, tela por tela.</p>
    <div className="usersToolbar">
      <SegmentedControl ariaLabel="Status" value={filter} onSelect={(id) => setFilter(id as typeof filter)}
        options={[{ id: "active", label: "Ativos" }, { id: "inactive", label: "Inativos" }, { id: "all", label: "Todos" }]} />
      {canManage && isTeam && (supportCreate||legacyAvailable) ? <button type="button" className="ds-button" onClick={() => setLinking({clientId,support:Boolean(supportCreate)})}>{supportCreate?"Vincular responsável Mugô":"Adicionar usuário existente"}</button> : null}
      {canManage && (supportCreate || (legacyAvailable && (!independentPilot || myAccessTotal))) ? <button type="button" className="ds-button is-primary" onClick={openNew} disabled={!catalog}>+ Novo usuário</button> : null}
    </div>
    {isTeam && supportError ? <p role="alert">Não foi possível verificar a configuração administrativa. As alterações de vínculos estão indisponíveis.</p>:null}
    {isTeam && support?.guarded ? <p className="usersMuted">Administração independente: utilize os fluxos revisados de suporte. As operações antigas de vínculos estão bloqueadas.</p>:null}
    {error ? <div className="ds-notice is-negative" role="alert"><p className="ds-noticeTitle">{error}</p>{!members ? <button type="button" className="ds-button" onClick={() => void load()}>Tentar novamente</button> : null}</div> : null}
    {notice ? <div className="ds-notice is-positive" role="status"><p className="ds-noticeTitle">{notice}</p></div> : null}
    {secret ? <div className="ds-notice is-warning usersSecret" role="status">
      <p className="ds-noticeTitle">Anote e envie para a pessoa: esta senha não aparece de novo.</p>
      <p>Usuário: <code>{secret.login}</code> · Senha: <code>{secret.password}</code></p>
      <div className="usersActions">
        <button type="button" className="ds-button" onClick={() => void navigator.clipboard?.writeText(`Usuário: ${secret.login}\nSenha: ${secret.password}`)}>Copiar</button>
        <button type="button" className="ds-link is-quiet" onClick={() => setSecret(null)}>Fechar</button>
      </div>
    </div> : null}

    {!members ? (!error ? <p role="status">Carregando usuários…</p> : null) : !shown.length ? <p className="usersMuted">Nenhum usuário {filter === "inactive" ? "inativo" : filter === "active" ? "ativo" : ""}.</p> :
      <div className="usersScroll"><table className="ds-table usersTable">
        <thead><tr><th>Pessoa</th><th>Perfil</th><th>Áreas</th><th>Acesso</th><th>Status</th><th>Último acesso</th><th aria-label="Ações" /></tr></thead>
        <tbody>{shown.map((m) => <tr key={m.user_id}>
          <td><b>{m.name || m.login}</b>{m.name ? <small>{m.login}</small> : null}
            {canManage && canRename ? <button type="button" className="ds-link is-quiet usersAreasEdit" disabled={Boolean(busy)}
              onClick={() => { setNameError(""); setRenaming({ member: m, name: m.name || "" }); }}>Editar nome</button> : null}</td>
          <td>{m.is_global_role ? "Equipe Mugô" : m.preset_label}</td>
          <td><DepartmentChips areas={areas?.by_user[m.user_id] || []} />
            {!independentPilot && areas && canManage && (!m.is_global_role || (isTeam && areas.can_edit_internal !== false)) ? <button type="button" className="ds-link is-quiet usersAreasEdit"
              onClick={() => setAreasFor(m)}>Editar áreas</button> : null}</td>
          <td><small>{m.is_global_role || m.access_total ? (independentPilot && !m.is_global_role ? "Administração da empresa" : "Acesso total") : `${m.codes.length} permissões${m.view_all ? " · vê tudo" : ""}`}</small></td>
          <td><StatusBadge label={m.status === "active" ? "Ativo" : "Inativo"} tone={m.status === "active" ? "success" : "neutral"} /></td>
          <td><small>{m.last_sign_in_at ? new Date(m.last_sign_in_at).toLocaleString("pt-BR") : "Nunca"}</small></td>
          <td>{independentPilot ? (canManage && m.role==="viewer" && !m.access_total && !m.is_global_role && m.user_id!==myUserId ? <div className="usersActions">
            {catalog && m.status==="active" && !supportPermissionsAllowed(m) ? <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={()=>setDelegating({member:m,clientId,support:false})}>Permissões</button>:null}
            {myAccessTotal && !supportLifecycleAllowed(m) ? <>{m.status==="active" ? <button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={()=>void changeLocalAdmin(m,"promote")}>Tornar administrador</button>:null}<button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={()=>void toggleStatus(m)}>{m.status==="active"?"Desativar":"Reativar"}</button>
            <button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={()=>void remove(m)}>Remover</button></>:null}
          </div>:canManage && myAccessTotal && m.status==="active" && m.access_total && ["client_admin","owner","admin"].includes(m.role) && !m.is_global_role ? <><div className="usersActions">{catalog && m.preset==="administrador" && !supportPermissionsAllowed(m) ? <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={()=>setDelegating({member:m,clientId,support:false})}>Permissões</button>:null}{m.user_id!==myUserId ? <button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={()=>void changeLocalAdmin(m,"demote")}>Retirar administração</button>:null}</div></>:null) : canManage && !m.is_global_role && legacyAvailable ? <div className="usersActions">
            {!supportPermissionsAllowed(m)?<button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => openEdit(m)}>Permissões</button>:null}
            <button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={() => void resetPassword(m)}>Nova senha</button>
            {!supportLifecycleAllowed(m)?<><button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={() => void toggleStatus(m)}>{m.status === "active" ? "Desativar" : "Reativar"}</button>
            <button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={() => void remove(m)}>Remover</button></>:null}
          </div> : canManage && isTeam && legacyAvailable && !supportResponsibleAllowed(m) && m.is_global_role && m.role === "account_manager" ? <div className="usersActions">
            <button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={() => void remove(m)}>Desvincular</button>
          </div> : null}{isTeam && support?.independent && support.can_support && support.client_id===clientId && !m.is_global_role && m.status==="active" && m.user_id!==myUserId && ["viewer","client_admin","owner","admin"].includes(m.role) ? <div className="usersActions"><button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={()=>void supportAdmin(m,"promote")}>{m.role==="viewer"?"Tornar administrador local":"Regularizar administração"}</button>{m.role!=="viewer"?<button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={()=>void supportAdmin(m,"demote")}>Retirar administração local</button>:null}</div>:null}{supportPermissionsAllowed(m)&&catalog?<div className="usersActions"><button type="button" className="ds-button" disabled={Boolean(busy)} onClick={()=>setDelegating({member:m,clientId,support:true})}>Permissões</button></div>:null}{supportResponsibleAllowed(m)?<div className="usersActions"><button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={()=>void unlinkSupportResponsible(m)}>Desvincular</button></div>:null}{supportLifecycleAllowed(m)?<div className="usersActions"><button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={()=>void supportLifecycle(m,m.status==="active"?"deactivate":"reactivate")}>{m.status==="active"?"Desativar":"Reativar"}</button><button type="button" className="ds-link is-quiet usersDanger" disabled={Boolean(busy)} onClick={()=>void supportLifecycle(m,"remove")}>Remover</button></div>:null}</td>
        </tr>)}</tbody>
      </table></div>}

    <Drawer open={Boolean(renaming)} title="Editar nome" description="O nome será exibido em todas as empresas em que a pessoa tem acesso."
      onClose={() => { if (!busy) setRenaming(null); }}>
      {renaming && <form className="usersForm" onSubmit={saveName}>
        <label className="ds-field">Nome completo<input required maxLength={120} value={renaming.name} disabled={Boolean(busy)}
          onChange={event => setRenaming({ ...renaming, name: event.target.value })} /></label>
        {nameError && <p role="alert">{nameError}</p>}
        <div className="usersFormActions">
          <button type="button" className="ds-button" disabled={Boolean(busy)} onClick={() => setRenaming(null)}>Cancelar</button>
          <button type="submit" className="ds-button is-primary" disabled={Boolean(busy) || !renaming.name.trim()}>Salvar nome</button>
        </div>
      </form>}
    </Drawer>
    <Drawer open={Boolean(supportCreate && recovery?.clientId===clientId)} title="Recuperar vínculo" width="lg" description="Use a referência da tentativa de criação interrompida. Nenhuma conta será recriada e a senha não será alterada." onClose={()=>{if(!busy)setRecovery(null);}}>
      {recovery?<form className="usersForm" onSubmit={recoverLink}>
        <label className="ds-field">Referência da criação<input required maxLength={31} value={recovery.login} autoCapitalize="none" spellCheck={false} onChange={e=>setRecovery({clientId,login:e.target.value})}/></label>
        {recovery.status==="pending"?<p role="status">A identidade não foi confirmada. Solicite revisão técnica antes de tentar criar outra conta.</p>:recovery.status==="identified"?<p role="status">Identidade registrada; é possível tentar concluir o vínculo após nova verificação.</p>:recovery.status==="completed"?<p role="status">A criação foi concluída anteriormente. Consulte a lista, inclusive inativos. Não será recriado um vínculo removido.</p>:null}
        <div className="usersFormActions"><button type="button" className="ds-button" disabled={Boolean(busy)} onClick={()=>setRecovery(null)}>Fechar</button><button className="ds-button is-primary" disabled={Boolean(busy)||recovery.status==="completed"}>{recovery.status==="identified"?"Recuperar vínculo":"Consultar tentativa"}</button></div>
      </form>:null}
    </Drawer>
    {delegating && delegating.clientId===clientId && catalog && (delegating.support?supportPermissionsAllowed(delegating.member):independentPilot) ? <IndependentPermissionsEditor key={`${clientId}:${delegating.member.user_id}:${delegating.support}`} clientId={clientId} member={delegating.member} catalog={catalog} support={delegating.support} onClose={()=>setDelegating(null)} onSaved={()=>{const own=delegating.member.user_id===myUserId;setDelegating(null);setNotice(own?"Permissões atualizadas. Atualize a página para refletir seus acessos.":"Permissões atualizadas.");void load();}}/>:null}
    {!independentPilot && areasFor && areas ? <MemberDepartmentsEditor member={areasFor} catalog={areas.catalog} current={areas.by_user[areasFor.user_id] || []}
      onClose={() => setAreasFor(null)} onSaved={(saved) => {
        setAreas((cur) => cur && { ...cur, by_user: { ...cur.by_user, [areasFor.user_id]: saved } });
        setNotice(`Áreas de ${areasFor.name || areasFor.login} salvas.`); setAreasFor(null);
      }} /> : null}
    <LinkExistingDrawer key={`${clientId}:${Boolean(linking?.support)}`} open={Boolean(linking?.clientId===clientId && (linking.support?supportCreate:!independentPilot && legacyAvailable && !supportCreate))} supportClientId={linking?.support?linking.clientId:undefined} clientName={clientName} onClose={() => setLinking(null)} onLinked={(who) => {
      if(getActiveClientId()!==clientId)return;
      setLinking(null);
      setNotice(`${who.name || who.login} agora tem acesso a ${clientName}${who.team ? " e já aparece entre os responsáveis das tarefas" : ""}. Senha e outros acessos não mudaram.`);
      void load();
    }} />
    <Drawer open={(legacyAvailable || (supportCreate && Boolean(editing?.supportCreate))) && Boolean(editing) && (!independentPilot || !editing?.member)} width="lg" title={editing?.member ? `Permissões de ${editing.member.name || editing.member.login}` : "Novo usuário"}
      description={editing?.supportCreate ? "Crie um login interno exclusivo, sem permissões. O administrador local poderá conceder acessos depois." : independentPilot ? "Crie um login interno exclusivo. Depois, conceda os acessos em Permissões." : "Escolha um perfil e ajuste as permissões. Para permitir alterações, habilite também a visualização."} onClose={() => { if (!busy) setEditing(null); }}>
      {editing && catalog ? <form className="usersForm" onSubmit={submit}>
        {!editing.member ? <>
          <label className="ds-field">Nome<input maxLength={120} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} placeholder="Ana Souza" /></label>
          <label className="ds-field">{independentPilot || editing.supportCreate ? "Nome de usuário (o login exclusivo será gerado ao salvar)" : "Usuário (é com ele que a pessoa entra)"}<input required maxLength={independentPilot || editing.supportCreate ? 14 : 200} value={editing.login} autoCapitalize="none" spellCheck={false}
            onChange={(e) => setEditing({ ...editing, login: e.target.value.toLowerCase().replace(/\s+/g, ".") })} placeholder="ana.roove" /></label>
          <label className="ds-field">{independentPilot || editing.supportCreate ? "Senha inicial" : "Senha (só para conta nova; se a pessoa já tiver conta, a senha dela não muda)"}
            <span className="usersPasswordRow">
              <input required minLength={8} value={editing.password} onChange={(e) => setEditing({ ...editing, password: e.target.value })} />
              <button type="button" className="ds-button" onClick={() => setEditing({ ...editing, password: generatePassword() })}>Gerar senha</button>
            </span>
          </label>
        </> : null}
        {!independentPilot && !editing.supportCreate ? <>
        <label className="ds-field">Perfil
          <select value={editing.preset} onChange={(e) => choosePreset(e.target.value as TeamPreset)}>
            {catalog.presets.map((p) => <option key={p.code} value={p.code}>{p.label}</option>)}
          </select>
        </label>
        <label className="usersCheck"><input type="checkbox" checked={editing.access_total} disabled={!isTeam && !myAccessTotal}
          onChange={(e) => setEditing({ ...editing, access_total: e.target.checked, preset: e.target.checked ? "administrador" : editing.preset === "administrador" ? "personalizado" : editing.preset })} /> Acesso total (inclusive integrações e usuários; geração de relatório com IA é autorizada à parte)</label>
        <label className="usersCheck"><input type="checkbox" checked={editing.view_all} disabled={editing.access_total}
          onChange={(e) => {
            const views = catalog.permissions.filter((p) => p.code.endsWith(".view") && p.code !== "team.view" && !isOptIn(p.code)).map((p) => p.code);
            const codes = new Set(editing.codes);
            views.forEach((c) => (e.target.checked ? codes.add(c) : undefined));
            setEditing({ ...editing, view_all: e.target.checked, codes: [...codes] });
          }} /> Ver tudo (todas as telas, menos Usuários)</label>
        <fieldset className="usersGrid">
          <legend>Permissões por tela</legend>
          {groups.map((g) => <div key={g.code} className="usersModule">
            <b>{g.label}</b>
            {g.items.map((p) => <label key={p.code} className="usersCheck">
              <input type="checkbox" checked={selected.has(p.code)} disabled={p.code === REPORT_GENERATE ? !(isTeam || myAccessTotal) : editing.access_total || (!canGrant(p.code) && !selected.has(p.code))}
                onChange={() => { toggleCode(p.code); if (p.code !== REPORT_GENERATE && editing.preset !== "personalizado") setEditing((cur) => cur && { ...cur, preset: "personalizado" }); }} /> {p.label}
            </label>)}
          </div>)}
        </fieldset>
        {optInItems.length ? <fieldset className="usersGrid" disabled={!isTeam}>
          <legend>Liberado pela Mugô</legend>
          <div className="usersModule">
            <b>Social Media</b>
            {optInItems.map((p) => <label key={p.code} className="usersCheck">
              <input type="checkbox" checked={selected.has(p.code)} onChange={() => toggleCode(p.code)} /> {p.label}
            </label>)}
            <small className="usersHint">{isTeam ? "Não vem com Acesso total nem com perfil: só quem você marcar aqui vê a Matriz de conteúdo e as Campanhas." : "Só a equipe Mugô libera o Social Media."}</small>
          </div>
        </fieldset> : null}
        </> : null}
        {editing.supportCreate?<button type="button" className="ds-link is-quiet" disabled={Boolean(busy)} onClick={()=>{setEditing(null);setRecovery({clientId,login:""});}}>Recuperar vínculo de uma criação anterior</button>:null}
        <div className="usersFormActions"><button type="button" className="ds-button" onClick={() => setEditing(null)}>Cancelar</button>
          <button className="ds-button is-primary" disabled={Boolean(busy)}>{busy === "save" ? "Salvando…" : editing.member ? "Salvar permissões" : "Criar usuário"}</button></div>
      </form> : null}
    </Drawer>
  </div></Shell>;
}
