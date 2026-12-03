from __future__ import annotations

import time
from typing import Any, Dict
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query

from api_support import get_request_id
from services.intelligence import (
    LOG_STAGE_AUTHORIZATION,
    STAGE_CONTEXT,
    analysis_history,
    ask_intelligence,
    _log_ask_failure,
    calculate_intelligence_snapshot,
    conversation_messages,
    generate_analysis,
    latest_analysis,
    log_request_started,
    log_stage_completed,
    log_stage_failed,
)
from services.intelligence_conversations import list_conversations, rename_conversation, delete_conversation, create_conversation, resume_conversation
from services.business_context import load_business_context, save_business_context
from services.tenant import require_client_role, require_user_id, resolve_client_id

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


async def _context(
    client_id: str | None,
    x_client_id: str | None,
    authorization: str | None,
) -> tuple[str, str]:
    """Leitura: qualquer membro da empresa, inclusive viewer."""
    user_id = await require_user_id(authorization)
    resolved_client_id = await resolve_client_id(client_id or x_client_id, authorization)
    return resolved_client_id, user_id


def _log_stage_error(*, endpoint: str, client_id: str, stage: str, exc: BaseException) -> None:
    """Etapa e tipo do erro no log do servidor; nada sensível, nada ao cliente."""
    print(
        f"[intelligence][route] endpoint={endpoint} client_id={client_id} stage={stage} "
        f"status=error error_type={exc.__class__.__name__} code={str(exc)[:80]}"
    )


def _raise_service_error(exc: RuntimeError) -> None:
    code = str(exc or "INTELLIGENCE_ERROR")
    if code in {"AI_PROVIDER_NOT_CONFIGURED", "AI_BYOK_CREDENTIAL_MISSING", "AI_BYOK_CREDENTIAL_INVALID"}:
        raise HTTPException(
            status_code=409 if code == "AI_BYOK_CREDENTIAL_MISSING" else 503,
            detail="A configuracao de IA desta empresa precisa ser concluida em Integracoes.",
        ) from exc
    if code in {"AI_PROVIDER_AUTH", "AI_PROVIDER_PERMISSION", "AI_MODEL_UNAVAILABLE"}:
        raise HTTPException(status_code=422, detail="A chave ou o modelo de IA configurado para esta empresa nao esta disponivel.") from exc
    if code == "CONVERSATION_NOT_FOUND":
        raise HTTPException(status_code=404, detail="Conversa não encontrada para este usuário e empresa.") from exc
    if code in {"QUESTION_INVALID", "CONVERSATION_CREATE_FAILED", "CONVERSATION_TITLE_INVALID"} or "Período inválido" in code:
        raise HTTPException(status_code=400, detail=code) from exc
    if code.startswith("AI_GENERATION_COOLDOWN"):
        # Geração chama o provedor de IA: insistir é recusado com 429 e o
        # tempo de espera, nunca com erro genérico.
        _, _, seconds = code.partition(":")
        retry_after = seconds.strip() or "60"
        raise HTTPException(
            status_code=429,
            detail="A análise foi gerada há pouco. Aguarde alguns instantes para gerar outra.",
            headers={"Retry-After": retry_after},
        ) from exc
    if code == "AI_INSUFFICIENT_DATA":
        raise HTTPException(status_code=502, detail="Ainda não há dados suficientes para gerar uma análise confiável neste período.") from exc
    if code == "AI_TEMPORALLY_INCOMPATIBLE_SOURCES":
        raise HTTPException(status_code=502, detail="As fontes ainda não têm dados compatíveis para esta análise. Os dados anteriores continuam disponíveis.") from exc
    if code == "AI_PROVIDER_TIMEOUT":
        raise HTTPException(status_code=502, detail="A análise demorou mais que o esperado. Tente novamente mais tarde; a leitura anterior foi preservada.") from exc
    if code.startswith(("AI_UNTRUSTED_NUMERIC_TEXT", "AI_UNGROUNDED", "AI_UNSUPPORTED_CAUSALITY")):
        raise HTTPException(status_code=502, detail="Não foi possível validar as conclusões com os dados disponíveis. Nenhuma conclusão rejeitada foi publicada.") from exc
    raise HTTPException(
        status_code=502,
        detail="A análise não pôde ser concluída agora. Os demais dados continuam disponíveis.",
    ) from exc


@router.get("/business-context")
async def intelligence_business_context(
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    # Contexto da empresa: qualquer membro lê, inclusive viewer.
    cid, _ = await _context(client_id, x_client_id, authorization)
    return {"ok": True, "client_id": cid, **await load_business_context(cid)}


@router.put("/business-context")
async def intelligence_save_business_context(
    payload: Dict[str, Any],
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    # Escrever é mutação: viewer é recusado por require_client_role.
    cid = await require_client_role(client_id or x_client_id, authorization)
    user_id = await require_user_id(authorization)
    try:
        saved = await save_business_context(client_id=cid, user_id=user_id, payload=payload)
    except RuntimeError as exc:
        _raise_service_error(exc)
    return {"ok": True, "client_id": cid, **saved}


def _ai_throttle(cid: str) -> None:
    """Teto de chamadas de IA por empresa por minuto (mesmo do Studio): sem isso, um clique repetido ou um
    script gasta o crédito da OpenAI de todas as empresas."""
    from services.studio_calendar import StudioError
    from services.studio_engines import throttle
    try:
        throttle(cid)
    except StudioError:
        raise HTTPException(status_code=429, detail="Muitas perguntas seguidas para a IA. Espere um minuto e tente de novo.") from None


@router.post("/business-context/suggest")
async def intelligence_suggest_business_context(
    source: str = Query(default="history", pattern="^(history|knowledge)$"),
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    # Rascunho da IA para os campos vazios; não grava nada (quem salva é a equipe).
    cid = await require_client_role(client_id or x_client_id, authorization)
    from services.business_brain import suggest_business
    from services.studio_calendar import StudioError
    from services.studio_engines import throttle
    try:
        throttle(cid)
        return {"ok": True, "client_id": cid, **await (suggest_business(cid, from_knowledge=True) if source == "knowledge" else suggest_business(cid))}
    except StudioError as exc:
        raise HTTPException(status_code=503 if exc.code == "AI_PROVIDER_NOT_CONFIGURED" else 429 if exc.code == "AI_RATE_LIMIT" else 502,
                            detail="Não foi possível gerar a sugestão agora. Tente de novo em instantes.") from exc


@router.get("/context")
async def intelligence_context(
    include_commerce_details: bool = Query(default=True),
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    days: int = Query(default=30, ge=1, le=366),
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, _ = await _context(client_id, x_client_id, authorization)
    try:
        snapshot = await calculate_intelligence_snapshot(
            client_id=cid, start=start, end=end, days=days,
            include_external_research=False,
            **({"include_commerce_details": False} if not include_commerce_details else {}),
        )
    except RuntimeError as exc:
        _log_stage_error(endpoint="/api/intelligence/context", client_id=cid, stage=STAGE_CONTEXT, exc=exc)
        _raise_service_error(exc)
    except Exception as exc:
        # Erro não previsto na montagem do contexto: etapa identificada no log,
        # mensagem genérica para o cliente.
        _log_stage_error(endpoint="/api/intelligence/context", client_id=cid, stage=STAGE_CONTEXT, exc=exc)
        raise HTTPException(
            status_code=502,
            detail="A leitura dos dados não pôde ser concluída agora. Tente novamente em instantes.",
        ) from exc
    return {"ok": True, "snapshot": snapshot}


@router.get("/latest")
async def intelligence_latest(
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, _ = await _context(client_id, x_client_id, authorization)
    try:
        return await latest_analysis(cid, start, end)
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.post("/analyses")
async def intelligence_generate(
    payload: Dict[str, Any],
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    # request_id é o mesmo que o middleware [http] imprime e devolve no
    # header X-Request-ID: liga a linha do HTTP às etapas da análise.
    request_id = get_request_id()
    start = str(payload.get("start") or "") or None
    end = str(payload.get("end") or "") or None
    log_request_started(
        request_id=request_id,
        client_id=(client_id or x_client_id or "-"),
        period_start=start,
        period_end=end,
    )
    authorization_started = time.monotonic()
    try:
        # Gerar a análise é permitido a qualquer MEMBRO da empresa, viewer
        # incluído. A empresa é resolvida pelo backend contra a membership
        # real — o client_id do browser é só um pedido, e cross-tenant é 403.
        cid, user_id = await _context(client_id, x_client_id, authorization)
    except BaseException as exc:
        log_stage_failed(
            stage=LOG_STAGE_AUTHORIZATION,
            request_id=request_id,
            elapsed_ms=int((time.monotonic() - authorization_started) * 1000),
            exc=exc,
        )
        raise
    log_stage_completed(
        stage=LOG_STAGE_AUTHORIZATION,
        request_id=request_id,
        elapsed_ms=int((time.monotonic() - authorization_started) * 1000),
        client_id=cid,
    )
    _ai_throttle(cid)
    try:
        return await generate_analysis(
            client_id=cid,
            user_id=user_id,
            start=start,
            end=end,
            days=int(payload.get("days") or 30),
            request_id=request_id,
        )
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.get("/history")
async def intelligence_history(
    limit: int = Query(default=20, ge=1, le=100),
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, _ = await _context(client_id, x_client_id, authorization)
    return await analysis_history(cid, limit)


@router.post("/ask")
async def intelligence_ask(
    payload: Dict[str, Any],
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    _ai_throttle(cid)
    started = time.monotonic()
    try:
        return await ask_intelligence(
            client_id=cid,
            user_id=user_id,
            question=str(payload.get("question") or ""),
            conversation_id=str(payload.get("conversation_id") or "") or None,
            start=str(payload.get("start") or "") or None,
            end=str(payload.get("end") or "") or None,
        )
    except Exception as exc:
        if not getattr(exc, "_intelligence_ask_logged", False):
            _log_ask_failure(exc=exc, request_id=get_request_id(), stage="ask", started=started)
        if isinstance(exc, RuntimeError):
            _raise_service_error(exc)
        raise


@router.get("/conversations/{conversation_id}/messages")
async def intelligence_messages(
    conversation_id: str,
    client_id: str | None = Query(default=None),
    x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    try:
        return await conversation_messages(cid, user_id, conversation_id)
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.get("/conversations")
async def intelligence_conversations(
    limit: int = Query(default=25, ge=1, le=25), offset: int = Query(default=0, ge=0, le=10000),
    client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    return await list_conversations(cid, user_id, limit, offset)


@router.patch("/conversations/{conversation_id}")
async def intelligence_rename_conversation(
    conversation_id: str, payload: Dict[str, Any],
    client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    try:
        return await rename_conversation(cid, user_id, conversation_id, payload.get("title"))
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.delete("/conversations/{conversation_id}")
async def intelligence_delete_conversation(
    conversation_id: str,
    client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    try:
        return await delete_conversation(cid, user_id, conversation_id)
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.post("/conversations")
async def intelligence_create_conversation(
    client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    try:
        return await create_conversation(cid, user_id)
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.post("/conversations/{conversation_id}/resume")
async def intelligence_resume_conversation(
    conversation_id: str,
    client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias="X-Client-Id"),
    authorization: str | None = Header(default=None),
):
    cid, user_id = await _context(client_id, x_client_id, authorization)
    try:
        return await resume_conversation(cid, user_id, conversation_id)
    except RuntimeError as exc:
        _raise_service_error(exc)


@router.get('/reports/{analysis_id}/pdf')
async def intelligence_report_pdf(
    analysis_id: UUID, kind: str = Query(default='monthly', pattern='^(weekly|monthly)$'),
    client_id: str | None = Query(default=None), x_client_id: str | None = Header(default=None, alias='X-Client-Id'),
    authorization: str | None = Header(default=None),
):
    from fastapi.responses import Response
    from starlette.concurrency import run_in_threadpool
    from services.intelligence_reports import load_report, render_report
    from services.memory_budget import operation_memory
    cid, _ = await _context(client_id, x_client_id, authorization)
    try:
        record, company = await load_report(cid, str(analysis_id))
        async with operation_memory('intelligence_report_pdf', limit=True):
            data = await run_in_threadpool(render_report, record, company, kind)
    except RuntimeError as exc:
        if str(exc) == 'REPORT_NOT_FOUND':
            raise HTTPException(status_code=404, detail='Relatório não encontrado para esta empresa.') from exc
        if str(exc) == 'REPORT_PERIOD_INVALID':
            raise HTTPException(status_code=422, detail='O período salvo não corresponde ao formato escolhido.') from exc
        if str(exc) == 'REPORT_SIZE_LIMIT':
            raise HTTPException(status_code=422, detail='Relatório excede o limite seguro de exportação.') from exc
        raise
    return Response(data, media_type='application/pdf', headers={
        'Content-Disposition': f'attachment; filename="mugo-{record["period_start"]}-{record["period_end"]}.pdf"',
        'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    })
