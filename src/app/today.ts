/** Dia civil em São Paulo (AAAA-MM-DD). `new Date().toISOString()` dá o dia em UTC: depois das 21h já é "amanhã". */
export function todayInSaoPaulo(offsetDays = 0, now = new Date()): string {
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: "America/Sao_Paulo", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
  if (!offsetDays) return today;
  const date = new Date(`${today}T12:00:00Z`);
  date.setUTCDate(date.getUTCDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}
