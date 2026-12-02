// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import DashboardErrorBoundary from "./DashboardErrorBoundary";

it("preserva um editor vizinho quando um componente isolado falha", async () => {
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const log = vi.spyOn(console, "error").mockImplementation(() => {});
  function FailedChunk(): never { throw new Error("Failed to fetch dynamically imported module"); }
  try {
    await act(async () => root.render(<><textarea defaultValue="rascunho" /><DashboardErrorBoundary><FailedChunk /></DashboardErrorBoundary></>));
    expect(host.querySelector("textarea")?.value).toBe("rascunho");
    expect(host.textContent).toContain("Uma nova versão está disponível");
  } finally {
    await act(async () => root.unmount());
    log.mockRestore();
    host.remove();
  }
});
