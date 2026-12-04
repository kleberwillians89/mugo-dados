"""Optional, read-only Muse analysis adapter. No campaign mutations."""
import os
import json
import httpx
from .ai_runtime import AiRuntimeError
from .platform_ai import reason, disabled_error

async def analyze_campaigns(client_id: str, metrics: list[dict]) -> str:
    if not client_id:
        raise AiRuntimeError("AI_TENANT_REQUIRED", "Empresa não identificada.", 400)
    off = await reason(client_id)
    if off:
        raise disabled_error(off)
    key = os.getenv("META_MODEL_API_KEY", "").strip()
    model = os.getenv("META_MUSE_MODEL", "").strip()
    if not key or not model:
        raise AiRuntimeError("AI_MUSE_NOT_CONFIGURED", "Muse não configurado.", 503)
    # Accept only aggregate numeric metrics; never forward credentials or customer data.
    fields = ("spend", "impressions", "clicks", "ctr", "cpm", "cpa", "roas", "frequency", "purchases")
    data = [{k: row[k] for k in fields if type(row.get(k)) in (int, float)} for row in metrics[:100]]
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False) as client:
            response = await client.post("https://api.meta.ai/v1/chat/completions", headers={"Authorization": f"Bearer {key}"}, json={"model": model, "messages": [{"role":"system","content":"Analise métricas agregadas de anúncios Meta em português. Identifique oportunidades e limitações dos dados. Não invente métricas, não execute mudanças. ROAS é multiplicador, não percentual. Não presuma margem, objetivo ou benchmarks; indique dados ausentes. Numere as campanhas pela ordem de entrada."},{"role":"user","content":json.dumps(data, allow_nan=False)}], "max_tokens": 4096})
            errors = {401: ("AI_MUSE_AUTH", "Credencial Muse rejeitada."), 403: ("AI_MUSE_PERMISSION", "Permissão Muse insuficiente."), 404: ("AI_MUSE_MODEL", "Modelo ou endpoint Muse indisponível."), 429: ("AI_MUSE_LIMIT", "Limite Muse atingido.")}
            if response.status_code in errors:
                code, message = errors[response.status_code]
                raise AiRuntimeError(code, message, 502)
            response.raise_for_status()
            if response.json()["choices"][0].get("finish_reason") == "length":
                raise AiRuntimeError("AI_MUSE_LENGTH", "Análise Muse excedeu o limite de tokens.", 502)
            result = response.json()["choices"][0]["message"]["content"]
            if not isinstance(result, str) or not result.strip():
                raise ValueError("empty response")
            return result
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        raise AiRuntimeError("AI_MUSE_ERROR", "Não foi possível consultar Muse.", 502) from None
