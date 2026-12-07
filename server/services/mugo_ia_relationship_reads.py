"""Read-only relationship aggregates; never return contacts, tokens or message bodies."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import math


def numeric(row, keys):
    return {k: v for k in keys if isinstance((v := row.get(k)), (int, float)) and not isinstance(v, bool) and math.isfinite(v)}


async def read_relationship(client_id, user_id, name, start, end, provider=None):
    from .tenant import require_user_client_access
    await require_user_client_access(user_id, client_id, fresh=True)
    period = {"start": start, "end": end}
    if name == "whatsapp_summary":
        from .whatsapp_insights import build_whatsapp_insights
        data = await build_whatsapp_insights(client_id, **period)
        if data.get("period") != period:
            raise ValueError("period mismatch")
        return {"period": period, "status": data.get("status"), "totals": numeric(data.get("totals") or {}, (
            "conversations", "converted_conversations", "conversion_rate", "orders", "revenue", "store_revenue",
            "ad_spend", "cost_per_conversation", "cost_per_sale", "ads_roas")),
            "window_days": data.get("window_days"), "note": "Atribuição de conversas, não relatório de entrega de disparos. Wake pode não ter vendas atribuídas."}
    if name == "email_summary":
        from .email_marketing import list_campaigns
        from mcp_readonly.tools import business_text
        rows = await list_campaigns(client_id)
        out = []
        for row in rows:
            stamp = row.get("started_at")
            if not stamp:
                continue
            day = datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(ZoneInfo("America/Sao_Paulo")).date().isoformat()
            if start <= day <= end:
                out.append({"name": business_text(row.get("name")), "started_day": day,
                    "stats": numeric(row.get("stats") or {}, ("sent","delivered","opened","clicked","bounced","failed","unsubscribed","recipients"))})
        return {"period": period, "campaigns": out, "note": "Até 100 campanhas recentes; métricas acumuladas das campanhas iniciadas no período, não eventos ocorridos no período. Ausência não confirma zero."}
    # These canonical screens expose rolling windows, not arbitrary calendar dates.
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    days = (date.fromisoformat(end)-date.fromisoformat(start)).days+1
    if date.fromisoformat(end) != today or not 1 <= days <= 180:
        return {"status": "unavailable", "note": "Este relatório suporta apenas janela móvel até hoje, de até 180 dias."}
    if name == "cart_summary":
        from .cart_recovery import overview
        data = await overview(client_id, days)
        return {"rolling_days": days, "provider": data.get("provider"),
            "summary": numeric(data.get("summary") or {}, ("carts","abandoned_value","contacted","recovered","recovered_value","recovery_rate","bought_without_contact","open")),
            "simulated": data.get("simulated"), "note": "Janela móvel de 24 horas por dia, não dias civis; somente carrinhos capturados, cobertura não certificada."}
    if name == "flow_summary":
        from .commercial_flows import overview
        data = await overview(client_id, days)
        return {"rolling_days": days, "journey_built_at": data.get("journey_built_at"),
            "simulated": data.get("simulated"), "flows": [{"kind": row.get("kind"), "result": numeric(row.get("result") or {}, ("sent","skipped","failed","buyers","revenue","conversion"))} for row in data.get("flows", [])],
            "note": "Janela móvel; atribuição depende da jornada e pode incluir simulação. Não equivale a receita incremental comprovada."}
    raise ValueError("unsupported read")
