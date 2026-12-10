import { DataHealthProvider } from "./app/DataHealthContext";
import { requestNewProject } from "./app/newProjectRequest";
import MugoIAAssist from "./components/mugoIA/MugoIAAssist";
import { ASSIST_SCREENS, MugoIAAssistContext, assistScreen, type AssistValue } from "./components/mugoIA/assist";
import { PLANNING_TOOLS } from "./app/planningTools";
import { DataHealthSummary } from "./components/data/DataFreshness";
import { markReadStage } from "./app/readPerformance";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { Session } from "@supabase/auth-js";
import {
  disableLocalAuth,
  getSupabaseBootstrapError,
  isLocalAuthEnabled,
  supabase,
} from "./app/supabase";
import type { FirstAccessState, MyOrganizationInvitation } from "./app/organizations";
import { type OrganizationContext, getMyPendingInvitations, listClients, openPlatformCompany, setApiAccessToken, type ClientMembership, type PendingInvitation, type PlatformCompany } from "./app/api";
import {
  getCurrentAppRoute,
  getPublicAppRouteFromPath,
  navigateToAppRoute,
  openAppRoute,
  type AppRoute, approvalTokenFromPath,
} from "./app/routes";
import { routeAfterInvitationAccepted, shouldOpenHomeAfterSignIn } from "./app/authNavigation";
import { canonicalizeClientId, clearTenantBrowserState, getActiveClient, getPreferredClient, MUGO_APP_NAME, setActiveClient } from "./app/activeClient";
import { setActiveConnectionId } from "./app/connectionState";
import CrmWorkspaceNav from "./components/CrmWorkspaceNav";
import { canViewAppRoute, canViewCommercialRoute, OPT_IN_CODES } from "./app/teamRules";
import { WorkContext, type WorkValue } from "./app/WorkContext";
import { reportTokenFromPath } from "./app/monthlyReport";
import type { MyAccess } from "./app/team";
import AppNavigation, { type NavigationUser } from "./components/shell/AppNavigation";
import Login from "./pages/Login";
import DashboardErrorBoundary from "./components/dashboard/DashboardErrorBoundary";
import MugoLogo from "./components/MugoLogo";
import "./components/mugo-logo.css";
import { DashboardDataProvider } from "./app/DashboardDataContext";
import { dashboardApiPilotSelected } from "./app/dashboardApiPilot";
// Páginas legais só carregam quando alguém abre /termos, /privacidade… (antes iam junto em toda tela).
const PrivacyPage = lazy(() => import("./pages/LegalPages").then((m) => ({ default: m.PrivacyPage })));
const DataDeletionPage = lazy(() => import("./pages/LegalPages").then((m) => ({ default: m.DataDeletionPage })));
const DataProtectionPage = lazy(() => import("./pages/LegalPages").then((m) => ({ default: m.DataProtectionPage })));
const TermsPage = lazy(() => import("./pages/LegalPages").then((m) => ({ default: m.TermsPage })));

const loadOnboarding = () => import("./pages/Onboarding");
const loadDashboard = () => import("./pages/Dashboard");
const loadGoogleAnalytics = () => import("./pages/GoogleAnalytics");
const loadEcommerce = () => import("./pages/Ecommerce");
const Goals = lazy(() => import("./pages/Goals"));
const Home = lazy(() => import("./pages/Home"));
const ProcessEntry = lazy(() => import("./pages/ProcessEntry"));
const ApprovalWorkspace = lazy(() => import("./pages/ApprovalWorkspace"));
const MediaOn = lazy(() => import("./pages/MediaOn"));
const Tasks = lazy(() => import("./pages/Tasks"));
const AgencyTasks = lazy(() => import("./pages/AgencyTasks"));
const MyTasks = lazy(() => import("./pages/MyTasks"));
const Central = lazy(() => import("./pages/Central"));
const Clipping = lazy(() => import("./pages/Clipping"));
const BrandHealthPage = lazy(() => import("./pages/BrandHealthPage"));
const ChannelsPage = lazy(() => import("./pages/ChannelsPage"));
const Benchmark = lazy(() => import("./pages/Benchmark"));
const Engagement = lazy(() => import("./pages/Engagement"));
const SocialReport = lazy(() => import("./pages/SocialReport"));
const BrandAI = lazy(() => import("./pages/BrandAI"));
const MugoIA = lazy(() => import("./pages/MugoIA"));
const ChatWidget = lazy(() => import("./components/studio/ChatWidget"));
const Creators = lazy(() => import("./pages/Creators"));
const Users = lazy(() => import("./pages/Users"));
const OrganizationWorkspace = lazy(() => import("./pages/OrganizationWorkspace"));
const OrganizationFirstAccess = lazy(() => import("./pages/OrganizationAccountActions").then(m => ({ default: m.OrganizationFirstAccess })));
const OrganizationInvitations = lazy(() => import("./pages/OrganizationAccountActions").then(m => ({ default: m.OrganizationInvitations })));
const Automations = lazy(() => import("./pages/Automations"));
const ClientTasksPage = lazy(() => import("./pages/Tasks").then((m) => ({ default: m.ClientTasksPage })));
const Campaigns = lazy(() => import("./pages/Campaigns"));
const RedacaoPage = lazy(() => import("./pages/RedacaoPage"));
const BriefingPage = lazy(() => import("./pages/BriefingPage"));
const LibraryPage = lazy(() => import("./pages/LibraryPage"));
const ProjectsPage = lazy(() => import("./pages/ProjectsPage"));
const AiUsage = lazy(() => import("./pages/AiUsage"));
const IntelAdmin = lazy(() => import("./pages/IntelAdmin"));
const IntegrationHealth = lazy(() => import("./pages/IntegrationHealth"));
const EmailMarketing = lazy(() => import("./pages/EmailMarketing"));
const Capture = lazy(() => import("./pages/Capture"));
const CustomerValue = lazy(() => import("./pages/CustomerValue"));
const AiActions = lazy(() => import("./pages/AiActions"));
const Plan = lazy(() => import("./pages/Plan"));
const PlansAdmin = lazy(() => import("./pages/PlansAdmin"));
const ClientApproval = lazy(() => import("./pages/ClientApproval"));
const PublicReport = lazy(() => import("./pages/PublicReport"));
const GoalsSummary = lazy(() => import("./components/GoalsSummary"));
const SalesOrigin = lazy(() => import("./pages/SalesOrigin"));
const WhatsApp = lazy(() => import("./pages/WhatsApp"));
const loadCustomers = () => import("./pages/Customers");
const loadCompanies = () => import("./pages/Companies");
const loadIntelligence = () => import("./pages/Intelligence");
const loadNotFound = () => import("./pages/NotFound");
const loadAcceptInvitation = () => import("./pages/AcceptInvitation");

const Onboarding = lazy(loadOnboarding);
const Dashboard = lazy(loadDashboard);
const GoogleAnalytics = lazy(loadGoogleAnalytics);
const Ecommerce = lazy(loadEcommerce);
const Customers = lazy(loadCustomers);
const Companies = lazy(loadCompanies);
const Intelligence = lazy(loadIntelligence);
const NotFound = lazy(loadNotFound);
const AccessRestricted = lazy(() => import("./pages/AccessRestricted"));
const ClaudeConnect = lazy(() => import("./pages/ClaudeConnect"));
const AcceptInvitation = lazy(loadAcceptInvitation);

type AppView = "loading" | "bootstrap-error" | "login" | "setup" | "dashboard" | "accept-invitation";

const AUTH_BOOTSTRAP_RETRY_MS = 350;
const AUTH_BOOTSTRAP_RETRY_ATTEMPTS = 3;
const AUTH_DEBUG = import.meta.env.DEV && import.meta.env.VITE_AUTH_DEBUG === "true";

function authDebug(event: string, payload?: Record<string, unknown>) {
  if (!AUTH_DEBUG) return;
  if (payload) {
    console.info(`[auth-debug] ${event}`, payload);
    return;
  }
  console.info(`[auth-debug] ${event}`);
}

/** client_id do retorno de OAuth de integração (?meta_oauth|google_oauth|shopify_oauth=...&client_id=...). */
function oauthReturnClientIdFromUrl(): string {
  try {
    const search = new URLSearchParams(window.location.search);
    const isOauthReturn =
      search.has("meta_oauth") || search.has("google_oauth") || search.has("shopify_oauth");
    if (!isOauthReturn) return "";
    return canonicalizeClientId(search.get("client_id"));
  } catch {
    return "";
  }
}

function hasSupabaseCallbackSignalInUrl(): boolean {
  try {
    const search = new URLSearchParams(window.location.search);
    if (
      search.has("code") ||
      search.has("access_token") ||
      search.has("error") ||
      search.has("error_description")
    ) {
      return true;
    }

    const hash = new URLSearchParams(window.location.hash.replace(/^#/, ""));
    return Boolean(
      hash.get("access_token") ||
      hash.get("refresh_token") ||
      hash.get("error") ||
      hash.get("error_description")
    );
  } catch {
    return false;
  }
}

function hasSetupSignalInUrl(): boolean {
  try {
    const search = new URLSearchParams(window.location.search);
    return (
      search.get("onboarding") === "1" ||
      search.has("meta_oauth") ||
      search.has("handoff")
    );
  } catch {
    return false;
  }
}

function clearSetupUrlParams() {
  try {
    const url = new URL(window.location.href);
    const params = url.searchParams;
    params.delete("meta_oauth");
    params.delete("handoff");
    params.delete("error");
    params.delete("view");
    params.delete("onboarding");
    params.delete("client_id");
    const next = `${url.pathname}${params.toString() ? `?${params.toString()}` : ""}`;
    window.history.replaceState({}, document.title, next);
  } catch {
    // no-op
  }
}

function toErrorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  if (typeof error === "string" && error.trim()) return error;
  return "Erro ao carregar a configuração do Mugoverso.";
}

// Antes da sessão/empresa existirem: só o produto e o estado.
function AppLoading() {
  return (
    <main className="appBootShell" aria-busy="true" aria-live="polite">
      <header className="appBootHeader">
        <MugoLogo variant="symbol" className="appBootMark" alt="" />
        <div><strong>{MUGO_APP_NAME}</strong></div>
      </header>
      <section className="appBootContent">
        <div className="appBootIntro">
          <span className="appBootSpinner" aria-hidden="true" />
          <p>Carregando…</p>
        </div>
      </section>
    </main>
  );
}

function AppBootstrapError({ onRetry }: { onRetry: () => void }) {
  return (
    <main className="appBootShell" aria-live="polite">
      <header className="appBootHeader">
        <MugoLogo variant="symbol" className="appBootMark" alt="" />
        <div><strong>{MUGO_APP_NAME}</strong></div>
      </header>
      <section className="appBootContent">
        <div className="appBootIntro" role="alert">
          <p>Não foi possível carregar sua empresa agora. Sua sessão foi preservada.</p>
          <button type="button" className="ds-button is-primary" onClick={onRetry}>
            Tentar novamente
          </button>
        </div>
      </section>
    </main>
  );
}

// Dentro do frame (sidebar já visível): carregamento da página, sem repetir a marca.
function PageLoading() {
  return (
    <div className="appPageLoading" role="status" aria-live="polite">
      <span className="appBootSpinner" aria-hidden="true" />
      Carregando…
    </div>
  );
}

// Perfil somente-leitura (cliente final) nunca acessa configuração de OAuth,
// reconexões nem detalhe técnico de integração — só quem gerencia a conta
// (agency_admin/client_admin/owner/admin) chega em "Integrações".
// Identidade exibida na área da conta: nome do perfil quando existir; senão a
// parte local do e-mail. Só leitura da sessão já carregada pelo Supabase.
function resolveNavigationUser(session: Session | null, localMode: boolean): NavigationUser | null {
  if (localMode) return { name: "Modo local", email: null };
  const user = session?.user;
  if (!user) return null;
  const metadata = (user.user_metadata || {}) as Record<string, unknown>;
  const fullName = String(metadata.full_name || metadata.name || "").trim();
  const email = String(user.email || "").trim();
  return { name: fullName || email.split("@")[0] || "Conta", email: email || null };
}

function isReadOnlyClientRole(role: string | null | undefined): boolean {
  const normalized = String(role || "").toLowerCase();
  return !["platform_admin", "agency_admin", "client_admin", "owner", "admin"].includes(normalized);
}

async function resolveTenantBootstrap(userId: string): Promise<{ platformAdmin: boolean; agencyAdmin: boolean; clients: ClientMembership[] }> {
  if (!supabase) return { platformAdmin: false, agencyAdmin: false, clients: [] };
  const [adminResult, membershipsResult] = await Promise.all([
    supabase.from("platform_admins").select("user_id").eq("user_id", userId).maybeSingle(),
    supabase.from("client_memberships").select("client_id,role").eq("user_id", userId),
  ]);
  if (membershipsResult.error) throw membershipsResult.error;
  const platformAdmin = Boolean(adminResult.data) && !adminResult.error;
  const membershipRows = membershipsResult.data || [];
  const agencyAdmin = membershipRows.some((row) => String(row.role || "") === "agency_admin");
  // Lifecycle is checked by the authenticated API; status is not granted to
  // browser SQL. Do not reconstruct inaccessible/inactive companies from membership.
  const response = await listClients();
  // Defense in depth: a non-global session can never acquire a new tenant
  // or an administrative role merely from a company-list response.
  const ownRoles = new Map(membershipRows.map(row => [canonicalizeClientId(row.client_id), String(row.role || "")]));
  const authorizedRows = (response.clients || []).filter(row => platformAdmin || agencyAdmin || ownRoles.has(canonicalizeClientId(row.client_id)));
  const nativeIds = new Set(authorizedRows.map(row => row.client_id));
  const candidates = authorizedRows.filter(row =>
    row.client_id === canonicalizeClientId(row.client_id) || !nativeIds.has(canonicalizeClientId(row.client_id))
  ).map(row => ({...row, client_id: canonicalizeClientId(row.client_id),
    role: platformAdmin || agencyAdmin ? row.role : ownRoles.get(canonicalizeClientId(row.client_id)) || "viewer"}));
  const clients = [...new Map(candidates.map(client => [client.client_id, client])).values()];
  return { platformAdmin, agencyAdmin, clients };
}

/** A raiz abre o Início; toda URL profunda permanece exatamente onde foi solicitada. */
function openingRoute(): AppRoute {
  return getCurrentAppRoute();
}

function PrivateApp() {
  const authBootstrapError = getSupabaseBootstrapError();
  const [session, setSession] = useState<Session | null>(null);
  const [view, setView] = useState<AppView>("loading");
  const [route, setRoute] = useState<AppRoute>(openingRoute);
  const [bootError, setBootError] = useState<string | null>(authBootstrapError);
  const [authInitializing, setAuthInitializing] = useState(true);
  const [localMode, setLocalMode] = useState(() => isLocalAuthEnabled());
  const [clients, setClients] = useState<ClientMembership[]>([]);
  const [management, setManagement] = useState<{userId:string;items:OrganizationContext[];failed?:boolean;firstAccess?:FirstAccessState|null;invitations?:MyOrganizationInvitation[]}|null>(null);
  const [organizationInvitesSkipped,setOrganizationInvitesSkipped]=useState<string|null>(null);
  const [selectedOrganization,setSelectedOrganization] = useState<{userId:string;id:string}|null>(null);
  const [organizationSection,setOrganizationSection]=useState<"dashboard"|"companies"|"users">("dashboard");
  const managementPilot = import.meta.env.VITE_ORGANIZATION_PILOT === "true";
  const [managementRevision,setManagementRevision]=useState(0);
  const sessionUserId=session?.user.id||"";
  const organizations=management?.userId===sessionUserId?management.items:[];
  const activeOrganization=selectedOrganization?.userId===sessionUserId?organizations.find(o=>o.organization_id===selectedOrganization.id):undefined;
  const managementReady=management?.userId===sessionUserId;
  useEffect(()=>{
    if(!managementPilot||localMode||!sessionUserId)return;
    let alive=true;
    const abort=new AbortController();
    setManagement(null);
    // Account-scoped pending steps (first access, invitations) are read with the
    // same verified session; their failure never grants anything.
    import("./app/organizations").then(async ({listOrganizationContexts,readFirstAccess,listMyOrganizationInvitations})=>{
      const [items,firstAccess,invitations]=await Promise.all([
        listOrganizationContexts(sessionUserId,abort.signal),
        readFirstAccess(sessionUserId,abort.signal).catch(()=>null),
        listMyOrganizationInvitations(sessionUserId,abort.signal).catch(()=>[]),
      ]);
      return {items,firstAccess:firstAccess?.pending?firstAccess:null,invitations};
    })
      .then(({items,firstAccess,invitations})=>{if(alive)setManagement({userId:sessionUserId,items,firstAccess,invitations});})
      .catch(()=>{if(alive)setManagement({userId:sessionUserId,items:[],failed:true});});
    return ()=>{alive=false;abort.abort();};
  },[managementPilot,localMode,sessionUserId,managementRevision]);
  const [platformAdmin, setPlatformAdmin] = useState(false);
  const [agencyAdmin, setAgencyAdmin] = useState(false);
  const [activeClientId, setActiveClientId] = useState("");
  const [tenantReady, setTenantReady] = useState(false);
  const [myAccess, setMyAccess] = useState<MyAccess | null>(null);
  const [pendingInvitations, setPendingInvitations] = useState<PendingInvitation[]>([]);
  const [resolvedUserId, setResolvedUserId] = useState<string | null>(null);
  const authBootstrapCompletedRef = useRef(false);
  const knownSessionUserRef = useRef<string | null>(null);
  const bootstrapRunRef = useRef<{ key: string; token: symbol; promise: Promise<void> } | null>(null);
  // Evita reabrir a tela de aceitação de convite depois que o usuário
  // escolheu "Pular por agora" na mesma sessão.
  const invitationPromptDismissedRef = useRef(false);
  // Tenant de destino logo após entrar pelo onboarding (link de ativação ou
  // aceitação explícita de invitation). Só é honrado quando a membership
  // correspondente aparece na lista já validada pelo backend — nunca confia
  // num client_id solto do frontend. Consumido uma única vez.
  const preferredClientIdRef = useRef<string | null>(null);

  useEffect(() => {
    setApiAccessToken(localMode ? null : session?.access_token ?? null);
  }, [localMode, session]);

  const resolveAuthenticatedView = useCallback(
    async (
      candidateSession?: Session | null,
      requestedRoute: AppRoute = route,
      isCurrent: () => boolean = () => true
    ) => {
      const activeSession = candidateSession ?? session;
      if (!activeSession && !localMode) {
        authDebug("route.decision", {
          target: "login",
          reason: "missing_session",
        });
        setView("login");
        return;
      }

      // O retorno de OAuth chega em "/?onboarding=1&meta_oauth=…&handoff=…".
      // Normalizar para /meta descartaria a query antes de o Onboarding
      // consumir o handoff, então o sinal de setup tem precedência.
      if (
        requestedRoute === "meta" &&
        window.location.pathname !== "/meta" &&
        !hasSetupSignalInUrl()
      ) {
        navigateToAppRoute("meta", { replace: true });
      }

      const sameAuthenticatedContext =
        Boolean(activeSession?.user.id) && resolvedUserId === activeSession?.user.id;
      if (sameAuthenticatedContext) {
        if (pendingInvitations.length > 0 && !invitationPromptDismissedRef.current) {
          setView("accept-invitation");
          return;
        }
        if (requestedRoute === "companies" && !platformAdmin && !agencyAdmin) {
          setBootError("Você não tem permissão para acessar a administração de empresas.");
          navigateToAppRoute("meta", { replace: true });
          setRoute("meta");
        }
        const wantsSetupView = requestedRoute === "integrations" || hasSetupSignalInUrl();
        if (wantsSetupView && isReadOnlyClientRole(getActiveClient()?.role)) {
          navigateToAppRoute("meta", { replace: true });
          setRoute("meta");
          setView("dashboard");
          return;
        }
        setView(wantsSetupView ? "setup" : "dashboard");
        return;
      }

      setView("loading");
      setBootError(null);
      setTenantReady(false);
      markReadStage("tenant_start");

      if (!localMode) {
        const bootstrap = await resolveTenantBootstrap(activeSession?.user.id || "");
        if (!isCurrent()) return;
        setPlatformAdmin(bootstrap.platformAdmin);
        setAgencyAdmin(bootstrap.agencyAdmin);
        if (requestedRoute === "companies" && !bootstrap.platformAdmin && !bootstrap.agencyAdmin) {
          setBootError("Você não tem permissão para acessar a administração de empresas.");
          navigateToAppRoute("meta", { replace: true });
          setRoute("meta");
          requestedRoute = "meta";
        }
        const availableClients = bootstrap.clients;
        setClients(availableClients);
        setResolvedUserId(activeSession?.user.id || null);

        // Usuário JÁ existente que entrou por um link de ativação: aceita
        // EXPLICITAMENTE o convite (a membership é derivada da invitation no
        // backend — nunca de client_id do frontend). Só verifica num retorno
        // de autenticação ou quando ainda não há nenhuma empresa vinculada,
        // para não incomodar o retorno normal.
        let pending: PendingInvitation[] = [];
        const shouldCheckInvitations =
          !invitationPromptDismissedRef.current &&
          (hasSupabaseCallbackSignalInUrl() || availableClients.length === 0);
        if (shouldCheckInvitations) {
          try {
            const response = await getMyPendingInvitations();
            const memberIds = new Set(availableClients.map((client) => client.client_id));
            pending = (response.invitations || []).filter(
              (invitation) => !memberIds.has(canonicalizeClientId(invitation.client_id))
            );
          } catch {
            pending = [];
          }
        }
        if (!isCurrent()) return;
        setPendingInvitations(pending);

        const stored = getPreferredClient();
        // O tenant recém-entrado pelo onboarding vence o activeClient antigo,
        // mas só se a membership realmente existe na lista validada pelo
        // backend. Caso contrário, o comportamento anterior é preservado.
        const preferredClientId = preferredClientIdRef.current
          ? canonicalizeClientId(preferredClientIdRef.current)
          : "";
        const preferredClient = preferredClientId
          ? availableClients.find((client) => client.client_id === preferredClientId)
          : undefined;
        if (preferredClient) preferredClientIdRef.current = null;
        // Retorno de OAuth (Meta/Google/Shopify): reabre a empresa que iniciou
        // a conexão, desde que ela esteja na lista validada pelo backend. Sem
        // isso o boot podia cair em outra empresa e o Onboarding recusava o
        // retorno ("não corresponde à empresa ativa").
        const oauthReturnClientId = oauthReturnClientIdFromUrl();
        const oauthReturnClient = oauthReturnClientId
          ? availableClients.find((client) => client.client_id === oauthReturnClientId)
          : undefined;
        const selected =
          preferredClient ||
          oauthReturnClient ||
          availableClients.find((client) => client.client_id === stored?.id) ||
          availableClients[0];
        if (selected) {
          setActiveClient({
            id: selected.client_id,
            name: selected.name,
            role: selected.role,
          });
          setActiveClientId(selected.client_id);
          setTenantReady(true);
          markReadStage("tenant_ready");
        } else {
          clearTenantBrowserState();
          setActiveClientId("");
        }

        if (pending.length > 0) {
          setView("accept-invitation");
          return;
        }

        if (!selected) {
          if (bootstrap.platformAdmin) {
            setActiveClientId("");
            setView("dashboard");
            return;
          }
          setBootError("Sua conta ainda não está vinculada a nenhuma empresa.");
          setView("dashboard");
          return;
        }
      }

      // Novo usuário que chegou por um link de onboarding: o backend gravou
      // invitation_id nos metadados do Supabase ao emitir o link e o trigger
      // já criou a membership. Cai direto nas Integrações da empresa, sem
      // depender do activeClient anterior. Login normal (sem invitation_id nos
      // metadados) nunca entra aqui — Cenário C segue para o dashboard. viewer
      // é barrado pela guarda de rota logo abaixo.
      const linkInvitationId = String(
        (activeSession?.user?.user_metadata as Record<string, unknown> | undefined)?.invitation_id || ""
      ).trim();
      if (
        !localMode &&
        requestedRoute !== "integrations" &&
        linkInvitationId &&
        hasSupabaseCallbackSignalInUrl() &&
        !isReadOnlyClientRole(getActiveClient()?.role)
      ) {
        navigateToAppRoute("integrations", { replace: true });
        setRoute("integrations");
        requestedRoute = "integrations";
      }

      if (requestedRoute === "not_found") {
        setView("dashboard");
        return;
      }

      if (requestedRoute === "companies") {
        setView("dashboard");
        return;
      }

      if (requestedRoute === "integrations") {
        if (isReadOnlyClientRole(getActiveClient()?.role)) {
          navigateToAppRoute("meta", { replace: true });
          setRoute("meta");
          setView("dashboard");
          return;
        }
        setView("setup");
        return;
      }

      if (requestedRoute === "google") {
        authDebug("route.decision", {
          target: requestedRoute,
          reason: `authenticated_${requestedRoute}_report`,
        });
        setView("dashboard");
        return;
      }

      if (hasSetupSignalInUrl()) {
        if (isReadOnlyClientRole(getActiveClient()?.role)) {
          navigateToAppRoute("meta", { replace: true });
          setRoute("meta");
          setView("dashboard");
          return;
        }
        setView("setup");
        return;
      }
      // O shell autenticado não espera integrações nem relatórios. Cada página
      // carrega seus dados progressivamente e mantém seu último estado válido.
      setView("dashboard");
    },
    [agencyAdmin, localMode, pendingInvitations, platformAdmin, resolvedUserId, route, session]
  );

  const runAuthenticatedBootstrap = useCallback(
    (candidateSession: Session | null, requestedRoute: AppRoute, force = false): Promise<void> => {
      const key = `${candidateSession?.user.id || "local"}:${requestedRoute}`;
      const current = bootstrapRunRef.current;
      if (!force && current?.key === key) return current.promise;

      const token = Symbol(key);
      const promise: Promise<void> = resolveAuthenticatedView(
        candidateSession,
        requestedRoute,
        () => bootstrapRunRef.current?.token === token
      )
        .catch((error: unknown) => {
          if (bootstrapRunRef.current?.token !== token) return;
          authDebug("tenant_bootstrap.error", { message: toErrorMessage(error) });
          // Falhas temporárias de API, rede ou autorização não invalidam a
          // sessão. O usuário decide quando repetir o bootstrap.
          setView("bootstrap-error");
        })
        .finally(() => {
          if (bootstrapRunRef.current?.token === token) bootstrapRunRef.current = null;
        });
      bootstrapRunRef.current = { key, token, promise };
      return promise;
    },
    [resolveAuthenticatedView]
  );

  useEffect(() => {
    let mounted = true;
    const authClient = supabase;

    const bootstrapAuth = async () => {
      markReadStage("auth_start");
      const callbackSignal = hasSupabaseCallbackSignalInUrl();
      authDebug("bootstrap.start", { callbackSignalInUrl: callbackSignal });

      if (localMode) {
        if (!mounted) return;
        const localClientId = getActiveClient()?.id || "";
        setActiveClientId(localClientId);
        setTenantReady(Boolean(localClientId));
        setSession(null);
        setBootError(null);
        setView("dashboard");
        setAuthInitializing(false);
        return;
      }

      if (!authClient || authBootstrapError) {
        authDebug("bootstrap.config_error", {
          message: authBootstrapError || "supabase_client_unavailable",
        });
        if (!mounted) return;
        setSession(null);
        setBootError(authBootstrapError || "Supabase Auth nao esta configurado no frontend.");
        setView("login");
        setAuthInitializing(false);
        return;
      }

      try {
        const first = await authClient.auth.getSession();
        if (first.error) {
          authDebug("getSession.error", { message: first.error.message });
        }

        let nextSession = first.data.session ?? null;
        authDebug("getSession.result", {
          hasSession: !!nextSession,
          userId: nextSession?.user?.id ?? null,
        });

        if (!nextSession && callbackSignal) {
          for (let attempt = 1; attempt <= AUTH_BOOTSTRAP_RETRY_ATTEMPTS; attempt += 1) {
            await new Promise<void>((resolve) => {
              window.setTimeout(resolve, AUTH_BOOTSTRAP_RETRY_MS);
            });

            const retry = await authClient.auth.getSession();
            if (retry.error) {
              authDebug("getSession.retry.error", {
                attempt,
                message: retry.error.message,
              });
            }
            nextSession = retry.data.session ?? null;
            authDebug("getSession.retry.result", {
              attempt,
              hasSession: !!nextSession,
              userId: nextSession?.user?.id ?? null,
            });
            if (nextSession) break;
          }
        }

        if (!mounted) return;
        knownSessionUserRef.current = nextSession?.user.id ?? null;
        setSession(nextSession);
        if (nextSession) markReadStage("auth_ready");
      } catch (error: unknown) {
        if (!mounted) return;
        authDebug("getSession.exception", { message: toErrorMessage(error) });
        setSession(null);
      } finally {
        if (mounted) {
          authBootstrapCompletedRef.current = true;
          setAuthInitializing(false);
        }
      }
    };

    void bootstrapAuth();

    if (!authClient || authBootstrapError) {
      return () => {
        mounted = false;
      };
    }

    const { data: sub } = authClient.auth.onAuthStateChange((event, next) => {
      if (!mounted) return;
      const nextSession = next ?? null;
      const nextUserId = nextSession?.user.id ?? null;
      const openHome = shouldOpenHomeAfterSignIn({
        event,
        bootstrapCompleted: authBootstrapCompletedRef.current,
        knownUserId: knownSessionUserRef.current,
        nextUserId,
        requestedRoute: route,
        hasSetupSignal: hasSetupSignalInUrl(),
      });
      authDebug("onAuthStateChange", {
        event,
        hasSession: !!nextSession,
        userId: nextSession?.user?.id ?? null,
      });
      // Invalidate the previous authenticated context even on an account
      // switch without an intervening SIGNED_OUT event.
      if (knownSessionUserRef.current && knownSessionUserRef.current !== nextUserId) {
        clearTenantBrowserState();
        setClients([]);
        setActiveClientId("");
        setTenantReady(false);
        setMyAccess(null);
        setPlatformAdmin(false);
        setAgencyAdmin(false);
        setPendingInvitations([]);
        setResolvedUserId(null);
        setManagement(null);
        setSelectedOrganization(null);
        invitationPromptDismissedRef.current = false;
        setView(nextSession ? "loading" : "login");
      }
      setSession(nextSession);
      setAuthInitializing(false);
      knownSessionUserRef.current = nextUserId;
      if (openHome) {
        navigateToAppRoute("home", { replace: true });
        setRoute("home");
      }
      if (!nextSession) {
        clearTenantBrowserState();
      setClients([]);
      setActiveClientId("");
      setTenantReady(false);
        setPendingInvitations([]);
        setManagement(null);
        setSelectedOrganization(null);
        invitationPromptDismissedRef.current = false;
        setResolvedUserId(null);
        clearSetupUrlParams();
        setBootError(null);
        setView("login");
      }
    });

    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, [authBootstrapError, localMode]);

  useEffect(() => {
    const handlePopState = () => {
      setRoute(getCurrentAppRoute());
    };

    window.addEventListener("popstate", handlePopState);
    return () => {
      window.removeEventListener("popstate", handlePopState);
    };
  }, []);

  useEffect(() => {
    if (authInitializing) {
      setView("loading");
      return;
    }
    if (localMode) {
      setView("dashboard");
      return;
    }
    if (!session) {
      setView("login");
      return;
    }
    void runAuthenticatedBootstrap(session, route);
  }, [authInitializing, localMode, route, runAuthenticatedBootstrap, session]);

  useEffect(() => {
    if (view !== "dashboard" || (!session && !localMode)) return;
    const preload = () => {
      void Promise.allSettled([
        loadDashboard(),
        loadGoogleAnalytics(),
        loadOnboarding(),
        loadNotFound(),
        loadIntelligence(),
        ...(platformAdmin ? [loadCompanies()] : []),
      ]);
    };
    const idleWindow = window as Window & {
      requestIdleCallback?: (callback: () => void, options?: { timeout: number }) => number;
      cancelIdleCallback?: (handle: number) => void;
    };
    if (idleWindow.requestIdleCallback) {
      const handle = idleWindow.requestIdleCallback(preload, { timeout: 2500 });
      return () => idleWindow.cancelIdleCallback?.(handle);
    }
    const handle = window.setTimeout(preload, 1200);
    return () => window.clearTimeout(handle);
  }, [localMode, platformAdmin, session, view]);

  const openRoute = useCallback(
    (nextRoute: AppRoute) => {
      navigateToAppRoute(nextRoute);
      setRoute(nextRoute);
    },
    []
  );

  async function handleLogout() {
    setManagement(null);
    setSelectedOrganization(null);
    clearTenantBrowserState();
    setActiveConnectionId(null);
    setResolvedUserId(null);
    setPendingInvitations([]);
    invitationPromptDismissedRef.current = false;
    if (localMode) {
      disableLocalAuth();
      setLocalMode(false);
      clearSetupUrlParams();
      setSession(null);
      setBootError(null);
      setAuthInitializing(false);
      setView("login");
      return;
    }
    if (!supabase) {
      authDebug("logout", { cleared: true, mode: "no_supabase_client" });
      clearSetupUrlParams();
      setSession(null);
      setBootError(authBootstrapError);
      setAuthInitializing(false);
      setView("login");
      return;
    }
    try {
      await supabase.auth.signOut();
    } finally {
      authDebug("logout", { cleared: true });
      clearSetupUrlParams();
      setSession(null);
      setBootError(null);
      setAuthInitializing(false);
      setView("login");
    }
  }

  const handleSetupCompleted = useCallback(async () => {
    clearSetupUrlParams();
    openRoute("meta");
    setView("dashboard");
  }, [openRoute]);

  const handleInvitationsAccepted = useCallback(
    async (accepted?: { clientId: string | null; role: string | null }) => {
      // Reprocessa o bootstrap para trazer a nova membership ao seletor de
      // empresas. O tenant e o papel de destino vêm da invitation aceita e
      // validada pelo backend (RPC accept_user_invitation) — nunca do
      // activeClient antigo do localStorage. Quem gerencia integrações cai
      // direto nas Integrações; viewer segue para o dashboard (guard de rota).
      preferredClientIdRef.current = accepted?.clientId ?? null;
      setPendingInvitations([]);
      clearSetupUrlParams();
      setResolvedUserId(null);
      setView("loading");
      openRoute(routeAfterInvitationAccepted(accepted?.role ?? null));
    },
    [openRoute]
  );

  const handleSkipInvitations = useCallback(() => {
    invitationPromptDismissedRef.current = true;
    setPendingInvitations([]);
    clearSetupUrlParams();
    setResolvedUserId(null);
    setView("loading");
    void runAuthenticatedBootstrap(session, route, true);
  }, [route, runAuthenticatedBootstrap, session]);

  const handlePasswordLoginSuccess = useCallback(
    async (nextSession: Session | null) => {
      setSession(nextSession);
      await runAuthenticatedBootstrap(nextSession ?? session, route, true);
    },
    [route, runAuthenticatedBootstrap, session]
  );

  const handleBootstrapRetry = useCallback(() => {
    setView("loading");
    void runAuthenticatedBootstrap(session, route, true);
  }, [route, runAuthenticatedBootstrap, session]);

  const handleLocalLogin = useCallback(() => {
    const localClientId = getActiveClient()?.id || "";
    setLocalMode(true);
    setBootError(null);
    setSession(null);
    setAuthInitializing(false);
    setActiveClientId(localClientId);
    setTenantReady(Boolean(localClientId));
    setView("dashboard");
  }, []);

  const handleClientChange = useCallback((clientId: string) => {
    const canonicalId = canonicalizeClientId(clientId);
    const client = clients.find((item) => item.client_id === canonicalId);
    if (!client) return;
    setSelectedOrganization(null);
    setTenantReady(false);
    markReadStage("tenant_start");
    clearTenantBrowserState({ preserveCaches: true });
    setActiveClient({ id: client.client_id, name: client.name, role: client.role });
    setActiveConnectionId(null);
    setActiveClientId(client.client_id);
    setTenantReady(true);
    markReadStage("tenant_ready");
  }, [clients]);

  /** Alerta da Mugô IA: abre a tela na empresa do alerta (troca a empresa antes, se for outra). */
  const openRouteIn = useCallback((clientId: string, nextRoute: AppRoute) => {
    const canonicalId = canonicalizeClientId(clientId);
    if (canonicalId !== activeClientId) {
      if (!clients.some((client) => client.client_id === canonicalId)) return;
      handleClientChange(canonicalId);
    }
    openRoute(nextRoute);
  }, [activeClientId, clients, handleClientChange, openRoute]);

  const handleOpenCompany = useCallback(async (company: PlatformCompany, targetRoute: AppRoute = "meta") => {
    // Mantém o mecanismo de acesso/suporte auditado (openPlatformCompany) antes
    // de trocar de tenant — "Fazer onboarding" e "Abrir para suporte" só se
    // diferenciam pela rota de destino.
    const canonicalId = canonicalizeClientId(company.id);
    const companyName = company.trade_name || company.name;
    await openPlatformCompany(canonicalId);
    setTenantReady(false);
    markReadStage("tenant_start");
    clearTenantBrowserState({ preserveCaches: true });
    // Empresa recém-criada ainda não está na lista carregada no bootstrap:
    // entra no seletor já, sem esperar F5. Nenhuma membership é criada — o
    // acesso continua vindo do papel de plataforma validado no backend.
    setClients((current) =>
      current.some((client) => client.client_id === canonicalId)
        ? current
        : [...current, { client_id: canonicalId, name: companyName, role: "platform_admin" }]
    );
    setActiveClient({ id: canonicalId, name: companyName, role: "platform_admin" });
    setActiveConnectionId(null);
    setActiveClientId(canonicalId);
    setTenantReady(true);
    markReadStage("tenant_ready");
    openRoute(targetRoute);
  }, [openRoute]);

  useEffect(() => {
    if (!activeClientId || !session || localMode || !tenantReady) return;
    let alive = true;
    import("./app/team").then(({ getMyAccess }) => getMyAccess())
      .then((access) => { if (alive) setMyAccess(access); }).catch(() => { if (alive) setMyAccess(null); });
    return () => { alive = false; };
  }, [activeClientId, session, localMode, tenantReady]);

  const activeClientRole = String(
    clients.find((client) => client.client_id === activeClientId)?.role
      || getActiveClient()?.role
      || ""
  ).toLowerCase();
  // Gestora da conta: equipe Mugô só na empresa onde tem esse papel (sem Empresas nem Automações).
  const teamHere = platformAdmin || agencyAdmin || activeClientRole === "account_manager";
  const canManageIntegrations =
    teamHere
    || ["client_admin", "owner", "admin"].includes(activeClientRole);
  const navigationUser = resolveNavigationUser(session, localMode);
  // Usuários e acessos por módulo: o servidor confere cada ação; aqui só decide menu, telas e botões.
  // Sem a resposta de /api/team/me (ainda carregando ou backend antigo), vale o papel, como antes.
  const accessForClient = myAccess && myAccess.client_id === activeClientId ? myAccess : null;
  const can = (code: string): boolean => {
    if (teamHere || localMode) return true;
    // Social Media é liberado pela Mugô código a código: não vem de acesso total nem do papel.
    if (OPT_IN_CODES.has(code) || code === "social_report.generate") return Boolean(accessForClient?.codes.includes(code));
    if (accessForClient?.commercial?.enforced) return accessForClient.codes.includes(code);
    if (accessForClient) return accessForClient.access_total || accessForClient.codes.includes(code);
    if (["client_admin", "owner", "admin"].includes(activeClientRole)) return true;
    return code.endsWith(".view") && code !== "team.view";
  };
  const canView = (target: AppRoute): boolean => {
    if (target === "agency_tasks") return agencyAdmin;
    // Aprovação Interna é só da equipe Mugô.
    if (target === "internal_approval" && !teamHere && !localMode) return false;
    if (!teamHere && !localMode && accessForClient?.commercial?.enforced) {
      const reviewed = accessForClient.commercial.reviewed_routes;
      if (reviewed && target !== "home" && !reviewed.includes(target)) return false;
      return canViewCommercialRoute(target, accessForClient.commercial.module_keys, can);
    }
    return canViewAppRoute(target, can);
  };
  // Cliente — Aprovação Final: sem outro módulo, entra direto na Aprovação Final (o Início não teria nada para ele).
  const approvalOnly = !teamHere && !localMode && canView("final_approval")
    && !(["central", "meta", "google", "ecommerce", "customers", "origins", "calendar", "campaigns", "tasks", "media",
      "brand_ai", "social_report", "clipping", "creators", "engagement"] as AppRoute[]).some((target) => canView(target));
  const canEdit = (module: string) => can(`${module}.edit`);
  // Kanban integrado (Shell): mesma regra da página Tarefas para escolher o quadro; o recorte é do backend.
  const workValue = useMemo<WorkValue>(() => ({
    route, clientId: activeClientId, userId: session?.user?.id || null,
    mode: !canView("tasks") ? null : teamHere || canEdit("tasks") ? "team" : "client",
    canManage: teamHere || canEdit("tasks"), isAgency: teamHere,
    canRouteSocial: can("social_media.view") && canEdit("social_media"),
    canRouteCalendar: teamHere && can("calendar.view") && canEdit("calendar"),
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }), [route, activeClientId, session?.user?.id, teamHere, accessForClient, activeClientRole, localMode]);

  // Planejar abre direto o "Criar planejamento" (formulário aberto), sem tela intermediária. Substitui a entrada do
  // histórico para o "voltar" não cair de novo em /planejar. Sem acesso ao Planejamento, mostra a entrada normal.
  // Lançar campanha voltou a ter entrada própria (Mídia On, E-mail Marketing, Captação e atalhos do WhatsApp).
  const approvalLanding = approvalOnly && route === "home";
  useEffect(() => {
    if (!approvalLanding) return;
    navigateToAppRoute("final_approval", { replace: true });
    setRoute("final_approval");
  }, [approvalLanding]);
  const planningGoesToForm = route === "process_planning" && canView("planning");
  useEffect(() => {
    if (!planningGoesToForm) return;
    requestNewProject("planejamento");
    navigateToAppRoute("planning", { replace: true });
    setRoute("planning");
  }, [planningGoesToForm]);
  const firstAllowed = (["home", "central", "meta", "ecommerce", "campaigns", "redacao", "calendar", "briefing", "tasks", "creators", "library", "engagement", "clipping", "social_report", "brand_ai", "mugo_ia", "media", "customers", "origins", "google"] as AppRoute[])
    .find((target) => canView(target));

  if (view === "loading") {
    return <AppLoading />;
  }

  if (view === "bootstrap-error") {
    return <AppBootstrapError onRetry={handleBootstrapRetry} />;
  }

  if (view === "login" || (!session && !localMode)) {
    return (
      <Login
        initialError={bootError}
        authChecking={authInitializing}
        onPasswordLoginSuccess={handlePasswordLoginSuccess}
        onLocalLogin={handleLocalLogin}
      />
    );
  }

  if (view === "accept-invitation") {
    return (
      <Suspense fallback={<AppLoading />}>
        <AcceptInvitation
          invitations={pendingInvitations}
          onAccepted={handleInvitationsAccepted}
          onSkip={handleSkipInvitations}
          onLogout={handleLogout}
        />
      </Suspense>
    );
  }

  if (managementPilot && !localMode && sessionUserId && managementReady && management?.firstAccess) {
    return <Suspense fallback={<AppLoading />}><OrganizationFirstAccess userId={sessionUserId} state={management.firstAccess} onLogout={()=>void handleLogout()}/></Suspense>;
  }
  if (managementPilot && !localMode && sessionUserId && managementReady && management?.invitations?.length && organizationInvitesSkipped!==sessionUserId) {
    return <Suspense fallback={<AppLoading />}><OrganizationInvitations userId={sessionUserId} invitations={management.invitations}
      onDone={()=>setManagementRevision(r=>r+1)} onSkip={()=>setOrganizationInvitesSkipped(sessionUserId)}/></Suspense>;
  }
  if (managementPilot && !localMode && sessionUserId && view==="dashboard" && !activeClientId && !managementReady) {
    return <AppLoading />;
  }
  if (managementPilot && !localMode && sessionUserId && view==="dashboard" && !activeClientId && management?.userId===sessionUserId && management.failed) {
    return <div className="ds-page usersPage"><h1>Organizações indisponíveis</h1><p role="alert">Não foi possível consultar suas autorizações gerenciais.</p><button className="ds-button" onClick={()=>setManagementRevision(r=>r+1)}>Tentar novamente</button><button className="ds-button" onClick={()=>void handleLogout()}>Sair</button></div>;
  }
  const organizationContext=activeOrganization || (managementPilot && !activeClientId ? organizations[0] : undefined);
  const selectOrganization=(id:string)=>{
    if(!managementPilot||!organizations.some(o=>o.organization_id===id))return;
    setOrganizationSection("dashboard");
    setSelectedOrganization({userId:sessionUserId,id});
    setView("dashboard");
    openRoute("central");
  };
  const openOrganizationCompany=(id:string)=>{
    if(!clients.some(c=>c.client_id===id))return;
    handleClientChange(id);
    openRoute("central");
  };
  if (managementPilot && !localMode && view==="dashboard" && resolvedUserId===sessionUserId && organizationContext) {
    return <div className="appFrame">
      <AppNavigation route="users" platformAdmin={false} agencyAdmin={false} teamHere={false}
        canManageIntegrations={false} onOpen={()=>setOrganizationSection("dashboard")} clients={clients} activeClientId={activeClientId}
        onClientChange={openOrganizationCompany} onLogout={handleLogout} user={navigationUser} canView={()=>false}
        organizations={organizations} activeOrganizationId={organizationContext.organization_id}
        onOrganizationChange={selectOrganization}
        organizationSection={organizationSection} onOrganizationSectionChange={setOrganizationSection}/>
      <div className="appFrameMain"><Suspense fallback={<PageLoading/>}>
        <OrganizationWorkspace key={sessionUserId+":"+organizationContext.organization_id+":"+organizationContext.role} organization={organizationContext} userId={sessionUserId} section={organizationSection} onOpenCompany={openOrganizationCompany} operationalClientIds={clients.map(c=>c.client_id)}/>
      </Suspense></div>
    </div>;
  }
  // Mugô IA em todas as telas (botão no cabeçalho). Criar rascunho segue a permissão da Mugô IA.
  const assistFor = (target: AppRoute): AssistValue => ASSIST_SCREENS[assistScreen(target)] && canView("mugo_ia")
    ? { screen: assistScreen(target), canCreate: canEdit("brand_ai") } : null;
  const assist = assistFor(route);

  if (view === "setup") {
    return (
      <MugoIAAssistContext.Provider value={assistFor("integrations")}>
      <DataHealthProvider clientId={activeClientId} enabled={!!activeClientId && !!session}>
      <div className="appFrame">
        <AppNavigation
          route="integrations"
          platformAdmin={platformAdmin}
          agencyAdmin={agencyAdmin}
          teamHere={teamHere}
          canManageIntegrations={canManageIntegrations}
          onOpen={openRoute}
          clients={clients}
          activeClientId={activeClientId}
          onClientChange={handleClientChange}
          organizations={managementPilot?organizations:undefined}
          onOrganizationChange={selectOrganization}
          onLogout={handleLogout}
          user={navigationUser}
          canView={canView}
        />
        <div className="appFrameMain">
          <div className="miaAssistBar"><MugoIAAssist /></div>
          <DataHealthSummary />
          <Suspense fallback={<PageLoading />}>
            <Onboarding
              key={`integrations:${activeClientId}`}
              isAuthenticated={!!session}
              initialError={bootError}
              onLogout={handleLogout}
              onCompleted={handleSetupCompleted}
            />
          </Suspense>
        </div>
      </div>
      </DataHealthProvider>
      </MugoIAAssistContext.Provider>
    );
  }

  return (
    <DashboardErrorBoundary>
      <MugoIAAssistContext.Provider value={assist}>
      <DataHealthProvider clientId={activeClientId} enabled={!!activeClientId && (tenantReady || localMode) && (!!session || localMode)}>
      <DashboardDataProvider userId={session?.user?.id || ""} useReadApi={!localMode && dashboardApiPilotSelected(activeClientId)} resources={route === "meta" || route === "google" ? "campaigns" : route === "ecommerce" ? "products" : "none"} clientId={activeClientId} tenantReady={tenantReady || localMode} enabled={!!activeClientId && (!!session || localMode)}>
      <div className="appFrame">
      <AppNavigation
        route={route === "approval" ? "calendar" : route}
        platformAdmin={platformAdmin}
        agencyAdmin={agencyAdmin}
        teamHere={teamHere}
        canManageIntegrations={canManageIntegrations}
        onOpen={openRoute}
        clients={clients}
        activeClientId={activeClientId}
        onClientChange={handleClientChange}
        onLogout={handleLogout}
        user={navigationUser}
        canView={canView}
        organizations={managementPilot?organizations:undefined}
        onOrganizationChange={selectOrganization}
      />
      <div className="appFrameMain">
      {route !== "meta" && route !== "google" ? <DataHealthSummary onReconnect={canManageIntegrations ? () => setView("setup") : undefined} /> : null}
      <CrmWorkspaceNav key={`${route}:${activeClientId}`} route={route} canView={canView} onOpen={openRoute} />
      <WorkContext.Provider value={workValue}>
      <DashboardErrorBoundary key={route}><Suspense fallback={<PageLoading />}>
      {route === "not_found" ? (
        <NotFound onGoHome={() => openRoute("home")} />
      ) : !canView(route) ? (
        <AccessRestricted onGoHome={firstAllowed ? () => openRoute(firstAllowed) : undefined} />
      ) : route === "users" ? (
        <Users key={`users:${activeClientId}`} independentPilot={Boolean(!teamHere && accessForClient?.commercial?.enforced)} myUserId={session?.user?.id || ""} canManage={can("team.edit")} isTeam={teamHere}
          myAccessTotal={Boolean(accessForClient?.access_total) || ["client_admin", "owner", "admin"].includes(activeClientRole)}
          myCodes={accessForClient?.codes} />
      ) : route === "ai_usage" && (platformAdmin || agencyAdmin) ? (
        <AiUsage />
      ) : route === "intel_admin" && platformAdmin ? (
        <IntelAdmin />
      ) : route === "integration_health" && (platformAdmin || agencyAdmin) ? (
        <IntegrationHealth onOpen={(clientId, target) => { handleClientChange(clientId); openRoute(target); }} />
      ) : route === "companies" && (platformAdmin || agencyAdmin) ? (
        <>
        <div className="miaAssistBar"><MugoIAAssist /></div>
        <Companies
          onLogout={handleLogout}
          onOpenCompany={(company, targetRoute) => void handleOpenCompany(company, targetRoute)}
          onOpenDashboard={() => openRoute("meta")}
          canCreateCompany={platformAdmin}
          canDeleteCompany={platformAdmin}
          canEditBusinessContext={canManageIntegrations}
        />
        </>
      ) : (
      <>
      {route === "home" ? (
        <Home key={"home:" + activeClientId + ":" + (session?.user.id || "")} canView={canView} onOpen={openRoute} onOpenIn={openRouteIn} pilotClientId={activeClientId} pilotUserId={session?.user.id} />
      ) : route === "process_planning" ? (
        <ProcessEntry key={`process-planning:${activeClientId}`} kind="planning" canView={canView} canUse={can} onOpen={openRoute} />
      ) : route === "process_content" ? (
        <ProcessEntry key={`process-content:${activeClientId}`} kind="content" canView={canView} canUse={can} onOpen={openRoute} />
      ) : route === "process_campaign" ? (
        <ProcessEntry key={`process-campaign:${activeClientId}`} kind="campaign" canView={canView} canUse={can} onOpen={openRoute} />
      ) : route === "process_analysis" ? (
        <ProcessEntry key={`process-analysis:${activeClientId}`} kind="analysis" canView={canView} canUse={can} onOpen={openRoute} />
      ) : route === "process_relationship" ? (
        <ProcessEntry key={`process-relationship:${activeClientId}`} kind="relationship" canView={canView} canUse={can} onOpen={openRoute} />
      ) : route === "process_social" ? (
        <ProcessEntry key={`process-social:${activeClientId}`} kind="social" canView={canView} canUse={can} onOpen={openRoute} />
      ) : route === "internal_approval" || route === "final_approval" ? (
        <ApprovalWorkspace key={`${route}:${activeClientId}`} mode={route === "internal_approval" ? "internal" : "final"} isAgency={teamHere}
          canDeleteCalendarContent={teamHere && canEdit("calendar")}
          canDeleteTaskContent={teamHere || canEdit("tasks")}
          canReviewMatrix={route==="internal_approval" ? can("social_media.view") && can("tasks.approve") : can("final_approval.view")}
          canDecideFinalMatrix={can("final_approval.edit")}
          canReviewCalendarPlan={route==="internal_approval"?can("calendar.view")&&can("tasks.approve"):can("final_approval.view")}
          onOpenCalendar={canView("calendar") ? () => openRoute("calendar") : undefined} />
      ) : route === "central" ? (
        <Central key={`central:${activeClientId}`} isAgency={teamHere} />
      ) : route === "goals" ? (
        <Goals key={`goals:${activeClientId}`} canManage={canEdit("central")} />
      ) : route === "calendar" || route === "approval" || route === "campaigns" ? (
        <Campaigns key={`social-media:${activeClientId}`} initialTab={route === "calendar" || route === "approval" ? "calendario" : undefined}
          isAgency={teamHere} canViewSocialPerformance={canView("process_social")} canViewSocial={can("social_media.view")} canManage={canEdit("social_media")}
          canViewCalendar={can("calendar.view")} canManageCalendar={canEdit("calendar")} />
      ) : route === "redacao" ? (
        <RedacaoPage key={`redacao:${activeClientId}`} canManage={canEdit("social_media")} />
      ) : route === "media" ? (
        <MediaOn key={`media:${activeClientId}`} canManage={teamHere} canManageCampaigns={teamHere} canView={canView} />
      ) : route === "briefing" ? (
        <BriefingPage key={`briefing:${activeClientId}`} />
      ) : route === "library" ? (
        <LibraryPage key={`library:${activeClientId}`} />
      ) : route === "planning" ? (
        <ProjectsPage key={`planning:${activeClientId}`} kind="planejamento" goals={canView("goals") ? { canManage: canEdit("central") } : null}
          tools={PLANNING_TOOLS.filter((route) => canView(route))} onOpen={openRoute} />
      ) : route === "production" ? (
        <ProjectsPage key={`production:${activeClientId}`} kind="evento" canGenerateIntel={canEdit("central")} />
      ) : route === "tasks" ? (
        teamHere || canEdit("tasks")
          ? <Tasks key={`tasks:${activeClientId}`} canManage={teamHere || canEdit("tasks")} isAgency={teamHere}
              onOpenWhatsApp={canView("whatsapp") ? () => openRoute("whatsapp") : undefined} />
          : <ClientTasksPage key={`tasks:${activeClientId}`} />
      ) : route === "agency_tasks" && agencyAdmin ? (
        <AgencyTasks clients={clients} onOpenTask={(clientId, taskId) => {
          if (!clients.some(c => c.client_id === clientId)) return;
          if (clientId !== activeClientId) handleClientChange(clientId);
          openAppRoute("tasks", `task=${encodeURIComponent(taskId)}`);
        }} />
      ) : route === "my_tasks" ? (
        <MyTasks onOpenIn={openRouteIn} onOpenTask={(clientId, taskId) => {
          // Abre no quadro da empresa da tarefa: troca a empresa (se preciso) e o quadro abre o detalhe pelo ?task=.
          if (clientId !== activeClientId) {
            if (!clients.some((client) => client.client_id === canonicalizeClientId(clientId))) return;
            handleClientChange(clientId);
          }
          openAppRoute("tasks", `task=${encodeURIComponent(taskId)}`);
        }} />
      ) : route === "benchmark" ? (
        <Benchmark key={`benchmark:${activeClientId}`} />
      ) : route === "radar" || route === "clipping" ? (
        <Clipping key={`clipping:${activeClientId}`} canManage={teamHere} initialTab={route === "radar" ? "radar" : undefined} />
      ) : route === "channels" || route === "tiktok" || route === "pinterest" || route === "linkedin" ? (
        <ChannelsPage key={`${route}:${activeClientId}`} network={route === "channels" ? undefined : route} />
      ) : route === "brand_health" ? (
        <BrandHealthPage key={`brand_health:${activeClientId}`} canManage={teamHere} />
      ) : route === "brand_ai" ? (
        <BrandAI key={`brand_ai:${activeClientId}`} canManage={canEdit("brand_ai")} isAgency={teamHere} />
      ) : route === "mugo_ia" ? (
        <MugoIA key={`mugo_ia:${activeClientId}`} canManage={canEdit("brand_ai")} isAgency={teamHere} />
      ) : route === "social_report" ? (
        <SocialReport key={JSON.stringify(["social_report",activeClientId,session?.user?.id,teamHere,accessForClient?.commercial,accessForClient?.codes])} isAgency={teamHere} canEditReport={canEdit("social_report")} canGenerateReport={can("social_report.generate")} restricted={!teamHere&&!localMode&&Boolean(accessForClient?.commercial?.enforced)} allowedRoutes={(["meta","media","google","ecommerce","channels","origins","email_marketing","brand_ai","engagement","brand_health","whatsapp","clipping","radar","benchmark","planning","goals"] as AppRoute[]).filter(canView)} />
      ) : route === "engagement" ? (
        <Engagement key={`engagement:${activeClientId}`} isAgency={teamHere} canManage={canEdit("engagement")} />
      ) : route === "creators" ? (
        <Creators key={`creators:${activeClientId}`} isAgency={teamHere} canAct={canEdit("creators")} />
      ) : route === "automations" && (platformAdmin || agencyAdmin) ? (
        <Automations />
      ) : route === "automations" ? (
        <NotFound onGoHome={() => openRoute("home")} />
      ) : route === "origins" ? (
        <SalesOrigin key={`origins:${activeClientId}`} canView={canView} />
      ) : route === "whatsapp" ? (
        <WhatsApp key={`whatsapp:${activeClientId}`} />
      ) : route === "capture" ? (
        <Capture key={`capture:${activeClientId}`} />
      ) : route === "crm_carts" || route === "crm_flows" || route === "crm_segments" ? (
        <EmailMarketing key={`${route}:${activeClientId}`} crmMode={route === "crm_carts" ? "carrinho" : route === "crm_flows" ? "fluxos" : "listas"} canOpenIntegrations={canManageIntegrations} canOpenWhatsApp={canView("whatsapp")} />
      ) : route === "email_marketing" ? (
        <EmailMarketing key={`email:${activeClientId}`} canOpenIntegrations={canManageIntegrations} canOpenWhatsApp={canView("whatsapp")} />
      ) : route === "ai_actions" ? (
        <AiActions key={`ai-actions:${activeClientId}`} />
      ) : route === "plan" && (platformAdmin || agencyAdmin) ? (
        <Plan key={`plan:${activeClientId}`} />
      ) : route === "plans_admin" && (platformAdmin || agencyAdmin) ? (
        <PlansAdmin />
      ) : route === "intelligence" ? (
        <Intelligence
          key={`intelligence:${resolvedUserId}:${activeClientId}`}
          conversationUserId={resolvedUserId || null}
          onLogout={handleLogout}
          canEditBusinessContext={canManageIntegrations}
        />
      ) : route === "google" ? (
        <GoogleAnalytics
          key={`google:${activeClientId}`}
          isAuthenticated={!!session || localMode}
          canSync={canManageIntegrations}
          onLogout={handleLogout}
          onOpenDashboard={() => openRoute("meta")}
        />
      ) : route === "customers" ? (
        <Customers key={`customers:${activeClientId}`} canView={canView} />
      ) : route === "customer_value" ? (
        <CustomerValue key={`value:${activeClientId}`} canView={canView} />
      ) : route === "ecommerce" ? (
        <Ecommerce
          key={`ecommerce:${activeClientId}`}
          isAuthenticated={!!session || localMode}
          canSync={canManageIntegrations}
          onLogout={handleLogout}
          onOpenDashboard={() => openRoute("meta")}
          onOpenGoogleReport={() => openRoute("google")}
          onOpenIntegrations={canManageIntegrations ? () => openRoute("integrations") : undefined}
        />
      ) : (
        <>
        <Dashboard
          key={`dashboard:${activeClientId}`}
          onLogout={handleLogout}
          isAuthenticated={!!session || localMode}
          canSync={canManageIntegrations}
          bootstrapError={bootError}
          onOpenSetup={canManageIntegrations ? () => setView("setup") : undefined}
          onOpenGoogleAnalytics={() => openRoute("google")}
        />
        <GoalsSummary key={`goals-summary:${activeClientId}`} onOpen={() => openRoute("goals")} />
        </>
      )}
      </>
      )}
      </Suspense></DashboardErrorBoundary>
      </WorkContext.Provider>
      </div>
      {activeClientId && (session || localMode) ? <DashboardErrorBoundary key={`chat:${activeClientId}`}><Suspense fallback={null}><ChatWidget clientId={activeClientId} team={teamHere} /></Suspense></DashboardErrorBoundary> : null}
      </div>
      </DashboardDataProvider>
      </DataHealthProvider>
      </MugoIAAssistContext.Provider>
    </DashboardErrorBoundary>
  );
}

export default function App() {
  if (["/conectar-claude", "/conectar-claude/autorizar", "/conectar-chatgpt"].includes(window.location.pathname)) {
    return <Suspense fallback={<AppLoading />}><ClaudeConnect /></Suspense>;
  }
  const approvalToken = approvalTokenFromPath(window.location.pathname);
  if (approvalToken) {
    if (window.location.pathname !== `/aprovar/${approvalToken}`) window.history.replaceState(null, "", `/aprovar/${approvalToken}`);
    return <Suspense fallback={<AppLoading />}><ClientApproval token={approvalToken} /></Suspense>;
  }
  const reportToken = reportTokenFromPath(window.location.pathname);
  if (reportToken) return <Suspense fallback={<AppLoading />}><PublicReport token={reportToken} /></Suspense>;
  const publicRoute = getPublicAppRouteFromPath(window.location.pathname);
  if (publicRoute === "privacy") return <Suspense fallback={<AppLoading />}><PrivacyPage /></Suspense>;
  if (publicRoute === "data_deletion") return <Suspense fallback={<AppLoading />}><DataDeletionPage /></Suspense>;
  if (publicRoute === "data_protection") return <Suspense fallback={<AppLoading />}><DataProtectionPage /></Suspense>;
  if (publicRoute === "terms") return <Suspense fallback={<AppLoading />}><TermsPage /></Suspense>;
  return <PrivateApp />;
}
