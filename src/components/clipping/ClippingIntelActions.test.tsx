// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { beforeEach, describe, expect, it, vi } from "vitest";

const { analyzeClipping, saveClippingReference, clippingToBriefing } = vi.hoisted(() => ({
  analyzeClipping: vi.fn(), saveClippingReference: vi.fn(), clippingToBriefing: vi.fn(),
}));
vi.mock("../../app/contentOps", async (orig) => ({
  ...(await orig<typeof import("../../app/contentOps")>()), analyzeClipping, saveClippingReference, clippingToBriefing,
}));

import ClippingIntelActions from "./ClippingIntelActions";
import NewsCard from "./NewsCard";
import type { Clipping } from "../../app/contentOps";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;
const flush = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

const item: Clipping = {
  id: "c1", url: "https://folha.com/ruah", title: "Ruah lança perfume", source: "Folha", published_at: "2026-12-01T10:00:00Z",
  kind: "marca", term: "Ruah", sentiment: "positivo", summary: "Lançamento de nicho.", relevant: true, status: "novo",
  calendar_item_id: null, created_at: "2026-12-02T10:00:00Z", author: "Ana Lima", category: "noticia",
  justification: "Mostra o posicionamento da marca.", recommended_action: "Post no Instagram sobre o lançamento.",
};

async function render(node: React.ReactNode) {
  const host = document.createElement("div");
  document.body.appendChild(host);
  await act(async () => { createRoot(host).render(node); });
  return host;
}

describe("Clipping com inteligência externa", () => {
  beforeEach(() => { vi.resetAllMocks(); document.body.innerHTML = ""; });

  it("card mostra fonte, autor, datas, link original, por que importa e ação recomendada", async () => {
    const host = await render(<NewsCard item={item} />);
    const text = host.textContent || "";
    for (const piece of ["Folha", "Ana Lima", "publicada em", "coletada em", "Notícia", "Por que importa", "Ação recomendada"]) {
      expect(text).toContain(piece);
    }
    expect(host.querySelector("h4 a")?.getAttribute("href")).toBe("https://folha.com/ruah");
  });

  it("sem data de publicação, diz que não tem (não inventa)", async () => {
    const host = await render(<NewsCard item={{ ...item, published_at: null, author: null }} />);
    expect(host.textContent).toContain("sem data de publicação");
    expect(host.textContent).not.toContain("Ana Lima");
  });

  it("analisa, salva referência e gera briefing, avisando o resultado", async () => {
    analyzeClipping.mockResolvedValue({ ...item, deep_analysis: { at: "x", source: "firecrawl", full_text: true } });
    saveClippingReference.mockResolvedValue({ saved: true, already: false, saved_at: "2026-12-02T12:00:00Z" });
    clippingToBriefing.mockResolvedValue({ brief_id: "b1", already: false });
    const onChange = vi.fn(); const onNotice = vi.fn();
    const host = await render(<ClippingIntelActions item={item} onChange={onChange} onNotice={onNotice} />);
    expect(host.querySelector("a")?.getAttribute("href")).toBe("https://folha.com/ruah");
    const click = async (label: string) => {
      const button = [...host.querySelectorAll("button")].find((b) => b.textContent === label)!;
      await act(async () => { button.click(); }); await flush();
    };
    await click("Analisar com IA");
    expect(onNotice).toHaveBeenLastCalledWith("Análise refeita com o texto completo da matéria.");
    await click("Salvar referência");
    expect(onChange).toHaveBeenCalledWith({ saved_reference_at: "2026-12-02T12:00:00Z" });
    await click("Gerar briefing");
    expect(onChange).toHaveBeenCalledWith({ brief_id: "b1" });
  });

  it("limite esgotado aparece como aviso de erro", async () => {
    saveClippingReference.mockRejectedValue(new Error("O limite gratuito desta ação no período acabou."));
    const onNotice = vi.fn();
    const host = await render(<ClippingIntelActions item={item} onChange={vi.fn()} onNotice={onNotice} />);
    const button = [...host.querySelectorAll("button")].find((b) => b.textContent === "Salvar referência")!;
    await act(async () => { button.click(); }); await flush();
    expect(onNotice).toHaveBeenCalledWith("O limite gratuito desta ação no período acabou.", false);
  });
});
