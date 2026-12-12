// Sentry no navegador: aviso imediato quando uma tela quebra para alguém.
//
// Liga só com VITE_SENTRY_DSN no build; sem ela nada é carregado nem enviado. O SDK é carregado depois da
// primeira tela (import dinâmico), então não pesa no carregamento do app.
//
// LGPD: vai o erro, a tela e a empresa (id). Sem usuário, sem e-mail/telefone, sem query string, sem
// gravação de sessão (replay) e sem corpo de requisição.
import { getActiveClientId } from "./activeClient";

type SentryModule = typeof import("@sentry/react");
type Pending = { error: unknown; context?: Record<string, unknown> };

const EMAIL = /[\w.+-]+@[\w-]+\.[\w.-]+/g;
const PHONE = /\+?\d[\d\s().-]{8,}\d/g;
const SECRET = /(bearer\s+|token=|key=|secret=|access_token=|code=)[^\s&"']+/gi;

let sentry: SentryModule | null = null;
let loading = false;
const pending: Pending[] = [];
let privateSessions=0;
export function beginPrivateSession(){privateSessions++;let released=false;return ()=>{if(!released){released=true;privateSessions=Math.max(0,privateSessions-1);}};}

export function scrubText(value: string): string {
  return value.replace(SECRET, "$1<oculto>").replace(EMAIL, "<email>").replace(PHONE, "<telefone>");
}

function stripQuery(url: string | undefined): string | undefined {
  return url ? url.split("?")[0].split("#")[0] : url;
}

export function initErrorMonitoring(dsn: string | undefined = import.meta.env.VITE_SENTRY_DSN): boolean {
  if (!dsn || loading || sentry) return false;
  loading = true;
  void import("@sentry/react").then((mod) => {
    mod.init({
      dsn,
      environment: import.meta.env.MODE,
      sendDefaultPii: false,
      tracesSampleRate: 0,
      integrations: (defaults) => defaults.filter((item) => item.name !== "Replay"),
      beforeBreadcrumb(crumb) {
        if(privateSessions>0||String(crumb.data?.url??"").includes("/scenario-chat"))return null;
        if (crumb.data && typeof crumb.data.url === "string") crumb.data.url = stripQuery(crumb.data.url);
        if (typeof crumb.message === "string") crumb.message = scrubText(crumb.message);
        return crumb;
      },
      beforeSend(event) {
        if(privateSessions>0)return null;
        delete event.user;
        if (event.request) {
          event.request.url = stripQuery(event.request.url);
          delete event.request.query_string;
          delete event.request.cookies;
          delete event.request.data;
          delete event.request.headers;
        }
        if (event.message) event.message = scrubText(event.message);
        event.exception?.values?.forEach((value) => {
          if (value.value) value.value = scrubText(value.value);
        });
        const clientId = getActiveClientId();
        if (clientId) event.tags = { ...event.tags, client_id: clientId };
        return event;
      },
    });
    sentry = mod;
    pending.splice(0).forEach(({ error, context }) => mod.captureException(error, { extra: context }));
  }).catch(() => {
    loading = false; // sem rede para o SDK: o app segue normal
  });
  return true;
}

/** Erro que a tela tratou (ex.: limite de erro de componente). Fica na fila até o SDK carregar. */
export function reportError(error: unknown, context?: Record<string, unknown>): void {
  if(privateSessions>0)return;
  if (sentry) {
    sentry.captureException(error, { extra: context });
  } else if (loading && pending.length < 20) {
    pending.push({ error, context });
  }
}
