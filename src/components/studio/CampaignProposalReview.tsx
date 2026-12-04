import { useState } from "react";
import { getActiveClientId } from "../../app/activeClient";
import { clientClientPath, http } from "../../app/api";

type Platform = "meta" | "google_ads";
type Review = {
  version: string;
  can_approve: boolean;
  missing: string[];
  snapshot: {
    account: { act?: string; customer_id?: string } | null;
    campaign: Record<string, unknown>;
    budget: { amount: number | null; type: string; planned_total: number | null; days: number | null };
    context: Record<string, unknown>;
  };
};

export default function CampaignProposalReview<T>({
  platform, draftId, disabled, beforeReview, onEnrolled, onPublished,
}: {
  platform: Platform;
  draftId: string;
  disabled?: boolean;
  beforeReview?: () => Promise<unknown>;
  onEnrolled?: () => void;
  onPublished: (draft: T) => void;
}) {
  const [review, setReview] = useState<Review | null>(null);
  const [approved, setApproved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = platform === "meta" ? "ads" : "google-ads";

  async function act(action: "preview" | "approve" | "publish") {
    const tenant = getActiveClientId();
    setBusy(true);
    setError("");
    if (action === "preview") {
      setReview(null);
      setApproved(false);
    }
    try {
      if (action === "preview" && beforeReview && !await beforeReview()) return;
      if (getActiveClientId() !== tenant) return;
      const segment = action === "publish" ? "publish" : `proposal/${action}`;
      const url = clientClientPath(`/studio/${base}/${encodeURIComponent(draftId)}/${segment}`);
      const init = { method: "POST", body: JSON.stringify(action === "preview" ? {} : { version: review?.version }) };
      if (action === "preview") {
        const response = await http<Review>(url, init);
        if (getActiveClientId() === tenant) {
          setReview(response);
          onEnrolled?.();
        }
      } else if (action === "approve") {
        await http(url, init);
        if (getActiveClientId() === tenant) setApproved(true);
      } else {
        const response = await http<{ draft: T }>(url, { ...init, timeoutMs: 180_000 });
        if (getActiveClientId() === tenant) onPublished(response.draft);
      }
    } catch (cause) {
      if (getActiveClientId() === tenant) {
        setError(cause instanceof Error ? cause.message : "Não foi possível concluir esta etapa.");
      }
    } finally { setBusy(false); }
  }

  const campaign = review?.snapshot.campaign;
  const account = review?.snapshot.account;
  const budget = review?.snapshot.budget;
  const formatMoney = (amount: number) => amount.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });
  return <div className="ds-notice">
    <button type="button" className="ds-button is-primary" disabled={busy || disabled}
      onClick={() => void act("preview")}>{review ? "Atualizar proposta" : "Revisar proposta"}</button>
    {review && campaign ? <>
      <p className="ds-caption">
        <strong>{String(campaign.name || "Campanha")}</strong> · versão {review.version.slice(0, 8)} ·
        {account ? ` conta ${account.act || account.customer_id}` : " conta indisponível"}
      </p>
      <p className="ds-caption">{String(campaign.objective || "")} · {String(campaign.start_date || "")}
        {review.snapshot.budget?.days && campaign.end_date ? ` a ${String(campaign.end_date)}` : ""} · criação pausada</p>
      {budget && budget.amount != null ? <p className="ds-caption">
        {formatMoney(budget.amount)}{budget.type === "daily" ? " por dia" : " no período"}
        {budget.type === "daily" && budget.planned_total != null
          ? ` · ${formatMoney(budget.planned_total)} planejados no período` : ""}
      </p> : null}
      <details>
        <summary>Ver conteúdo exato da proposta</summary>
        <pre style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere" }}>
          {JSON.stringify({ campanha: campaign, contexto: review.snapshot.context }, null, 2)}
        </pre>
      </details>
      {review.missing.length ? <p role="status">Confira: {review.missing.join(", ")}.</p> : null}
      {!review.can_approve ? <p role="status">Aprovação indisponível. Confira os campos, a conta e os acessos.</p> : null}
      {approved ? <button type="button" className="ds-button is-primary" disabled={busy || disabled}
        onClick={() => void act("publish")}>Criar campanha pausada</button>
        : <button type="button" className="ds-button" disabled={busy || disabled || !review.can_approve}
          onClick={() => void act("approve")}>Aprovar esta versão</button>}
    </> : null}
    {error ? <p className="studioError" role="alert">{error}</p> : null}
  </div>;
}
