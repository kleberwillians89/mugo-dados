import { expect, test } from "vitest";
import { dashboardApiPilotSelected } from "./dashboardApiPilot";

test("piloto de transporte API exige seleção explícita; padrão e wildcard não habilitam", () => {
  expect(dashboardApiPilotSelected("a", "")).toBe(false);
  expect(dashboardApiPilotSelected("a", "*")).toBe(false);
  expect(dashboardApiPilotSelected("a", " ab, b ")).toBe(false);
  expect(dashboardApiPilotSelected("a", " b, a ")).toBe(true);
  expect(dashboardApiPilotSelected("", "")).toBe(false);
});
