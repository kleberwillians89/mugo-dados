// Criativos da Meta com investimento no período e seus filtros (extraído de pages/Dashboard.tsx).
import { formatCurrency, formatInteger, formatPercent } from "../../app/dataFormat";
import type { PaidDashboardResponse } from "../../app/types";
import { safe } from "./dashboardHelpers";

export type CreativeRow = NonNullable<PaidDashboardResponse["top_creatives"]>[number];
export type CreativeFilters = { campaign: string; adset: string; ad: string; platform: string };
export type CreativeFilterOptions = { campaigns: string[]; adsets: string[]; ads: string[]; platforms: string[] };

type Props = {
  creatives: CreativeRow[];
  options: CreativeFilterOptions;
  filters: CreativeFilters;
  onFilter: (patch: Partial<CreativeFilters>) => void;
};

export default function MetaCreativesSection({ creatives, options, filters, onFilter }: Props) {
  return (
    <section className="ds-section" aria-labelledby="meta-creatives-title">
      <h2 id="meta-creatives-title" className="ds-sectionTitle">Criativos com investimento no período</h2>
      <div className="ds-filters" aria-label="Filtros Meta Ads">
        <label className="ds-field">
          <span>Campanha</span>
          <input type="search" list="paid-campaign-options" placeholder="Buscar campanha" value={filters.campaign} onChange={(event) => onFilter({ campaign: event.target.value })} />
          <datalist id="paid-campaign-options">{options.campaigns.map((option) => <option key={option} value={option} />)}</datalist>
        </label>
        <label className="ds-field">
          <span>Conjunto</span>
          <input type="search" list="paid-adset-options" placeholder="Buscar conjunto" value={filters.adset} onChange={(event) => onFilter({ adset: event.target.value })} />
          <datalist id="paid-adset-options">{options.adsets.map((option) => <option key={option} value={option} />)}</datalist>
        </label>
        <label className="ds-field">
          <span>Anúncio</span>
          <input type="search" list="paid-ad-options" placeholder="Buscar anúncio" value={filters.ad} onChange={(event) => onFilter({ ad: event.target.value })} />
          <datalist id="paid-ad-options">{options.ads.map((option) => <option key={option} value={option} />)}</datalist>
        </label>
        <label className="ds-field">
          <span>Plataforma</span>
          <select value={filters.platform} onChange={(event) => onFilter({ platform: event.target.value })}>
            <option value="">Todas as plataformas</option>
            {options.platforms.map((option) => <option key={option} value={option}>{option}</option>)}
          </select>
        </label>
      </div>
      {creatives.length ? (
        <div className="ds-tableWrap">
          <table className="ds-table">
            <thead>
              <tr>
                <th scope="col">Criativo</th>
                <th scope="col" className="is-number">Investimento</th>
                <th scope="col" className="is-number">Alcance</th>
                <th scope="col" className="is-number">Impressões</th>
                <th scope="col" className="is-number">Cliques</th>
                <th scope="col" className="is-number">CTR</th>
                <th scope="col" className="is-number">CPC</th>
              </tr>
            </thead>
            <tbody>
              {creatives.slice(0, 12).map((creative, index) => (
                <tr key={String(creative.ad_id || creative.post_id || `creative-${index}`)}>
                  <td className="is-primary">
                    {String(creative.ad_name || "Criativo sem nome")}
                    <span className="ds-tableSub">{creative.post_id ? `Post ${creative.post_id}` : String(creative.ad_id || "Sem ID")}</span>
                  </td>
                  <td className="is-number">{formatCurrency(safe(creative.spend))}</td>
                  <td className="is-number">{formatInteger(safe(creative.reach))}</td>
                  <td className="is-number">{formatInteger(safe(creative.impressions))}</td>
                  <td className="is-number">{formatInteger(safe(creative.clicks))}</td>
                  <td className="is-number">{formatPercent(safe(creative.ctr))}</td>
                  <td className="is-number">{formatCurrency(safe(creative.cpc))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="ds-emptyLine">Nenhum criativo corresponde aos filtros.</p>
      )}
    </section>
  );
}
