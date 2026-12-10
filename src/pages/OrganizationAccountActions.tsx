import { useRef, useState } from "react";
import { acceptOrganizationInvitation, completeFirstAccess, type FirstAccessState, type MyOrganizationInvitation } from "../app/organizations";
import "../styles/users.css";

/** First access: the server verifies the temporary password, sets the new one
 * and ends every session; the user then signs in again with the new password. */
export function OrganizationFirstAccess({ userId, state, onLogout }: { userId: string; state: FirstAccessState; onLogout: () => void }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const running = useRef(false);
  const valid = current.length > 0 && next.length >= 8 && next === confirmation && next !== current;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (running.current || !valid) return;
    running.current = true; setBusy(true); setError(null);
    try {
      await completeFirstAccess(userId, { current_password: current, new_password: next, new_password_confirmation: confirmation });
      setDone(true);
    } catch (e) {
      setError(e instanceof Error && e.message ? e.message : "Não foi possível concluir. Tente novamente.");
    } finally { setCurrent(""); setNext(""); setConfirmation(""); running.current = false; setBusy(false); }
  }

  if (done) return <main className="ds-page usersPage"><h1>Senha alterada</h1>
    <p role="status">Seus acessos foram liberados e as sessões anteriores foram encerradas. Entre novamente com a nova senha.</p>
    <button className="ds-button is-primary" onClick={onLogout}>Entrar novamente</button></main>;
  return <main className="ds-page usersPage">
    <h1>Primeiro acesso</h1>
    <p className="usersIntro">{state.organization_name ? `${state.organization_name} · ` : ""}Defina uma nova senha para liberar seus acessos.</p>
    <form className="usersForm" onSubmit={submit}>
      {error ? <p role="alert">{error}</p> : null}
      <fieldset disabled={busy}>
        <label className="ds-field">Senha temporária<input required type="password" autoComplete="current-password" value={current} onChange={e => setCurrent(e.target.value)} /></label>
        <label className="ds-field">Nova senha<input required type="password" minLength={8} autoComplete="new-password" value={next} onChange={e => setNext(e.target.value)} /></label>
        <label className="ds-field">Confirmar nova senha<input required type="password" minLength={8} autoComplete="new-password" value={confirmation} onChange={e => setConfirmation(e.target.value)} /></label>
      </fieldset>
      <div className="usersFormActions">
        <button type="button" className="ds-button" disabled={busy} onClick={onLogout}>Sair</button>
        <button className="ds-button is-primary" disabled={busy || !valid}>{busy ? "Salvando…" : "Alterar senha"}</button>
      </div>
    </form>
  </main>;
}

/** Optional invitations addressed to the signed-in account. Accepting needs the
 * one-time code given by the organization administrator (authenticated consent). */
export function OrganizationInvitations({ userId, invitations, onDone, onSkip }: { userId: string; invitations: MyOrganizationInvitation[]; onDone: () => void; onSkip: () => void }) {
  const [codes, setCodes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function accept(invitation: MyOrganizationInvitation) {
    if (busy) return;
    setBusy(invitation.invitation_id); setError(null);
    try { await acceptOrganizationInvitation(userId, invitation, codes[invitation.invitation_id] || ""); onDone(); }
    catch { setError("Não foi possível aceitar. Confira o código com o administrador da organização."); }
    finally { setBusy(null); }
  }
  return <main className="ds-page usersPage">
    <h1>Convites de organização</h1>
    <p className="usersIntro">Aceitar um convite não altera sua senha nem seus acessos atuais. As empresas são liberadas individualmente pela organização.</p>
    {error ? <p role="alert">{error}</p> : null}
    {invitations.map(invitation => <form key={invitation.invitation_id} className="usersForm" onSubmit={e => { e.preventDefault(); void accept(invitation); }}>
      <h3>{invitation.organization_name}</h3>
      <label className="ds-field">Código do convite<input required minLength={43} maxLength={43} autoCapitalize="none" spellCheck={false} autoComplete="off"
        value={codes[invitation.invitation_id] || ""} onChange={e => setCodes(old => ({ ...old, [invitation.invitation_id]: e.target.value.trim() }))} /></label>
      <div className="usersFormActions"><button className="ds-button is-primary" disabled={Boolean(busy) || (codes[invitation.invitation_id] || "").length !== 43}>
        {busy === invitation.invitation_id ? "Aceitando…" : "Aceitar convite"}</button></div>
    </form>)}
    <button className="ds-button" onClick={onSkip}>Agora não</button>
  </main>;
}
