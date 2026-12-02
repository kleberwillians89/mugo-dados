// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { handlePreloadFailure, installChunkRecovery, isDynamicImportError, resetChunkRecoveryForTests, VERSION_UPDATE_EVENT } from "./chunkRecovery";

describe("chunk recovery", () => {
  beforeEach(() => { sessionStorage.clear(); document.body.innerHTML = ""; resetChunkRecoveryForTests(); });

  it("recarrega apenas uma vez quando não há edição pendente", () => {
    const reload = vi.fn();
    const error = new TypeError("Failed to fetch dynamically imported module: https://app/assets/BrandAI-old.js");
    expect(handlePreloadFailure(error, reload)).toBe("reloaded");
    expect(handlePreloadFailure(new Error("Failed to fetch dynamically imported module: https://app/assets/other.js"), reload)).toBe("prompted");
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("preserva conteúdo marcado como não salvo e solicita atualização", () => {
    document.body.innerHTML = '<form data-dirty="true"><textarea>rascunho</textarea></form>';
    const reload = vi.fn(); const notice = vi.fn();
    window.addEventListener(VERSION_UPDATE_EVENT, notice, { once: true });
    expect(handlePreloadFailure(new Error("Failed to fetch dynamically imported module"), reload)).toBe("prompted");
    expect(reload).not.toHaveBeenCalled(); expect(notice).toHaveBeenCalledOnce();
  });

  it("não recarrega quando um formulário pode conter rascunho restaurado", () => {
    document.body.innerHTML = '<textarea>rascunho restaurado</textarea>';
    const reload = vi.fn();
    expect(handlePreloadFailure(new Error("Failed to fetch dynamically imported module"), reload)).toBe("prompted");
    expect(reload).not.toHaveBeenCalled();
  });

  it("distingue falha de chunk de erro funcional", () => {
    expect(isDynamicImportError(new Error("Failed to fetch dynamically imported module"))).toBe(true);
    expect(isDynamicImportError(new Error("cliente indisponível"))).toBe(false);
  });

  it("apresenta aviso no evento do Vite sem atualizar um formulário em edição", () => {
    document.body.innerHTML = '<textarea>rascunho</textarea>';
    const notice = vi.fn();
    window.addEventListener(VERSION_UPDATE_EVENT, notice, { once: true });
    installChunkRecovery();
    const event = new Event("vite:preloadError", { cancelable: true });
    window.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(false);
    expect(notice).toHaveBeenCalledOnce();
  });
});
