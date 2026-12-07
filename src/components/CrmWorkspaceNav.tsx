import { useState } from "react";
import { getPathForRoute, type AppRoute } from "../app/routes";
import "../styles/crm-workspace.css";

const groups: { label: string; links: { label: string; route: AppRoute }[] }[] = [
  { label: "Visão geral", links: [{ label: "Visão geral", route: "process_analysis" }] },
  { label: "Contatos", links: [{ label: "Clientes", route: "customers" }, { label: "Segmentações", route: "crm_segments" }, { label: "Captação", route: "capture" }] },
  { label: "Vendas", links: [{ label: "Loja e pedidos", route: "ecommerce" }, { label: "Carrinhos abandonados", route: "crm_carts" }] },
  { label: "Conversas", links: [{ label: "WhatsApp", route: "whatsapp" }] },
  { label: "Campanhas", links: [{ label: "E-mail marketing", route: "email_marketing" }] },
  { label: "Automações", links: [{ label: "Jornadas comerciais", route: "crm_flows" }] },
  { label: "Resultados", links: [{ label: "Origem das vendas", route: "origins" }, { label: "Valor do cliente", route: "customer_value" }, { label: "Histórico de ações", route: "ai_actions" }] },
];
export default function CrmWorkspaceNav({ route, canView, onOpen }: { route: AppRoute; canView: (route: AppRoute) => boolean; onOpen: (route: AppRoute) => void }) {
  const active = groups.find(g => g.links.some(l => l.route === route));
  const [selected, setSelected] = useState<string | null>(null);
  if (!active || !canView("process_analysis") || !canView(route)) return null;
  const available = groups.map(g => ({ ...g, links: g.links.filter(l => canView(l.route)) })).filter(g => g.links.length);
  const current = available.find(g => g.label === (selected || active.label)) || available[0];
  const link = (l: { label: string; route: AppRoute }) => <a key={l.route} href={getPathForRoute(l.route)} aria-current={route === l.route ? "page" : undefined} onClick={e => { if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); setSelected(null); onOpen(l.route); }}>{l.label}</a>;
  return <nav className="crmWorkspaceNav" aria-label="Navegação do CRM">
    <div className="crmWorkspaceTabs">{available.map(g => <button key={g.label} type="button" className="ds-button" aria-pressed={current?.label === g.label} onClick={() => { if (g.links.length === 1) { setSelected(null); onOpen(g.links[0].route); } else setSelected(g.label); }}>{g.label}</button>)}</div>
    {current && current.links.length > 1 ? <div className="crmWorkspaceLinks">{current.links.map(link)}</div> : null}
  </nav>;
}
