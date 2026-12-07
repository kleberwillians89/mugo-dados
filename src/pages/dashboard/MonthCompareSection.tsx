// Comparação de dois meses de conteúdo do Instagram (extraído de pages/Dashboard.tsx).
import Delta from "../../components/data/Delta";
import { formatInteger } from "../../app/dataFormat";
import { pct } from "../../app/aggregate";
import { MONTH_COMPARE_ROWS, monthLabelPt, type MonthAggRow } from "./dashboardHelpers";

type Props = {
  months: string[];
  monthA: string;
  monthB: string;
  a: MonthAggRow;
  b: MonthAggRow;
  onMonthA: (month: string) => void;
  onMonthB: (month: string) => void;
  disabled: boolean;
};

export default function MonthCompareSection({ months, monthA, monthB, a, b, onMonthA, onMonthB, disabled }: Props) {
  return (
    <section className="ds-section" aria-labelledby="instagram-compare-title">
      <div className="ds-sectionHead">
        <h3 id="instagram-compare-title" className="ds-sectionTitle">Comparar meses</h3>
        <div className="ds-customPeriod">
          <label className="ds-field">
            <span>Mês de referência</span>
            <select value={monthA} onChange={(event) => onMonthA(event.target.value)} disabled={disabled}>
              {months.map((month) => <option key={month} value={month}>{monthLabelPt(month)}</option>)}
            </select>
          </label>
          <label className="ds-field">
            <span>Mês comparado</span>
            <select value={monthB} onChange={(event) => onMonthB(event.target.value)} disabled={disabled}>
              {months.map((month) => <option key={month} value={month}>{monthLabelPt(month)}</option>)}
            </select>
          </label>
        </div>
      </div>
      <div className="ds-tableWrap">
        <table className="ds-table">
          <thead>
            <tr>
              <th scope="col">Métrica</th>
              <th scope="col" className="is-number">{monthLabelPt(monthA)}</th>
              <th scope="col" className="is-number">{monthLabelPt(monthB)}</th>
              <th scope="col" className="is-number">Variação</th>
            </tr>
          </thead>
          <tbody>
            {MONTH_COMPARE_ROWS.map((row) => (
              <tr key={row.key}>
                <td className="is-primary">{row.label}</td>
                <td className="is-number">{formatInteger(a[row.key])}</td>
                <td className="is-number">{formatInteger(b[row.key])}</td>
                {/* Sem base no mês de referência: "—", nunca 0% ou 100% inventados. */}
                <td className="is-number"><Delta change={a[row.key] > 0 ? pct(b[row.key], a[row.key]) : null} reference={monthLabelPt(monthA)} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
