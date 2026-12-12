"""Sentry: aviso imediato quando algo quebra (API e jobs).

Liga só com ``SENTRY_DSN`` no ambiente; sem ela, nada muda e nada sai do servidor.

LGPD: o Sentry recebe o erro, a rota e a empresa (id), nunca dado pessoal. Corpo da requisição, query string,
cookies e cabeçalhos de autorização são removidos antes do envio; e-mail/telefone que apareçam em mensagens são
mascarados. Erros esperados do pedido (4xx) não são enviados: só falha real do servidor.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
_SECRET = re.compile(r"(?i)(bearer\s+|token=|key=|secret=|password=|access_token=)[^\s&\"']+")
_STARTED = False


def scrub_text(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    value = _SECRET.sub(lambda m: m.group(1) + "<oculto>", value)
    value = _EMAIL.sub("<email>", value)
    return _PHONE.sub("<telefone>", value)


def _scrub(obj: Any, depth: int = 0) -> Any:
    if depth > 6:
        return obj
    if isinstance(obj, dict):
        return {k: _scrub(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrub(v, depth + 1) for v in obj]
    return scrub_text(obj)


def before_send(event: Dict[str, Any], hint: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Descarta erro esperado (4xx) e tira dado pessoal do que sobra."""
    exc = (hint or {}).get("exc_info", (None, None, None))[1] if hint else None
    status = getattr(exc, "status_code", None)
    if isinstance(status, int) and 400 <= status < 500:
        return None
    request = event.get("request")
    # Financial routes intentionally do not export exception payloads, including
    # stack-frame locals, to external monitoring. Match both concrete and
    # parameterized paths, with or without an absolute URL or query string.
    url = request.get("url", "") if isinstance(request, dict) else ""
    for path in (url, event.get("transaction", "")):
        if isinstance(path, str):
            clean = path.split("?", 1)[0].rstrip("/")
            if "/api/organizations/" in clean and clean.endswith(("/finance", "/scenario-advice", "/scenario-session", "/scenario-chat")):
                return None
    if isinstance(request, dict):
        request.pop("data", None)
        request.pop("cookies", None)
        request.pop("query_string", None)
        headers = request.get("headers")
        if isinstance(headers, dict):
            request["headers"] = {k: v for k, v in headers.items()
                                  if k.lower() not in {"authorization", "cookie", "x-cron-secret", "x-api-key"}}
    event.pop("user", None)
    for key in ("message", "logentry", "exception", "breadcrumbs", "extra"):
        if key in event:
            event[key] = _scrub(event[key])
    return event


def before_send_transaction(event: Dict[str, Any], hint: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    # No transaction traces (or attached span data) from private scenario routes.
    request = event.get("request")
    for path in (event.get("transaction", ""), request.get("url","") if isinstance(request,dict) else ""):
        if isinstance(path,str) and "/api/organizations/" in path and path.split("?",1)[0].rstrip("/").endswith(("/scenario-session","/scenario-chat")):
            return None
    return event


def init_error_monitoring(component: str) -> bool:
    """Liga o Sentry uma vez por processo. ``component``: "api" ou "jobs"."""
    global _STARTED
    dsn = (os.getenv("SENTRY_DSN") or "").strip()
    if _STARTED or not dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        return False
    sentry_sdk.init(
        dsn=dsn,
        environment=(os.getenv("APP_ENV") or "production").strip() or "production",
        release=(os.getenv("RENDER_GIT_COMMIT") or os.getenv("GITHUB_SHA") or "")[:12] or None,
        send_default_pii=False,
        traces_sample_rate=float(os.getenv("SENTRY_TRACES_SAMPLE_RATE") or 0),  # desempenho desligado por padrão (cota grátis)
        max_request_body_size="never",
        before_send=before_send,
        before_send_transaction=before_send_transaction,
    )
    sentry_sdk.set_tag("component", component)
    _STARTED = True
    return True


def tag_company(client_id: Any) -> None:
    """Marca a empresa (id) no erro atual, para filtrar no Sentry."""
    if not _STARTED or not client_id:
        return
    try:
        import sentry_sdk
        sentry_sdk.set_tag("client_id", str(client_id)[:64])
    except Exception:  # noqa: BLE001 — monitoramento nunca derruba o pedido
        pass
