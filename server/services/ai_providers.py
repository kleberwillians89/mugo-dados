"""Transportes BYOK de texto estruturado, usados pelo motor existente do Studio."""
from __future__ import annotations

import json
import re
from typing import Any

import httpx
from jsonschema import ValidationError, SchemaError, validate

from .ai_runtime import AiRuntime, AiRuntimeError, bounded_output_tokens
from .ai_usage import track


_SECRETS = re.compile(r"(sk-[A-Za-z0-9_\-]{6,}|AIza[0-9A-Za-z_\-]{10,}|[A-Za-z0-9_\-]{32,})")


def provider_error_detail(response: Any) -> str:
    """Tipo + trecho curto da mensagem de erro do provedor, sem nada que pareça chave. Só para log do servidor."""
    try:
        error = response.json().get("error") or {}
    except (ValueError, TypeError, AttributeError):
        return "-"
    if not isinstance(error, dict):
        return "-"
    kind = str(error.get("type") or error.get("status") or error.get("code") or "-")[:60]
    message = _SECRETS.sub("[redacted]", str(error.get("message") or ""))
    message = re.sub(r"\s+", " ", message).strip()[:200]
    return f"{kind}: {message}" if message else kind


# Modelos do Claude que recusam tool_choice "tool"/"any" (aprendido na primeira recusa, por processo).
_AUTO_TOOL_MODELS: set[str] = set()
_AUTO_TOOL_NOTE = ("\n\nResponda obrigatoriamente chamando a ferramenta submit_result uma única vez, com o resultado "
                   "completo no formato pedido. Não escreva texto fora da ferramenta.")


def _rejects_forced_tool(response: Any) -> bool:
    if getattr(response, "status_code", 0) != 400:
        return False
    detail = provider_error_detail(response).lower()
    return "tool_choice" in detail and "not supported" in detail


def _auto_tool(payload: dict[str, Any]) -> dict[str, Any]:
    system = str(payload.get("system") or "")
    return {**payload, "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
            "system": system if system.endswith(_AUTO_TOOL_NOTE) else system + _AUTO_TOOL_NOTE}


def _json_from_text(text: str) -> Any:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (text or "").strip())
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no json object")
    return json.loads(cleaned[start:end + 1])


def _image(value: str) -> tuple[str, str]:
    match = re.fullmatch(r"data:(image/(?:jpeg|png|gif|webp));base64,([A-Za-z0-9+/=\s]+)", str(value))
    if not match:
        raise AiRuntimeError("AI_PROVIDER_REQUEST", "Este provedor requer imagens em formato de dados suportado.", 422)
    return match.group(1), match.group(2)


async def structured_json(runtime: AiRuntime, *, instructions: str, prompt: str, schema: dict[str, Any],
                          feature: str, operation: str = "default", images=(),
                          max_output_tokens: int | None = None, timeout: float = 90, private: bool = False) -> dict[str, Any]:
    limit = bounded_output_tokens(operation, max_output_tokens, runtime.model)
    if runtime.provider == "anthropic":
        content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        for image in images:
            mime, data = _image(image)
            content.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}})
        url = "https://api.anthropic.com/v1/messages"
        headers = {"x-api-key": runtime.api_key, "anthropic-version": "2023-06-01"}
        payload = {"model": runtime.model, "system": instructions, "max_tokens": limit,
                   "messages": [{"role": "user", "content": content}],
                   "tools": [{"name": "submit_result", "description": "Return the requested structured result.",
                              "input_schema": schema}], "tool_choice": {"type": "tool", "name": "submit_result", "disable_parallel_tool_use": True}}
    elif runtime.provider == "google":
        parts: list[dict[str, Any]] = [{"text": prompt}]
        for image in images:
            mime, data = _image(image)
            parts.append({"inlineData": {"mimeType": mime, "data": data}})
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{runtime.model}:generateContent"
        headers = {"x-goog-api-key": runtime.api_key}
        payload = {"systemInstruction": {"parts": [{"text": instructions}]},
                   "contents": [{"role": "user", "parts": parts}],
                   "generationConfig": {"maxOutputTokens": limit, "responseMimeType": "application/json",
                                        "responseJsonSchema": schema}}
    else:
        raise AiRuntimeError("AI_PROVIDER_INVALID", "Provedor nao suportado.", 422)

    usage: dict[str, int] = {}
    def record(error: str | None = None):
        track(client_id=runtime.client_id, feature=feature, model=runtime.model,
              credential_mode=runtime.mode, body={"usage": usage}, error_code=error)
    if runtime.provider == "anthropic" and runtime.model in _AUTO_TOOL_MODELS:
        payload = _auto_tool(payload)
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(url, headers=headers, json=payload)
            if runtime.provider == "anthropic" and _rejects_forced_tool(response):
                # Modelos novos do Claude não aceitam forçar a ferramenta: pede a mesma ferramenta em modo "auto".
                _AUTO_TOOL_MODELS.add(runtime.model)
                payload = _auto_tool(payload)
                response = await client.post(url, headers=headers, json=payload)
    except httpx.TimeoutException:
        record("timeout")
        raise AiRuntimeError("AI_PROVIDER_TIMEOUT", "O provedor demorou para responder.", 504) from None
    except httpx.HTTPError:
        record("network")
        raise AiRuntimeError("AI_PROVIDER_ERROR", "Nao foi possivel acessar o provedor.", 502) from None
    if response.status_code >= 400:
        code = {401: "AI_PROVIDER_AUTH", 403: "AI_PROVIDER_PERMISSION", 404: "AI_MODEL_UNAVAILABLE",
                429: "AI_PROVIDER_RATE", 400: "AI_PROVIDER_REQUEST"}.get(response.status_code, "AI_PROVIDER_ERROR")
        try:
            error = response.json().get("error") or {}
            description = str(error.get("message") or "").lower()
            if any(term in description for term in ("credit balance", "insufficient_quota", "billing limit", "quota exhausted")):
                code = "AI_PROVIDER_QUOTA"
            elif response.status_code == 400 and ("api key not valid" in description or "api_key_invalid" in description):
                code = "AI_PROVIDER_AUTH"
        except (ValueError, TypeError, AttributeError):
            pass
        # A mensagem do provedor pode ecoar chave/prompt; nunca propagá-la ao usuário. No log do servidor vai só o
        # tipo do erro e um trecho curto, com qualquer coisa parecida com chave removida, para diagnóstico.
        print(f"[ai_provider] provider={runtime.provider} model={runtime.model} feature={feature} "
              f"status={response.status_code} code={code}"+("" if private else f" detail={provider_error_detail(response)}"))
        record(code)
        status = 503 if code == "AI_PROVIDER_QUOTA" else 429 if response.status_code == 429 else 403 if response.status_code == 403 else 422 if response.status_code < 500 else 502
        raise AiRuntimeError(code, "O provedor recusou a solicitacao. Confira a chave, o modelo e os limites.", status)
    try:
        body = response.json()
        if runtime.provider == "anthropic":
            source = body.get("usage") or {}
            inp = sum(int(source.get(key) or 0) for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
            out = int(source.get("output_tokens") or 0)
            usage = {"input_tokens": inp, "output_tokens": out, "total_tokens": inp + out}
            blocks = [part for part in body.get("content", [])
                      if part.get("type") == "tool_use" and part.get("name") == "submit_result"]
            if operation == "strategic_report" and body.get("stop_reason") == "max_tokens":
                record("incomplete_output")
                print(f"[ai_provider] provider=anthropic feature={feature} reason=max_tokens output_tokens={out} limit={limit}")
                raise AiRuntimeError("AI_PROVIDER_INCOMPLETE", "Resposta incompleta do provedor.", 502)
            if body.get("stop_reason") == "tool_use" and len(blocks) == 1:
                result = blocks[0]["input"]
            elif body.get("stop_reason") == "end_turn" and not blocks:
                # Modo "auto": se o modelo respondeu em texto, aceita só um objeto JSON válido pelo mesmo schema.
                result = _json_from_text("".join(part.get("text", "") for part in body.get("content", [])
                                                 if part.get("type") == "text"))
            else:
                raise ValueError("incomplete, refused or unexpected tool response")
        else:
            source = body.get("usageMetadata") or {}
            inp = int(source.get("promptTokenCount") or 0)
            out = int(source.get("candidatesTokenCount") or 0) + int(source.get("thoughtsTokenCount") or 0)
            usage = {"input_tokens": inp, "output_tokens": out, "total_tokens": int(source.get("totalTokenCount") or inp + out)}
            candidate = body["candidates"][0]
            if operation == "strategic_report" and candidate.get("finishReason") == "MAX_TOKENS":
                record("incomplete_output")
                print(f"[ai_provider] provider=google feature={feature} reason=max_tokens output_tokens={out} limit={limit}")
                raise AiRuntimeError("AI_PROVIDER_INCOMPLETE", "Resposta incompleta do provedor.", 502)
            if candidate.get("finishReason") != "STOP":
                raise ValueError("incomplete or refused")
            result = json.loads("".join(part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought")))
        if not isinstance(result, dict):
            raise ValueError("not an object")
        validate(result, schema)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, ValidationError, SchemaError) as exc:
        if operation == "strategic_report":
            # Diagnostic metadata only; never log content, validation values or credentials.
            reason = "schema_mismatch" if isinstance(exc, ValidationError) else "schema_error" if isinstance(exc, SchemaError) else "decode_or_stop"
            print(f"[ai_provider] provider={runtime.provider} feature={feature} reason={reason} output_tokens={usage.get('output_tokens', 0)} limit={limit}")
        record("invalid_output")
        raise AiRuntimeError("AI_INVALID_OUTPUT", "O provedor nao devolveu um resultado valido.", 502) from None
    record()
    return result
