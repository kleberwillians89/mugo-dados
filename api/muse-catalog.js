import { createHash, timingSafeEqual } from "node:crypto";

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "POST") return res.status(405).json({ error: "method" });
  const secret = process.env.MUSE_DIAGNOSTIC_SECRET?.trim();
  const custom = req.headers["x-muse-diagnostic-secret"];
  const supplied = typeof custom === "string" ? "Bearer " + custom.trim() : req.headers.authorization;
  if (!secret || secret.length < 32) {
    return res.status(503).json({ error: "diagnostic_not_configured" });
  }
  if (typeof supplied !== "string" || !/^Bearer\s+\S+\s*$/i.test(supplied)) {
    return res.status(401).json({ error: "authorization_required" });
  }
  const token = supplied.replace(/^Bearer\s+/i, "").trim();
  const hash = value => createHash("sha256").update(value).digest();
  if (!timingSafeEqual(hash(token), hash(secret))) {
    return res.status(401).json({ error: "unauthorized" });
  }
  const key = process.env.META_MODEL_API_KEY?.trim();
  const model = process.env.META_MUSE_MODEL?.trim();
  if (!key || !model) return res.status(503).json({ configured: false });
  try {
    if (req.headers["x-muse-diagnostic-mode"] === "analysis") {
      const fields = new Set(["spend", "impressions", "clicks", "ctr", "cpm", "cpa", "roas", "frequency", "purchases"]);
      const rows = req.body?.metrics;
      if (!Array.isArray(rows) || rows.length > 100 || rows.some(row => !row || typeof row !== "object" || Array.isArray(row) || Object.entries(row).some(([k,v]) => !fields.has(k) || !Number.isFinite(v)))) {
        return res.status(400).json({ error: "invalid_metrics" });
      }
      if (!model.startsWith("muse-spark-")) return res.status(503).json({ error: "unsupported_model" });
      const prompt = "Analise métricas agregadas de anúncios Meta em português. Não invente métricas nem execute mudanças. ROAS é multiplicador. Não presuma margem, objetivo ou benchmarks. Numere campanhas pela ordem de entrada. Indique dados ausentes.\n" + JSON.stringify(rows);
      const response = await fetch("https://api.meta.ai/v1/chat/completions", {
        method: "POST",
        headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
        body: JSON.stringify({ model, messages: [{ role: "user", content: prompt }], max_tokens: 4096, stream: false }),
        redirect: "error",
        signal: AbortSignal.timeout(55000),
      });
      const data = response.ok ? await response.json() : null;
      const choice = data?.choices?.[0];
      if (choice?.finish_reason !== "stop" || typeof choice?.message?.content !== "string" || !choice.message.content.trim()) return res.status(502).json({ error: "analysis_failed" });
      return res.status(200).json({ analysis: choice.message.content.trim(), total_tokens: Number.isFinite(data?.usage?.total_tokens) ? data.usage.total_tokens : null });
    }
    if (req.headers["x-muse-diagnostic-mode"] === "generation") {
      if (!model.startsWith("muse-spark-")) return res.status(400).json({ error: "unsupported_test_model" });
      const response = await fetch("https://api.meta.ai/v1/chat/completions", {
        method: "POST",
        headers: { Authorization: "Bearer " + key, "Content-Type": "application/json" },
        body: JSON.stringify({ model, messages: [{ role: "user", content: "Reply with exactly OK." }], max_tokens: 4096, stream: false }),
        redirect: "error",
        signal: AbortSignal.timeout(55000),
      });
      const data = response.ok ? await response.json() : null;
      const choice = data?.choices?.[0];
      const ok = choice?.finish_reason === "stop" && choice?.message?.content?.trim() === "OK";
      return res.status(ok ? 200 : 502).json({
        generation_ok: ok, upstream_status: response.status,
        finish_reason: ["stop", "length"].includes(choice?.finish_reason) ? choice.finish_reason : null,
        total_tokens: Number.isFinite(data?.usage?.total_tokens) ? data.usage.total_tokens : null,
        region: process.env.VERCEL_REGION || "unknown",
      });
    }
    const response = await fetch("https://api.meta.ai/v1/models", {
      headers: { Authorization: "Bearer " + key },
      redirect: "error",
      signal: AbortSignal.timeout(12000),
    });
    const data = response.ok ? await response.json() : null;
    const models = Array.isArray(data?.data) ? data.data : [];
    return res.status(200).json({
      configured: true, upstream_status: response.status,
      catalog_count: models.length,
      model_available: models.some(item => item?.id === model),
      region: process.env.VERCEL_REGION || "unknown",
    });
  } catch {
    return res.status(502).json({ error: "upstream_unavailable" });
  }
}
