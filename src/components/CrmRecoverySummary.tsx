import { useEffect, useState } from "react";
import { getCartRecovery, type CartOverview } from "../app/emailMarketing";

const money = (value: number) => new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(value);
export default function CrmRecoverySummary() {
  const [data, setData] = useState<CartOverview | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    getCartRecovery(30).then(result => { if (live) setData(result); }).catch(() => { if (live) setFailed(true); });
    return () => { live = false; };
  }, []);
  if (!data) return <p role="status">{failed ? "Indicadores de recuperação indisponíveis." : "Carregando indicadores de recuperação…"}</p>;
  if (!data.provider) return <p role="status">Conecte a loja para acompanhar a recuperação de vendas.</p>;
  const metrics = [
    ["Carrinhos registrados", String(data.summary.carts)],
    ["Valor dos carrinhos", money(data.summary.abandoned_value)],
    ["Carrinhos recuperados", String(data.summary.recovered)],
    ["Receita recuperada", money(data.summary.recovered_value)],
  ];
  return <section aria-label="Recuperação de vendas" className="crmRecoverySummary">
    <h2>Recuperação de vendas</h2><p>Últimos 30 dias · Dados da loja</p>
    <div className="crmRecoveryMetrics">{metrics.map(([label,value]) => <div key={label}><small>{label}</small><strong>{value}</strong></div>)}</div>
  </section>;
}
