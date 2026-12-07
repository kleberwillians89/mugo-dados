import { useEffect, useState } from "react";
import { getActiveClientId } from "../app/activeClient";
import { getCustomers } from "../app/api";
import { getSalesByOrigin } from "../app/salesByOrigin";
import { getCartRecovery } from "../app/emailMarketing";
import { usePeriod } from "../app/PeriodContext";
import PeriodSelector from "./data/PeriodSelector";
import { formatCurrency, formatInteger } from "../app/dataFormat";
import { getPathForRoute, type AppRoute } from "../app/routes";

export default function CrmOverview({canView,onOpen}: {canView:(r:AppRoute)=>boolean;onOpen:(r:AppRoute)=>void}) {
 const id=getActiveClientId();
 const {period}=usePeriod();
 const scope=id+":"+period.start+":"+period.end;
 const [sales,setSales]=useState<{scope:string;value:Awaited<ReturnType<typeof getSalesByOrigin>>}|null>(null);
 const [customers,setCustomers]=useState<Awaited<ReturnType<typeof getCustomers>>|null>(null);
 const [cart,setCart]=useState<{scope:string;value:Awaited<ReturnType<typeof getCartRecovery>>}|null>(null);
 const [errors,setErrors]=useState<string[]>([]);
 useEffect(()=>{
  let live=true; setErrors([]);
  const fail=(label:string)=>{if(live)setErrors(old=>[...old,label]);};
  if(!id)return;
  if(canView("origins"))getSalesByOrigin(period.start,period.end).then(value=>{if(live&&getActiveClientId()===id)setSales({scope,value});}).catch(()=>fail("Vendas"));
  if(canView("customers"))getCustomers({search:"",page:1,pageSize:25}).then(value=>{if(live&&value.client_id===id)setCustomers(value);}).catch(()=>fail("Clientes"));
  if(canView("crm_carts"))getCartRecovery(30).then(value=>{if(live&&getActiveClientId()===id)setCart({scope:id,value});}).catch(()=>fail("Carrinhos"));
  return()=>{live=false;};
 },[id,period.start,period.end,scope,canView]);
 const totals=sales?.scope===scope?sales.value.totals:null;
 const base=customers?.client_id===id&&customers.connected?customers.totals:null;
 const recovery=cart?.scope===id?cart.value:null;
 const link=(route:AppRoute,label:string)=>canView(route)?<a href={getPathForRoute(route)} onClick={e=>{if(e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;e.preventDefault();onOpen(route);}}>{label} →</a>:null;
 const metrics=[["Receita da loja",totals?formatCurrency(totals.revenue):"—"],["Pedidos",totals?formatInteger(totals.orders):"—"],["Clientes cadastrados",base?formatInteger(base.customers):"—"],["Receita recuperada · 30 dias",recovery?formatCurrency(recovery.summary.recovered_value):"—"]];
 return <div className="crmOverview">
 <div className="crmOverviewToolbar"><span>Desempenho comercial</span><PeriodSelector/></div>
 {errors.length>0?<p role="status">Dados indisponíveis: {errors.join(", ")}.</p>:null}
 <div className="crmMetricGrid">{metrics.map(([label,value])=><article key={label}><small>{label}</small><strong>{value}</strong></article>)}</div>
 <div className="crmOverviewGrid">
 <section className="crmOverviewPanel"><h2>Origem das vendas</h2>{(sales?.scope===scope?sales.value.channels:[]).slice(0,6).map((row,i)=><div className="crmOverviewRow" key={i}><span>{row.channel}</span><strong>{formatCurrency(row.revenue)}</strong></div>)}{link("origins","Ver resultados")}</section>
 <section className="crmOverviewPanel"><h2>Oportunidades comerciais</h2><div className="crmOverviewRow"><span>Carrinhos · últimos 30 dias</span><strong>{recovery?formatInteger(recovery.summary.carts):"—"}</strong></div>{link("crm_carts","Recuperar carrinhos")}<div className="crmOverviewRow"><span>Clientes recorrentes</span><strong>{base?formatInteger(base.recurring_customers):"—"}</strong></div>{link("customers","Consultar clientes")}</section>
 <section className="crmOverviewPanel"><h2>Jornadas comerciais</h2><div className="crmOverviewRow"><span>Carrinho abandonado</span><strong>{recovery?(recovery.settings.enabled?"Ativa":"Pausada"):"—"}</strong></div>{link("crm_flows","Gerenciar automações")}</section>
 <section className="crmOverviewPanel"><h2>Relacionamento</h2>{link("whatsapp","Conversas e WhatsApp")}{link("email_marketing","Campanhas de e-mail")}{link("crm_segments","Segmentações")}</section>
 </div></div>;
}
