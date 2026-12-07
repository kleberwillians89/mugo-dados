import IntelDigest from "../components/intel/IntelDigest";
import { useCallback, useState } from "react";
import { getActiveClient, getActiveClientName } from "../app/activeClient";
import { senderNotice, type SenderStatus } from "../app/emailMarketing";
import { openAppRoute } from "../app/routes";
import PageHeader from "../components/data/PageHeader";
import SegmentedControl from "../components/data/SegmentedControl";
import CampaignsPanel from "../components/email/CampaignsPanel";
import CartRecoveryPanel from "../components/email/CartRecoveryPanel";
import FlowsPanel from "../components/email/FlowsPanel";
import SenderPanel from "../components/email/SenderPanel";
import RelationshipLists from "../components/email/RelationshipLists";
import Shell from "../components/Shell";
import "../styles/emailMarketing.css";

type Tab = "campanhas" | "listas" | "fluxos" | "carrinho" | "remetente";
const TABS = [
  { id: "campanhas", label: "Campanhas" },
  { id: "listas", label: "Segmentações" },
  { id: "fluxos", label: "Automações" },
  { id: "carrinho", label: "Carrinhos abandonados" },
  { id: "remetente", label: "Configurações de envio" },
];

/** E-mail marketing (Resend) e recuperação de carrinho (e-mail + WhatsApp) da marca ativa. */
export default function EmailMarketing({ initialTab, crmMode, canOpenIntegrations = false, canOpenWhatsApp = false }: { initialTab?: Tab; crmMode?: "carrinho" | "fluxos" | "listas"; canOpenIntegrations?: boolean; canOpenWhatsApp?: boolean } = {}) {
  const [tab, setTab] = useState<Tab>(() => {
    const requested = new URLSearchParams(window.location.search).get("tab");
    return crmMode ?? initialTab ?? (TABS.some((item) => item.id === requested) ? requested as Tab : "campanhas");
  });
  const [status, setStatus] = useState<SenderStatus | null>(null);
  const role = String(getActiveClient()?.role || "").toLowerCase();
  // Alterar e enviar: equipe Mugô e admin do cliente (o backend confere de novo em cada chamada).
  const canEdit = ["agency_admin", "platform_admin", "client_admin", "owner", "admin", "account_manager"].includes(role);
  const onStatus = useCallback((next: SenderStatus) => setStatus(next), []);
  const notice = tab !== "remetente" ? senderNotice(status) : null;

  const title = crmMode === "carrinho" ? "Carrinhos abandonados" : crmMode === "fluxos" ? "Automações" : crmMode === "listas" ? "Segmentações" : "E-mail Marketing";
  return (
    <Shell title={title} variant="editorial">
      <div className="ds-page emPage">
        <PageHeader company={getActiveClientName()} title={title}
          dateline={<span>{crmMode ? "CRM · Relacionamento comercial" : "Crie e acompanhe campanhas de e-mail."}</span>}
          controls={crmMode ? undefined : <SegmentedControl ariaLabel="Seções" value={tab} onSelect={(id) => setTab(id as Tab)} options={TABS} />} />
        {tab === "campanhas" ? <IntelDigest consumer="email" title="Sugestões da Mugô IA" draftLabel="Criar rascunho de e-mail" canDraft={canEdit} /> : null}
        {/* O status do remetente é lido uma vez e vale para as três abas. */}
        <div hidden={tab !== "remetente"}><SenderPanel canEdit={canEdit} onStatus={onStatus} /></div>
        {notice ? <p className="emNotice">{notice}</p> : null}
        {tab === "campanhas" ? <CampaignsPanel canEdit={canEdit} /> : null}
        {tab === "listas" ? <RelationshipLists canEdit={canEdit} /> : null}
        {tab === "fluxos" ? <FlowsPanel canEdit={canEdit} sender={status} onOpenSender={() => crmMode ? openAppRoute("email_marketing", "tab=remetente") : setTab("remetente")}
          onOpenIntegrations={canOpenIntegrations ? () => openAppRoute("integrations") : undefined}
          onOpenCampaigns={canOpenWhatsApp ? () => openAppRoute("whatsapp", "area=bulk") : undefined} /> : null}
        {tab === "carrinho" ? <CartRecoveryPanel canEdit={canEdit} onOpenLists={() => crmMode ? openAppRoute("crm_segments") : setTab("listas")} /> : null}
      </div>
    </Shell>
  );
}
