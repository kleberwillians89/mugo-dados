/** Mantém orientações legíveis; falhas de infraestrutura usam o contexto da ação. */
export function uiMessage(cause: unknown, fallback: string): string {
  const text = cause instanceof Error ? cause.message.trim() : "";
  if (!text || /failed to fetch|networkerror|network error|load failed|fetch failed|timeout|timed out/i.test(text)) return fallback;
  if (/traceback|sqlstate|postgrest|pgrst\d+|violates .*constraint|relation .*does not exist|HTTP \d{3}|<html|<!doctype|\[object Object\]/i.test(text)) return fallback;
  return text;
}
