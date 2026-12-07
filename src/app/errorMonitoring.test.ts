import { describe, expect, it } from "vitest";
import { initErrorMonitoring, scrubText } from "./errorMonitoring";

describe("errorMonitoring", () => {
  it("não liga sem DSN", () => {
    expect(initErrorMonitoring("")).toBe(false);
  });

  it("tira e-mail, telefone e segredos do texto do erro", () => {
    const text = scrubText("falhou para ana@loja.com, +55 11 98765-4321, Bearer abc.def e token=xyz");
    expect(text).not.toContain("ana@loja.com");
    expect(text).not.toContain("98765");
    expect(text).not.toContain("abc.def");
    expect(text).not.toContain("xyz");
  });
});
