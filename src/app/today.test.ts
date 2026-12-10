import { describe, expect, it } from "vitest";
import { todayInSaoPaulo } from "./today";

describe("hoje em São Paulo", () => {
  it("às 21h30 ainda é o mesmo dia (em UTC já seria amanhã)", () => {
    const night = new Date("2026-12-10T00:30:00Z");
    expect(night.toISOString().slice(0, 10)).toBe("2026-12-10");
    expect(todayInSaoPaulo(0, night)).toBe("2026-12-09");
    expect(todayInSaoPaulo(14, night)).toBe("2026-12-23");
    expect(todayInSaoPaulo(-9, night)).toBe("2026-11-30");
  });
});
