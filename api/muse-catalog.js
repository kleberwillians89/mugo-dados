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
