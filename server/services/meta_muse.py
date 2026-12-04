"""Optional, read-only Muse analysis adapter. No campaign mutations."""
import os
import json
import httpx
from .ai_runtime import AiRuntimeError
from .platform_ai import reason, disabled_error

RESPONSES_URL = "https://api.meta.ai/v1/responses"
CHAT_URL = "https://api.meta.ai/v1/chat/completions"

def generation_request(model: str, prompt: str):
    if model.startswith("muse-spark-"):
        return CHAT_URL, {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 4096}
    return RESPONSES_URL, responses_payload(model, prompt)


def responses_payload(model: str, prompt: str) -> dict:
    return {"model": model, "input": [{"role": "user", "content": [{"type": "input_text", "text": prompt}]}], "stream": False}

def response_text(data: dict) -> str:
    if "choices" in data:
        choice = data["choices"][0]
        content = choice.get("message", {}).get("content")
        return content.strip() if choice.get("finish_reason") == "stop" and isinstance(content, str) else ""
    if data.get("status") in ("incomplete", "failed", "cancelled"):
        return ""
    return "\n".join(part["text"] for item in data.get("output", []) if item.get("type") == "message" for part in item.get("content", []) if part.get("type") == "output_text" and isinstance(part.get("text"), str)).strip()

async def analyze_campaigns(client_id: str, metrics: list[dict]) -> str:
    if not client_id:
        raise AiRuntimeError("AI_TENANT_REQUIRED", "Empresa não identificada.", 400)
    off = await reason(client_id)
    if off:
        raise disabled_error(off)
    key = os.getenv("META_MODEL_API_KEY", "").strip()
    model = os.getenv("META_MUSE_MODEL", "").strip()
    bridge = os.getenv("MUSE_GATEWAY_SECRET", "").strip()
    if bridge:
        allowed = {x.strip() for x in os.getenv("MUSE_PILOT_CLIENTS", "").split(",") if x.strip()}
        if client_id not in allowed:
            raise AiRuntimeError("AI_MUSE_PILOT", "Muse em validação para empresas piloto.", 403)
    if not bridge and (not key or not model):
        raise AiRuntimeError("AI_MUSE_NOT_CONFIGURED", "Muse não configurado.", 503)
    # Accept only aggregate numeric metrics; never forward credentials or customer data.
    fields = ("spend", "impressions", "clicks", "ctr", "cpm", "cpa", "roas", "frequency", "purchases")
    data = [{k: row[k] for k in fields if type(row.get(k)) in (int, float)} for row in metrics[:100]]
    try:
        async with httpx.AsyncClient(timeout=60, follow_redirects=False, trust_env=False) as client:
            prompt = "Analise métricas agregadas de anúncios Meta em português. Não invente métricas nem execute mudanças. ROAS é multiplicador. Não presuma margem, objetivo ou benchmarks. Numere campanhas pela ordem de entrada. Indique dados ausentes.\n" + json.dumps(data, allow_nan=False)
            if bridge:
                response = await client.post("https://dados.mugoagencia.com.br/api/muse-catalog",
                    headers={"X-Muse-Diagnostic-Secret": bridge, "X-Muse-Diagnostic-Mode": "analysis"},
                    json={"metrics": data})
                response.raise_for_status()
                result = response.json().get("analysis")
                if not isinstance(result, str) or not result.strip():
                    raise ValueError("empty response")
                return result
            url, payload = generation_request(model, prompt)
            response = await client.post(url, headers={"Authorization": f"Bearer {key}"}, json=payload)
            errors = {401: ("AI_MUSE_AUTH", "Credencial Muse rejeitada."), 403: ("AI_MUSE_PERMISSION", "Permissão Muse insuficiente."), 404: ("AI_MUSE_MODEL", "Modelo ou endpoint Muse indisponível."), 429: ("AI_MUSE_LIMIT", "Limite Muse atingido.")}
            if response.status_code in errors:
                code, message = errors[response.status_code]
                raise AiRuntimeError(code, message, 502)
            response.raise_for_status()
            if response.json().get("status") == "incomplete":
                raise AiRuntimeError("AI_MUSE_LENGTH", "Análise Muse excedeu o limite de tokens.", 502)
            result = response_text(response.json())
            if not isinstance(result, str) or not result.strip():
                raise ValueError("empty response")
            return result
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        raise AiRuntimeError("AI_MUSE_ERROR", "Não foi possível consultar Muse.", 502) from None
