import { describe, expect, it } from "vitest";
import { uiMessage } from "./uiMessage";

describe("mensagens da interface", () => {
  it.each(["Failed to fetch", "NetworkError when attempting to fetch resource", "HTTP 500", "PGRST202: missing function", "Traceback: internal failure", "violates check constraint", "<html>Bad gateway</html>"])("substitui falha técnica por orientação da ação: %s", (text) => {
    expect(uiMessage(new Error(text), "Não foi possível salvar. Tente novamente.")).toBe("Não foi possível salvar. Tente novamente.");
  });
  it("preserva a orientação de validação ou permissão do servidor", () => {
    for (const text of ["Escolha o responsável.", "Você não tem permissão para editar.", "Salve antes de enviar para aprovação."])
      expect(uiMessage(new Error(text), "Tente novamente.")).toBe(text);
  });
});
