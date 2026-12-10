import { useEffect, useRef, useState } from "react";
import { createOrganizationMember, readProvisioningOptions, type CreatedMember, type PlannedCompany, type ProvisioningOptions } from "../../app/organizations";

const ALIAS = /^[a-z0-9._-]{3,14}$/;
const newReference = () => (globalThis.crypto?.randomUUID ? globalThis.crypto.randomUUID() : "");

function validCodes(codes: string[]) {
  const chosen = new Set(codes);
  return codes.length > 0 && codes.every(c => !(c.endsWith(".edit") || ["tasks.all", "tasks.approve"].includes(c)) || chosen.has(c.split(".")[0] + ".view"))
    && (!chosen.has("calendar.view") || (chosen.has("final_approval.view") && chosen.has("final_approval.edit")));
}

/** Direct creation: the server creates the login with a temporary password.
 * Company access is only planned here; it becomes effective after the
 * server-verified first access (or the explicit Mugô test waiver). */
export default function OrganizationMemberCreate({ actor, org, onClose, onCreated }: { actor: string; org: string; onClose: () => void; onCreated: () => void }) {
  const [options, setOptions] = useState<ProvisioningOptions | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [name, setName] = useState("");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [planned, setPlanned] = useState<Record<string, PlannedCompany>>({});
  const [waive, setWaive] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<CreatedMember | null>(null);
  // Kept across retries so an uncertain creation is resumed, never duplicated.
  const reference = useRef(newReference());
  const running = useRef(false);

  useEffect(() => {
    const abort = new AbortController();
    readProvisioningOptions(actor, org, abort.signal).then(setOptions).catch(() => { if (!abort.signal.aborted) setLoadError(true); });
    return () => abort.abort();
  }, [actor, org]);

  const companies = Object.values(planned);
  const valid = name.trim().length > 0 && ALIAS.test(login) && password.length >= 8 && password === confirmation
    && companies.every(c => validCodes(c.codes)) && Boolean(reference.current);

  function toggle(clientId: string, field: "codes" | "departments", value: string, on: boolean) {
    setPlanned(old => {
      const current = old[clientId] || { client_id: clientId, codes: [], departments: [] };
      const next = { ...current, [field]: on ? [...new Set([...current[field], value])] : current[field].filter(v => v !== value) };
      const copy = { ...old };
      if (!next.codes.length && !next.departments.length) delete copy[clientId]; else copy[clientId] = next;
      return copy;
    });
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (running.current || !valid) return;
    running.current = true; setBusy(true); setError(null);
    try {
      const result = await createOrganizationMember(actor, org, {
        request_id: reference.current, name: name.trim(), login, password, password_confirmation: confirmation,
        companies: companies.filter(c => c.codes.length), waive_first_access: waive,
      });
      setPassword(""); setConfirmation("");
      setCreated(result);
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : "Criação não confirmada. Tente novamente: a mesma referência evita uma conta duplicada.");
    } finally { running.current = false; setBusy(false); }
  }

  if (created) return <div className="usersForm" role="status">
    <h3>Funcionário cadastrado</h3>
    <p>Login: <b>{created.login}</b></p>
    {created.replayed ? <p>Cadastro retomado. A senha da conta existente não foi redefinida. Use a senha original; se não a tiver, solicite orientação à equipe Mugô.</p> : null}
    {created.status === "completed"
      ? <p>{created.first_access === "waived_for_test" ? "Conta de teste liberada sem troca de senha inicial (política da plataforma)." : "Primeiro acesso concluído."}</p>
      : <p>Entregue o login e a senha temporária ao funcionário. Os acessos às empresas serão liberados somente depois que ele trocar a senha no primeiro acesso.</p>}
    {created.skipped?.length ? <p>Algumas empresas não foram liberadas e precisam de revisão no Cadastro.</p> : null}
    <div className="usersFormActions"><button type="button" className="ds-button is-primary" onClick={onCreated}>Concluir</button></div>
  </div>;

  if (loadError) return <p role="alert">Não foi possível carregar as empresas da organização.</p>;
  if (!options) return <p role="status">Carregando empresas…</p>;
  return <form className="usersForm" onSubmit={submit}>
    {error ? <p role="alert">{error}</p> : null}
    <fieldset disabled={busy}>
      <label className="ds-field">Nome completo<input required maxLength={120} value={name} onChange={e => setName(e.target.value)} /></label>
      <label className="ds-field">Login<input required minLength={3} maxLength={14} value={login} autoCapitalize="none" spellCheck={false}
        onChange={e => setLogin(e.target.value.trim().toLowerCase())} /></label>
      <small className="usersHint">3 a 14 letras minúsculas, números, ponto, hífen ou _. O sistema acrescenta um sufixo único.</small>
      <label className="ds-field">Senha temporária<input required type="password" minLength={8} autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)} /></label>
      <label className="ds-field">Confirmar senha<input required type="password" minLength={8} autoComplete="new-password" value={confirmation} onChange={e => setConfirmation(e.target.value)} /></label>
    </fieldset>
    {options.clients.map(company => {
      const choice = planned[company.client_id];
      return <fieldset key={company.client_id} className="usersGrid" disabled={busy || !company.editable_permissions.length}>
        <legend>{company.name}</legend>
        {!company.editable_permissions.length ? <small className="usersHint">Empresa ainda não habilitada para concessão pela organização.</small> : null}
        {company.editable_permissions.map(p => <label key={p.code} className="usersCheck"><input type="checkbox" checked={Boolean(choice?.codes.includes(p.code))}
          onChange={e => toggle(company.client_id, "codes", p.code, e.target.checked)} />{p.label}</label>)}
        {choice?.codes.length ? company.department_options.map(d => <label key={d} className="usersCheck"><input type="checkbox" checked={choice.departments.includes(d)}
          onChange={e => toggle(company.client_id, "departments", d, e.target.checked)} />{d}</label>) : null}
      </fieldset>;
    })}
    <small className="usersHint">Para editar, marque também a visualização. Para liberar Calendário, autorize a visualização e a edição da Aprovação Final.</small>
    {options.waiver_available ? <label className="usersCheck"><input type="checkbox" checked={waive} disabled={busy} onChange={e => setWaive(e.target.checked)} />
      Conta de teste/demonstração da Mugô: dispensar troca da senha inicial</label> : null}
    <div className="usersFormActions">
      <button type="button" className="ds-button" disabled={busy} onClick={onClose}>Voltar</button>
      <button className="ds-button is-primary" disabled={busy || !valid}>{busy ? "Cadastrando…" : "Cadastrar funcionário"}</button>
    </div>
  </form>;
}
