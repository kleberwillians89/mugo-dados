// Transport selection is not authorization. Backend and RLS still decide access.
// Default: explicit pilot list. "all" includes future tenants; "legacy" is
// an emergency rollout switch, never a silent fallback after an API failure.
export function dashboardApiPilotSelected(
  clientId: string,
  configured = String(import.meta.env.VITE_DASHBOARD_READ_API_TENANTS || ""),
  mode = String(import.meta.env.VITE_DASHBOARD_READ_API_MODE || ""),
): boolean {
  if (!clientId.trim()) return false;
  const selection = mode.trim().toLowerCase();
  if (selection === "legacy") return false;
  if (selection === "all") return true;
  if (selection && selection !== "pilot") return false;
  return configured.split(",").map(id => id.trim()).includes(clientId);
}
