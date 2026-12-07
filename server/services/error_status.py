"""Status HTTP de um código de erro que a rota não mapeou.

Cada arquivo de rotas tem sua tabela código → (status, mensagem). Código fora da tabela caía em 502 ("Não foi
possível concluir agora"): campo obrigatório, item não encontrado ou recurso não configurado chegavam ao cliente
como falha do servidor e entravam na conta de erros. Aqui o status sai do próprio nome do código; as tabelas das
rotas continuam valendo primeiro. Só falha real (``*_FAILED``, timeout, erro do provedor) continua 502.
"""
from __future__ import annotations

import re
from typing import Tuple

# Ordem importa: a primeira regra que casar decide.
_RULES: Tuple[Tuple[str, int], ...] = (
    (r"^MIGRATION_|(^|_)MIGRATION_PENDING$", 503),
    (r"(^|_)NOT_FOUND$", 404),
    (r"(^|_)(FORBIDDEN|NOT_ALLOWED|PERMISSION_MISSING|PERMISSION|ACCESS_DENIED|INVALID_TENANT)$", 403),
    (r"(^|_)(COOLDOWN|RATE_LIMITED|OVER_LIMIT|LIMIT|THROTTLED)$", 429),
    (r"(^|_)(NOT_CONFIGURED|NOT_CONNECTED|NOT_LINKED|DISABLED|UNAVAILABLE|UNREACHABLE)$", 503),
    (r"(^|_)(LOCKED|IN_PROGRESS|NOT_READY|NOT_WAITING|CHANGED|CONFLICT|PENDING|EXISTS|EXPORTED|OPEN|CLOSED|"
     r"NOT_BUILT|NOT_RELEASED|VALIDATED|UNVERIFIED)$|(^|_)ALREADY_|_NOT_PENDING$|_NOT_IN_|_HAS_CONTENT$|_NEEDS_|^OUTSIDE_", 409),
    (r"(^|_)(INVALID|REQUIRED|TOO_LONG|TOO_LARGE|TOO_SHORT|TOO_HIGH|EMPTY|MISSING|NOT_APPROVED|REJECTED|UNSUPPORTED|"
     r"PRIVATE|BLOCKED|FOLDER|ONLY|INCOMPLETE|PAST|IN_PAST|OUT_OF_RANGE|WEIGHT_TOTAL)$|^(EMPTY|INVALID)_|(^|_)NO_[A-Z]|NOTHING|_CONFIRM_", 422),
)

_DETAIL = {
    404: "Não encontrado.",
    403: "Você não tem permissão para esta ação.",
    429: "Aguarde um instante e tente de novo.",
    503: "Esse recurso ainda não está disponível para esta empresa.",
    409: "Essa ação não pode ser feita agora.",
    422: "Confira as informações e tente de novo.",
}


def status_for(code: str, default: int = 502) -> int:
    text = str(code or "").strip().upper()
    for pattern, status in _RULES:
        if re.search(pattern, text):
            return status
    return default


def fallback(code: str, default: Tuple[int, str]) -> Tuple[int, str]:
    """(status, mensagem) para código fora da tabela da rota. Falha real mantém o 502 e a mensagem da rota."""
    status = status_for(code, default[0])
    return (status, default[1]) if status == default[0] else (status, _DETAIL.get(status, default[1]))
