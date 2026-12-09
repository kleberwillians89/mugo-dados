import { useCallback, useEffect, useRef, useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import {
  decideMediaRecommendation, getGoogleManagedCampaigns, prepareGoogleCampaignAction,
  type GoogleCampaignAction, type GoogleManagedCampaign,
} from "../../app/api";

const money = (micros: string | null | undefined, currency?: string) =>
  micros && currency ? (Number(micros) / 1_000_000).toLocaleString("pt-BR", {style: "currency", currency}) : "Indisponível";

export default function GoogleCampaignQuickActions({ clientId, onIntelligence, canAct, campaignId, lockCampaign = false, expectedAccountId, onEditWithAi }: {
  clientId: string;
  campaignId?: string;
  canAct: boolean;
  onIntelligence?: () => void;
  lockCampaign?: boolean;
  expectedAccountId?: string;
  onEditWithAi?: (id: string, name: string) => void;
}) {
  const [data, setData] = useState<Awaited<ReturnType<typeof getGoogleManagedCampaigns>> | null>(null);
  const [message, setMessage] = useState("");
  const [search, setSearch] = useState(campaignId ?? "");
  const [budget, setBudget] = useState<Record<string, string>>({});
  const [pending, setPending] = useState(false);
  const busy = useRef(false);
  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await getGoogleManagedCampaigns(clientId, signal);
      if (!signal?.aborted && getActiveClientId() === clientId) setData(response);
    } catch {
      if (!signal?.aborted && getActiveClientId() === clientId) setMessage("Campanhas Google Ads indisponíveis.");
    }
  }, [clientId]);
  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  async function execute(campaign: GoogleManagedCampaign, action: GoogleCampaignAction) {
    if (busy.current || !data || getActiveClientId() !== clientId) return;
    const micros = action === "budget" ? Math.round(Number(budget[campaign.id]) * 1_000_000) : undefined;
    if (micros !== undefined && (!Number.isSafeInteger(micros) || micros <= 0)) {
      setMessage("Informe um orçamento diário válido.");
      return;
    }
    busy.current = true;
    setPending(true);
    setMessage("");
    try {
      const proposal = await prepareGoogleCampaignAction(clientId, campaign.id, action, micros, data.account_id);
      if (getActiveClientId() !== clientId) return;
      const confirmation = action === "budget"
        ? `Confirma ajustar o orçamento de ${money(proposal.before.budget_micros, campaign.currency)} para ${money(proposal.after.budget_micros, campaign.currency)} por dia?`
        : `Confirma ${action === "pause" ? "pausar" : "reativar"} “${campaign.name}” no Google Ads?`;
      if (!window.confirm(confirmation)) return;
      const result = await decideMediaRecommendation(clientId, proposal.id, "approve");
      setMessage(result.status === "executada" ? "Alteração confirmada pelo Google Ads." : `Situação do ajuste ${result.status}.`);
      await load();
    } catch {
      setMessage("Não foi possível confirmar o ajuste. Consulte o estado da campanha.");
      await load();
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  async function reconcile(id: string) {
    if (busy.current || getActiveClientId() !== clientId) return;
    busy.current = true;
    setPending(true);
    try {
      const result = await decideMediaRecommendation(clientId, id, "reconcile");
      setMessage(result.status === "executada" ? "Alteração confirmada pelo Google Ads." : "A alteração continua sem confirmação.");
      await load();
    } catch {
      setMessage("Não foi possível consultar o estado atual.");
    } finally {
      busy.current = false;
      setPending(false);
    }
  }

  const accountMatches = !lockCampaign || (!!expectedAccountId && data?.account_id === expectedAccountId);
  const visibleCampaigns = (accountMatches ? data?.campaigns ?? [] : []).filter(item => lockCampaign
    ? item.id === campaignId
    : item.id === search.trim() || item.name.toLocaleLowerCase("pt-BR").includes(search.trim().toLocaleLowerCase("pt-BR")));

  return <div>
    {message ? <p role="status">{message}</p> : null}
    {data ? <>
      {!lockCampaign ? <label>Campanha <input type="search" value={search} onChange={event => setSearch(event.target.value)} /></label> : null}
      <ul className="mediaNowList">{visibleCampaigns.map(campaign => {
        const decision = data.decisions.find(item => item.campaign_id === campaign.id);
        const locked = !!decision && ["incerta", "executando", "aprovada"].includes(decision.status);
        return <li key={campaign.id}>
          <div className="mediaNowName"><b>{campaign.name}</b><small>
            {campaign.status === "ENABLED" ? "Ativa" : "Pausada"} · {money(campaign.budget_micros, campaign.currency)}/dia
            {campaign.budget_shared ? " · Orçamento compartilhado ou indisponível" : ""}
          </small></div>
          {canAct && !locked ? <div className="mediaCampaignActions">
            {onEditWithAi ? <button type="button" className="ds-button is-primary" disabled={pending}
              onClick={() => onEditWithAi(campaign.id, campaign.name)}>Editar com IA</button> : null}
            <button type="button" className="ds-button" disabled={pending}
              onClick={() => void execute(campaign, campaign.status === "ENABLED" ? "pause" : "activate")}>
              {campaign.status === "ENABLED" ? "Pausar" : "Reativar"}
            </button>
            {campaign.budget_micros && !campaign.budget_shared && campaign.currency ? <div className="mediaGoogleBudget"><label>
              Novo orçamento diário ({campaign.currency})
              <input type="number" min="0.01" step="0.01" value={budget[campaign.id] ?? ""}
                onChange={event => setBudget(old => ({...old, [campaign.id]: event.target.value}))}/></label>
              <button type="button" className="ds-button" disabled={pending || !budget[campaign.id]}
                onClick={() => void execute(campaign, "budget")}>Revisar orçamento</button>
            </div> : null}
          </div> : null}
          {canAct && decision?.status === "incerta" ? <button type="button" className="ds-button" disabled={pending}
            onClick={() => void reconcile(decision.id)}>Consultar resultado no Google Ads</button> : null}
        </li>;
      })}</ul>
      {!visibleCampaigns.length ? <p>{!accountMatches ? "A conta Google Ads atual difere da conta analisada." : lockCampaign
        ? "Esta campanha não está disponível para edição na conta Google Ads atual."
        : data.campaigns.length ? "Nenhuma campanha encontrada nessa busca." : "Nenhuma campanha ativa ou pausada na conta."}</p> : null}
      {onIntelligence ? <button type="button" className="ds-button" onClick={onIntelligence}>Consultar recomendações</button> : null}
    </> : !message ? <p role="status">Consultando o Google Ads…</p> : null}
  </div>;
}
