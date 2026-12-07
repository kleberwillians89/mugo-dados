import { describe, expect, it } from "vitest";
import { canViewCommercialRoute } from "./teamRules";

describe("commercial access pilot", () => {
  const all = () => true;
  it("separates contracted products even with overlapping individual permissions", () => {
    expect(canViewCommercialRoute("customers", ["crm"], all)).toBe(true);
    expect(canViewCommercialRoute("email_marketing", ["crm"], all)).toBe(false);
    expect(canViewCommercialRoute("whatsapp", ["crm"], all)).toBe(false);
    expect(canViewCommercialRoute("benchmark", ["clipping"], all)).toBe(false);
    expect(canViewCommercialRoute("social_report", ["reports"], all)).toBe(true);
    expect(canViewCommercialRoute("social_report", ["meta"], all)).toBe(false);
  });
  it("contract does not substitute for user permission", () => {
    expect(canViewCommercialRoute("social_report", ["reports"], () => false)).toBe(false);
    expect(canViewCommercialRoute("social_report", ["reports"], code => code === "social_report.view")).toBe(true);
  });
  it("empty contract retains basics and process groups cannot open hidden modules", () => {
    for (const route of ["home","users","tasks","briefing","library"]) expect(canViewCommercialRoute(route, [], all)).toBe(true);
    for (const route of ["calendar","social_report","process_relationship","process_analysis","process_social","mugo_ia","integrations","companies","unknown"]) expect(canViewCommercialRoute(route, [], all)).toBe(false);
    expect(canViewCommercialRoute("process_relationship", ["email_marketing"], all)).toBe(true);
    expect(canViewCommercialRoute("process_analysis", ["reports"], all)).toBe(true);
  });
  it("tenant switch does not reuse a different contract", () => {
    expect(canViewCommercialRoute("social_report", ["reports"], all)).toBe(true);
    expect(canViewCommercialRoute("social_report", ["crm"], all)).toBe(false);
    expect(canViewCommercialRoute("social_report", ["reports"], all)).toBe(true);
  });
});
