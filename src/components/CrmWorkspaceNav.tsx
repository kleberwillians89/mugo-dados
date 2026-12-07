import { LayoutDashboard, Users, MessagesSquare, Send, Workflow, ShoppingCart, BarChart3 } from "lucide-react";
import { getPathForRoute, type AppRoute } from "../app/routes";
import "../styles/crm-workspace.css";

const groups = [
 {label:"Visão geral",icon:LayoutDashboard,links:[{label:"Visão geral",route:"process_analysis"}]},
 {label:"Clientes",icon:Users,links:[{label:"Clientes",route:"customers"},{label:"Segmentações",route:"crm_segments"},{label:"Captação",route:"capture"}]},
 {label:"Conversas",icon:MessagesSquare,links:[{label:"WhatsApp",route:"whatsapp"}]},
 {label:"Campanhas",icon:Send,links:[{label:"E-mail",route:"email_marketing"}]},
 {label:"Automações",icon:Workflow,links:[{label:"Jornadas comerciais",route:"crm_flows"}]},
 {label:"Carrinhos",icon:ShoppingCart,links:[{label:"Carrinhos abandonados",route:"crm_carts"}]},
 {label:"Resultados",icon:BarChart3,links:[{label:"Origem das vendas",route:"origins"},{label:"Loja e pedidos",route:"ecommerce"},{label:"Valor do cliente",route:"customer_value"},{label:"Histórico de ações",route:"ai_actions"}]},
] satisfies {label:string;icon:typeof Users;links:{label:string;route:AppRoute}[]}[];

export default function CrmWorkspaceNav({route,canView,onOpen}:{route:AppRoute;canView:(route:AppRoute)=>boolean;onOpen:(route:AppRoute)=>void}){
 const active=groups.find(g=>g.links.some(l=>l.route===route));
 if(!active||!canView("process_analysis")||!canView(route))return null;
 const available=groups.map(g=>({...g,links:g.links.filter(l=>canView(l.route))})).filter(g=>g.links.length);
 const current=available.find(g=>g.label===active.label);
 function navigate(e:React.MouseEvent<HTMLAnchorElement>,target:AppRoute){
  if(e.button!==0||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;
  e.preventDefault();onOpen(target);
 }
 return <nav className="crmWorkspaceNav" aria-label="Navegação do CRM">
 <div className="crmWorkspaceTabs">{available.map(g=>{const Icon=g.icon;return <a key={g.label} className="crmWorkspaceTab" href={getPathForRoute(g.links[0].route)} aria-current={g.label===active.label?"page":undefined} onClick={e=>navigate(e,g.links[0].route)}><Icon size={17} aria-hidden="true"/>{g.label}</a>;})}</div>
 {current&&current.links.length>1?<div className="crmWorkspaceLinks">{current.links.map(l=><a key={l.route} href={getPathForRoute(l.route)} aria-current={route===l.route?"page":undefined} onClick={e=>navigate(e,l.route)}>{l.label}</a>)}</div>:null}
 </nav>;
}
