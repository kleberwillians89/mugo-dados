import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { ChevronsUpDown } from "lucide-react";
import { supabase } from "../../app/supabase";

type Props = {
  /** Nome exibido (metadado do perfil ou parte local do e-mail). */
  name: string;
  email?: string | null;
  /** Papel na empresa ativa, quando conhecido. */
  roleLabel?: string | null;
  onLogout: () => void | Promise<void>;
};

/**
 * Área do usuário: identidade uma vez só e as ações da conta. Só aparecem
 * opções que existem no produto hoje ("Sair"); "Minha conta" depende de uma
 * página que ainda não existe.
 */
export default function UserMenu({ name, email, roleLabel, onLogout }: Props) {
  const [open, setOpen] = useState(false);
  const [changingPassword, setChangingPassword] = useState(false);
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [passwordBusy, setPasswordBusy] = useState(false);
  const [passwordMessage, setPasswordMessage] = useState("");
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const menuId = useId();
  const initial = (name || email || "?").trim().charAt(0).toUpperCase() || "?";

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent | TouchEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("touchstart", onPointerDown);
    menuRef.current?.querySelector<HTMLElement>('[role="menuitem"]')?.focus();
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("touchstart", onPointerDown);
    };
  }, [open]);

  function close(returnFocus: boolean) {
    setOpen(false);
    if (returnFocus) triggerRef.current?.focus();
  }

  function onMenuKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const items = [...(menuRef.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') || [])];
    const index = items.indexOf(event.target as HTMLElement);
    if (event.key === "Escape") { event.preventDefault(); close(true); }
    else if (event.key === "ArrowDown") { event.preventDefault(); items[(index + 1) % items.length]?.focus(); }
    else if (event.key === "ArrowUp") { event.preventDefault(); items[(index - 1 + items.length) % items.length]?.focus(); }
    else if (event.key === "Tab") setOpen(false);
  }

  async function changePassword(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setPasswordMessage("");
    if (password.length < 10) { setPasswordMessage("A senha deve ter pelo menos 10 caracteres."); return; }
    if (password !== confirmation) { setPasswordMessage("As senhas não coincidem."); return; }
    if (!supabase) { setPasswordMessage("Não foi possível verificar sua sessão."); return; }
    setPasswordBusy(true);
    try {
      const { data, error } = await supabase.auth.getSession();
      if (error || !data.session) throw new Error("Sessão indisponível. Entre novamente.");
      const result = await supabase.auth.updateUser({ password });
      if (result.error) throw result.error;
      setPassword(""); setConfirmation(""); setPasswordMessage("Senha alterada com sucesso.");
    } catch { setPasswordMessage("Não foi possível alterar a senha. Verifique sua sessão e tente novamente."); }
    finally { setPasswordBusy(false); }
  }

  return (
    <div className={`userMenu${open ? " is-open" : ""}`} ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="userMenuTrigger"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={`Conta de ${name}`}
        onClick={() => setOpen((value) => !value)}
        onKeyDown={(event) => {
          if (event.key === "Escape" && open) { event.preventDefault(); close(true); }
          if ((event.key === "ArrowDown" || event.key === "ArrowUp") && !open) { event.preventDefault(); setOpen(true); }
        }}
      >
        <span className="userMenuAvatar" aria-hidden="true">{initial}</span>
        <span className="userMenuName">{name}</span>
        <ChevronsUpDown className="userMenuChevron" size={16} aria-hidden="true" />
      </button>
      {open ? (
        <div ref={menuRef} id={menuId} className="userMenuPanel" role="menu" aria-label="Conta" onKeyDown={onMenuKeyDown}>
          <div className="userMenuIdentity">
            <span className="userMenuIdentityName">{name}</span>
            {email && email !== name ? <span className="userMenuIdentityDetail">{email}</span> : null}
            {roleLabel ? <span className="userMenuIdentityDetail">{roleLabel}</span> : null}
          </div>
          <button
            type="button"
            role="menuitem"
            className="userMenuItem"
            onClick={() => {
              setOpen(false);
              void onLogout();
            }}
          >
            Sair
          </button>
          {supabase ? <button type="button" role="menuitem" className="userMenuItem" onClick={() => { setOpen(false); setChangingPassword(true); setPasswordMessage(""); }}>
            Alterar minha senha
          </button> : null}
          <a href="/conectar-claude" role="menuitem" className="userMenuItem">Conectar ao Claude</a>
          <a href="/conectar-chatgpt" role="menuitem" className="userMenuItem">Conectar ao ChatGPT</a>
        </div>
      ) : null}
      {changingPassword ? <div className="userMenuPanel" role="dialog" aria-label="Alterar minha senha">
        <form onSubmit={(event) => void changePassword(event)}>
          <label>Nova senha<input type="password" autoComplete="new-password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={10} required /></label>
          <label>Confirmar nova senha<input type="password" autoComplete="new-password" value={confirmation} onChange={(event) => setConfirmation(event.target.value)} minLength={10} required /></label>
          {passwordMessage ? <p role="status">{passwordMessage}</p> : null}
          <button type="submit" disabled={passwordBusy}>Salvar senha</button>
          <button type="button" disabled={passwordBusy} onClick={() => { setChangingPassword(false); setPassword(""); setConfirmation(""); setPasswordMessage(""); }}>Fechar</button>
        </form>
      </div> : null}
    </div>
  );
}
