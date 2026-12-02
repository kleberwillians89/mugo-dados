import { useState } from "react";
import { analyzeClipping, clippingToBriefing, saveClippingReference, type Clipping } from "../../app/contentOps";

type Props = {
  item: Clipping;
  onChange: (patch: Partial<Clipping>) => void;
  onNotice: (text: string, ok?: boolean) => void;
};

const message = (cause: unknown, fallback: string) => (cause instanceof Error && cause.message ? cause.message : fallback);

/**
 * Ações da inteligência externa em cada notícia: ler o original, analisar com IA (lendo o texto completo),
 * salvar como referência e gerar briefing. "Virar pauta" (encaminhar ao planejamento) continua no card.
 * Cada ação respeita o limite gratuito da empresa; quando acaba, a tela avisa e o histórico segue.
 */
export default function ClippingIntelActions({ item, onChange, onNotice }: Props) {
  const [busy, setBusy] = useState<"" | "analyze" | "reference" | "brief">("");

  async function run(kind: "analyze" | "reference" | "brief") {
    setBusy(kind);
    try {
      if (kind === "analyze") {
        const updated = await analyzeClipping(item.id);
        onChange(updated);
        onNotice(updated.deep_analysis?.full_text ? "Análise refeita com o texto completo da matéria." : "Análise refeita com o trecho disponível da matéria.");
      } else if (kind === "reference") {
        const r = await saveClippingReference(item.id);
        onChange({ saved_reference_at: r.saved_at || item.saved_reference_at || new Date().toISOString() });
        onNotice(r.already ? "Essa notícia já estava salva como referência." : "Referência salva.");
      } else {
        const r = await clippingToBriefing(item.id);
        onChange({ brief_id: r.brief_id });
        onNotice(r.already ? "Essa notícia já tinha virado briefing." : "Briefing criado na tela Briefing, com o link da notícia.");
      }
    } catch (cause) {
      onNotice(message(cause, "Não foi possível concluir agora."), false);
    } finally { setBusy(""); }
  }

  return <>
    <a className="studioLink" href={item.url} target="_blank" rel="noreferrer noopener">Ler original</a>
    <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={() => void run("analyze")}>
      {busy === "analyze" ? "Lendo a matéria…" : item.deep_analysis ? "Analisar de novo" : "Analisar com IA"}</button>
    {item.saved_reference_at ? <span className="studioOk">Referência salva</span>
      : <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={() => void run("reference")}>{busy === "reference" ? "Salvando…" : "Salvar referência"}</button>}
    {item.brief_id ? <span className="studioOk">Virou briefing</span>
      : <button type="button" className="studioLink" disabled={Boolean(busy)} onClick={() => void run("brief")}>{busy === "brief" ? "Gerando…" : "Gerar briefing"}</button>}
  </>;
}
