import IntelInsightsPanel from "../components/intel/IntelInsightsPanel";
import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import BrandContextPanel from "../components/studio/BrandContextPanel";
import { getActiveClientId, getActiveClientName } from "../app/activeClient";
import { getPathForRoute, openAppRoute } from "../app/routes";
import Shell from "../components/Shell";
import PageHeader from "../components/data/PageHeader";
import ContentMatrix from "../components/studio/ContentMatrix";
import "../styles/studio.css";

const Calendar = lazy(() => import("./Calendar"));

export type SocialMediaTab = "matriz" | "calendario";

type SocialMediaProps = {
  /** Compatibilidade com os consumidores anteriores: controla a edição de Matriz/Criação. */
  canManage?: boolean;
  canViewSocial?: boolean;
  canViewCalendar?: boolean;
  canManageCalendar?: boolean;
  canApproveMatrix?: boolean;
  canViewInternalApproval?: boolean;
  canViewFinalApproval?: boolean;
  isAgency?: boolean;
  canViewSocialPerformance?: boolean;
  initialTab?: SocialMediaTab;
};

function sectionFromLocation(): SocialMediaTab {
  if (typeof window === "undefined") return "matriz";
  const pathname = window.location.pathname.toLowerCase();
  if (pathname.startsWith("/calendario") || pathname.startsWith("/aprovacao") || pathname.startsWith("/atendimento")) return "calendario";
  const requested = new URLSearchParams(window.location.search).get("aba") || window.location.hash.replace(/^#social-/, "");
  if (requested === "calendario" || requested === "calendar") return "calendario";
  return "matriz";
}

function allowedSection(requested: SocialMediaTab, canViewSocial: boolean, canViewCalendar: boolean): SocialMediaTab {
  if (requested === "calendario" && canViewCalendar) return requested;
  if (requested !== "calendario" && canViewSocial) return requested;
  return canViewCalendar ? "calendario" : "matriz";
}

/**
 * Social Media reúne Matriz e Calendário em seções verticais sem misturar permissões:
 * social_media.* controla a Matriz e calendar.* controla o Calendário. (O Planejador de Conteúdo saiu da tela.)
 * A Redação (editor de texto da iAgência) é uma página própria: pages/RedacaoPage.tsx.
 */
export default function Campaigns({
  canManage = true,
  canViewSocial = true,
  canViewCalendar = true,
  canManageCalendar = true,
  canApproveMatrix = false,
  canViewInternalApproval = false, canViewFinalApproval = false,
  isAgency = false,
  canViewSocialPerformance = false,
  initialTab,
}: SocialMediaProps) {
  const clientId = getActiveClientId();
  const clientName = getActiveClientName() || "empresa";
  // ?perfil=1 (atalho do Contexto da Marca) já abre o Perfil da marca do Calendário; o parâmetro sai do endereço.
  const [calendarRevision,setCalendarRevision] = useState(0);
  const [profileOpenRequest, setProfileOpenRequest] = useState(() =>
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("perfil") === "1" ? 1 : 0);
  useEffect(() => {
    if (new URLSearchParams(window.location.search).get("perfil") !== "1") return;
    window.history.replaceState({}, document.title, `${window.location.pathname}${window.location.hash}`);
  }, []);

  const openSection = useCallback((next: SocialMediaTab, updateUrl = true) => {
    const allowed = allowedSection(next, canViewSocial, canViewCalendar);
    const target = document.getElementById(`social-${allowed}`);
    target?.scrollIntoView?.({ behavior: "smooth", block: "start" });
    if (!updateUrl || typeof window === "undefined") return;
    window.history.pushState({}, document.title, `/social-media#social-${allowed}`);
  }, [canViewCalendar, canViewSocial]);

  useEffect(() => {
    const focus = () => openSection(initialTab || sectionFromLocation(), false);
    focus();
    const onPopState = () => focus();
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [initialTab, openSection]);

  return <Shell title="Social Media" variant="editorial"><div className="ds-page studioPage">
    <PageHeader company={clientName} title="Social Media" />
    {canViewSocial && canViewSocialPerformance ? <a className="ds-button" href={getPathForRoute("process_social")}
      onClick={(event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        openAppRoute("process_social");
      }}>Ver desempenho orgânico e pago</a> : null}
    {canViewSocial ? <BrandContextPanel clientId={clientId} /> : null}
    {canViewSocial ? <IntelInsightsPanel module="social_media" title="Tendências e pautas sugeridas" canGenerate={canManage}
      description="O que está em alta no segmento cruzado com o desempenho dos seus posts: pautas com gancho, legenda e roteiro. Mande ao Calendário como rascunho." /> : null}
    {canViewSocial ? <section id="social-matriz" className="socialWorkspaceSection" aria-labelledby="social-matriz-title">
      <header className="socialSectionHeader"><span>01</span><div><h2 id="social-matriz-title">Matriz Tática de Conteúdo</h2><p>Planejamento editorial do período escolhido (4 semanas por padrão, até 8).</p></div></header>
      {/* A esteira de agentes roda só por dentro (pedido do Briefing etc.): não aparece para ninguém. */}
      <ContentMatrix key={`matrix:${clientId}`} canManage={canManage} canApprove={canApproveMatrix} onOpenCalendar={canViewCalendar ? () => openSection("calendario") : undefined}
        onOpenInternalApproval={canViewInternalApproval ? () => openAppRoute("internal_approval") : undefined}
        onOpenFinalApproval={canViewFinalApproval ? () => openAppRoute("final_approval") : undefined}
        onCalendarChanged={()=>setCalendarRevision(v=>v+1)}
        onOpenBrandProfile={isAgency && canManageCalendar ? () => { setProfileOpenRequest((value) => value + 1); openSection("calendario"); } : undefined} />
    </section> : null}
    {canViewCalendar ? <section id="social-calendario" className="socialWorkspaceSection" aria-labelledby="social-calendario-title">
      <header className="socialSectionHeader"><span>02</span><div><h2 id="social-calendario-title">Calendário de Postagens</h2><p>O que vai ser publicado e o que já foi, no dia e na hora. Os pilares da Matriz aparecem em cada post.</p></div>
        {canViewSocial ? <button type="button" className="ds-link" onClick={() => document.getElementById("matrix-approval")?.scrollIntoView?.({ behavior: "smooth", block: "start" })}>Aprovação da Matriz</button> : null}</header>
      <Suspense fallback={<p>Carregando calendário…</p>}><Calendar key={`calendar:${clientId}`} embedded isAgency={isAgency} canManage={canManageCalendar} openProfileRequest={profileOpenRequest} refreshRevision={calendarRevision} showBrandContext={false} /></Suspense>
    </section> : null}
  </div></Shell>;
}
