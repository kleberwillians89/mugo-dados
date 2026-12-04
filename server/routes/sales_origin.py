"""Vendas por origem do pedido (somente leitura, escopo da empresa)."""
from datetime import date

from fastapi import APIRouter, Header, HTTPException

from services.sales_by_origin import build_sales_by_origin
from services.tenant import require_client_read

router = APIRouter(prefix="/api/clients/{client_id}/sales-by-origin", tags=["sales-by-origin"])


@router.get("")
async def read_sales_by_origin(
    client_id: str,
    start: date | None = None,
    end: date | None = None,
    authorization: str | None = Header(default=None),
):
    cid = await require_client_read(client_id, authorization)
    if start and end and (end < start or (end - start).days > 366):
        raise HTTPException(422, "Período inválido.")
    try:
        return await build_sales_by_origin(
            cid, start=start.isoformat() if start else None, end=end.isoformat() if end else None,
        )
    except Exception as exc:
        print(f"[sales_by_origin] client_id={cid} status=error error_type={exc.__class__.__name__}")
        raise HTTPException(503, "Não foi possível carregar as vendas por origem. Tente novamente.") from None


@router.get("/ai-comparison")
async def read_ai_origin_comparison(
    client_id: str,
    start: date,
    end: date,
    authorization: str | None = Header(default=None),
):
    """Compara origens em memória usando o mesmo recorte da receita consolidada."""
    cid = await require_client_read(client_id, authorization)
    if start < date(2026, 1, 1) or end < start or (end - start).days > 365:
        raise HTTPException(422, "Informe um período válido, a partir de 01/01/2026, de até 366 dias.")
    try:
        result = await build_sales_by_origin(cid, start=start.isoformat(), end=end.isoformat(), compare_ai=True)
    except Exception as exc:
        print(f"[sales_by_origin] status=ai_comparison_error error_type={type(exc).__name__}")
        raise HTTPException(503, "Não foi possível comparar as origens agora.") from None
    return {
        "period": result["period"], "provider": result["provider"], "status": result["status"],
        "truncated": result.get("truncated"), "comparison": result.get("ai_origin_comparison"),
    }
