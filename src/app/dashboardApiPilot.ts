// Explicit opt-in at build time. No wildcard or automatic fall back on failure.
export function dashboardApiPilotSelected(clientId: string, configured = String(import.meta.env.VITE_DASHBOARD_READ_API_TENANTS || "")): boolean {
  return !!clientId && configured.split(",").map(id => id.trim()).includes(clientId);
}
