import { expect, test } from "vitest";
import { dashboardApiPilotSelected } from "./dashboardApiPilot";

test("piloto de transporte API exige seleção explícita; padrão e wildcard não habilitam", () => {
  expect(dashboardApiPilotSelected("a", "", "")).toBe(false);
  expect(dashboardApiPilotSelected("a", "*", "pilot")).toBe(false);
  expect(dashboardApiPilotSelected("a", " ab, b ", "")).toBe(false);
  expect(dashboardApiPilotSelected("a", " b, a ", "pilot")).toBe(true);
  expect(dashboardApiPilotSelected("", "", "")).toBe(false);
});

test("rollout global inclui empresas atuais e futuras, sem manter cadastro de IDs", () => {
  for (const id of ["roove", "tenant-existing", "future-tenant"]) {
    expect(dashboardApiPilotSelected(id, "", "all")).toBe(true);
  }
  expect(dashboardApiPilotSelected("", "", "all")).toBe(false);
  expect(dashboardApiPilotSelected("  ", "", "all")).toBe(false);
});

test("rollback explícito prevalece sobre lista; configuração inválida não habilita", () => {
  expect(dashboardApiPilotSelected("roove", "roove", "legacy")).toBe(false);
  expect(dashboardApiPilotSelected("roove", "roove", "typo")).toBe(false);
  expect(dashboardApiPilotSelected("future", "*", "")).toBe(false);
});
