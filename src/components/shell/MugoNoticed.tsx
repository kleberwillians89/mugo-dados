import { useEffect, useId, useState } from "react";
import { ChevronDown, Sparkles, X } from "lucide-react";
import { dismissNotice, listNotices, remindClient, type MugoNotice, type NoticeAction } from "../../app/notices";
import MciPilotPreview from "./MciPilotPreview";
import type { AppRoute } from "../../app/routes";
import "../../styles/mugo-noticed.css";

type Props = {
  /** Abre a tela do alerta na empresa dele (troca a empresa se precisar). */
  onOpen: (clientId: string, route: AppRoute) => void;
  /** Início: até 3. Minhas Tarefas: todos. */
  limit?: number;
  showCompany?: boolean;
  home?: boolean;
  pilotClientId?: string;
  pilotUserId?: string;
};

const HOME_NOTICE_LABEL: Record<string, string> = {
  publicacao_falhou: "Alerta operacional",
  conta_sem_saldo: "Alerta operacional",
  integracao_caida: "Alerta operacional",
  custo_subindo: "Alerta operacional",
  aprovacao_parada: "Pendência",
  data_com_rascunho: "Pendência",
};
export default function MugoNoticed({ onOpen, limit = 3, showCompany = true, home = false, pilotClientId, pilotUserId }: Props) {
  const titleId = useId();
  const listId = useId();
  const [expanded, setExpanded] = useState(false);
  const [notices, setNotices] = useState<MugoNotice[] | null>(null);
  const [total, setTotal] = useState(0);
  const [showAll, setShowAll] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ id: string; text: string; error?: boolean } | null>(null);

  useEffect(() => {
    let alive = true;
    setLoadError(false);
    listNotices(home ? 100 : limit).then((r) => {
      if (!alive) return;
      setNotices(r.notices);
      setTotal(r.total);
      setLoadError(Boolean(r.unavailable));
    }).catch(() => { if (alive) setLoadError(true); });
    return () => { alive = false; };
  }, [home, limit, retry]);

  const [completionMessage, setCompletionMessage] = useState("");

  async function dismiss(n: MugoNotice, completed = false) {
    setBusy(n.id);
    try {
      if (completed) {
        await dismissNotice(n.id, true);
        setCompletionMessage("Aviso marcado como feito.");
      } else await dismissNotice(n.id);
      setTotal((count) => Math.max(0, count - 1));
      setNotices((list) => (list || []).filter((x) => x.id !== n.id));
    } catch { setFeedback({ id: n.id, text: completed ? "Não foi possível marcar como feito agora." : "Não foi possível dispensar agora.", error: true }); } finally { setBusy(null); }
  }

  async function act(n: MugoNotice, a: NoticeAction) {
    if (a.kind === "remind" && a.request_id) {
      if (!window.confirm(`Enviar o lembrete de aprovação por WhatsApp para o contato de ${n.client_name}?`)) return;
      setBusy(n.id); setFeedback(null);
      try {
        await remindClient(n.client_id, a.request_id, a.contact_id);
        setFeedback({ id: n.id, text: "Lembrete enviado ao cliente pelo WhatsApp." });
      } catch (cause) {
        setFeedback({ id: n.id, text: cause instanceof Error && cause.message ? cause.message : "Não foi possível enviar o lembrete.", error: true });
      } finally { setBusy(null); }
      return;
    }
    if (a.route) onOpen(n.client_id, a.route);
  }

  if (!home && !loadError && !notices?.length) return completionMessage ? <p role="status">{completionMessage}</p> : null;
  const visibleNotices = home && !showAll ? (notices ?? []).slice(0, limit) : (notices ?? []);
  const hasCritical = visibleNotices.some((notice) => notice.critical);
  const canShowAll = home && !showAll && (notices?.length ?? 0) > limit;
  return <section className="mugoNoticed" aria-labelledby={titleId}>
    <h2 id={titleId}>
      <button type="button" className="mugoNoticedToggle" aria-expanded={expanded} aria-controls={listId}
        onClick={() => setExpanded((value) => !value)}>
        <Sparkles size={16} aria-hidden="true" />
        <span>{home ? "Recomendações e alertas" : "A Mugô IA notou"}</span>
        {hasCritical ? <span role="status" className="mugoNoticedCritical">Alerta crítico</span> : null}
        {!expanded && visibleNotices.length > 0 ? <small>{visibleNotices.length} {visibleNotices.length === 1 ? "aviso" : "avisos"}</small> : null}
        <ChevronDown className="mugoNoticedChevron" size={18} aria-hidden="true" />
      </button>
    </h2>
    {completionMessage ? <p role="status">{completionMessage}</p> : null}
    {home && expanded && pilotClientId && pilotUserId ? <MciPilotPreview key={pilotUserId + ":" + pilotClientId} clientId={pilotClientId} userId={pilotUserId} onOpen={onOpen} /> : null}
    {loadError ? <div className="mugoNoticeState" role="status">
      Não foi possível carregar todos os avisos.
      <button type="button" className="ds-link" onClick={() => setRetry((value) => value + 1)}>Tentar novamente</button>
    </div> : null}
    {home && expanded && !loadError && !notices ? <p className="mugoNoticeState" role="status">Carregando avisos…</p> : null}
    {home && expanded && !loadError && notices && total === 0 ? <p className="mugoNoticeState" role="status">Nenhum aviso prioritário no momento.</p> : null}
    <ul id={listId} hidden={!expanded}>
      {visibleNotices.map((n) => <li key={n.id} className="mugoNotice" data-kind={n.kind}>
        <span className="mugoNoticeIcon" aria-hidden="true">{n.icon}</span>
        <div className="mugoNoticeBody">
          {home && HOME_NOTICE_LABEL[n.kind] ? <small className="mugoNoticeCompany">{HOME_NOTICE_LABEL[n.kind]}</small> : null}
          {showCompany ? <small className="mugoNoticeCompany">{n.client_name}</small> : null}
          <p>{n.message}</p>
          <div className="mugoNoticeActions">
            {n.actions.map((a) => <button key={a.label} type="button" className="ds-button" disabled={busy === n.id} onClick={() => void act(n, a)}>{a.label}</button>)}
            <button type="button" className="ds-button" disabled={busy === n.id} onClick={() => void dismiss(n, true)}>Marcar como feito</button>
            <button type="button" className="ds-link is-quiet" disabled={busy === n.id} onClick={() => void dismiss(n)}>Dispensar</button>
          </div>
          {feedback?.id === n.id ? <p className={feedback.error ? "mugoNoticeFeedback is-error" : "mugoNoticeFeedback"} role="status">{feedback.text}</p> : null}
        </div>
        <button type="button" className="mugoNoticeClose" aria-label="Dispensar" disabled={busy === n.id} onClick={() => void dismiss(n)}><X size={16} /></button>
      </li>)}
    </ul>
    {expanded && canShowAll ? <button type="button" className="ds-link mugoNoticeMore" onClick={() => setShowAll(true)}>Ver todos os avisos</button> : null}
    {expanded && home && showAll && visibleNotices.length < total && !loadError ? <p className="mugoNoticeState" role="status">
      Exibindo {visibleNotices.length} de {total} avisos.
    </p> : null}
  </section>;
}
