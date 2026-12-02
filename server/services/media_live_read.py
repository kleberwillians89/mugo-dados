"""Leitura da IA das campanhas NO AR (Mídia On): Meta (conta inteira, ao vivo) e Google (sincronização diária).

O Resumo Executivo mostra a estratégia salva (pode ser de semanas atrás) e julgava tudo por receita/ROAS. Aqui:

1. lê da Meta TODAS as campanhas ativas da conta (do MUGOVERSO ou do Gerenciador), desde o início e últimos 7 dias,
   e do Google as campanhas que gastaram nos últimos dias (30 e 7 dias, da sincronização diária)
   (gasto, alcance, frequência, cliques, CTR, CPC, CPM, resultado do objetivo e, em vendas, valor de compra);
2. calcula sem IA os indicadores CERTOS para o objetivo de cada campanha (alcance: CPM e frequência; tráfego:
   CPC e CTR do link; vendas: ROAS e custo por compra; cadastros: custo por cadastro) e marca o que é sinal
   (fase de aprendizado, frequência alta, CTR baixo, verba acabando, campanha parada);
3. a IA (modelo forte + cérebro da marca + o que posts e anúncios já renderam) escreve o diagnóstico de cada
   campanha e as próximas ações, sempre pelo objetivo dela, e nunca chama de "sem conversão" uma campanha de
   alcance ou tráfego.

Cache de 30 min por marca (a Meta fecha os números com atraso; "Atualizar" força a releitura).
"""
from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .studio_calendar import StudioError

CACHE_TTL = 30 * 60
MAX_CAMPAIGNS = 20
_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}

OBJECTIVE_LABEL = {"vendas": "Vendas", "leads": "Cadastros", "trafego": "Tráfego para o site", "alcance": "Alcance",
                   "whatsapp": "Conversas no WhatsApp", "retencao": "Clientes que já compraram", "remarketing": "Remarketing",
                   "engajamento": "Engajamento"}
PURCHASE_VALUES = ("offsite_conversion.fb_pixel_purchase", "purchase", "omni_purchase")
# Referências amplas de mercado (Meta, Brasil) só para marcar sinal; a IA decide com o contexto.
CTR_LOW, CTR_GOOD = 0.8, 1.5          # CTR de link, %
FREQ_HIGH = 3.0                        # frequência média
LEARNING_DAYS = 3


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def kpis(objective: str, n: Dict[str, float]) -> Dict[str, Any]:
    """Indicadores do objetivo a partir dos totais. Puro, para teste."""
    spend, imp, reach = n.get("spend", 0.0), n.get("impressions", 0.0), n.get("reach", 0.0)
    link, results, value = n.get("link_clicks", 0.0), n.get("results", 0.0), n.get("purchase_value", 0.0)
    out: Dict[str, Any] = {
        "investido": round(spend, 2), "impressoes": int(imp), "alcance": int(reach),
        "frequencia": round(imp / reach, 2) if reach else None,
        "cpm": round(spend / imp * 1000, 2) if imp else None,
        "cliques_no_link": int(link), "ctr_link_pct": round(link / imp * 100, 2) if imp else None,
        "cpc_link": round(spend / link, 2) if link else None,
    }
    if objective in ("vendas", "retencao", "remarketing"):
        out.update({"compras": int(results), "custo_por_compra": round(spend / results, 2) if results else None,
                    "valor_de_compras": round(value, 2), "roas": round(value / spend, 2) if spend and value else None})
    elif objective in ("leads", "whatsapp", "engajamento"):
        out.update({"resultados": int(results), "custo_por_resultado": round(spend / results, 2) if results else None})
    return out


def flags(objective: str, total: Dict[str, Any], week: Dict[str, Any], *, days_running: Optional[int],
          days_left: Optional[int]) -> List[str]:
    """Sinais que a IA precisa considerar (regras fixas). Puro, para teste."""
    out: List[str] = []
    if days_running is not None and days_running < LEARNING_DAYS:
        out.append(f"no ar há {days_running} dia(s): ainda em fase de aprendizado, não julgar custo como definitivo")
    freq = total.get("frequencia")
    if freq and freq >= FREQ_HIGH:
        out.append(f"frequência {freq:.1f}: o mesmo público está vendo várias vezes (risco de saturação)")
    ctr = total.get("ctr_link_pct")
    if objective in ("trafego", "vendas", "leads", "remarketing") and ctr is not None and total.get("impressoes", 0) >= 2000:
        if ctr < CTR_LOW:
            out.append(f"CTR do link {ctr:.2f}%: baixo, o criativo ou a oferta não estão puxando o clique")
        elif ctr >= CTR_GOOD:
            out.append(f"CTR do link {ctr:.2f}%: bom")
    if week.get("investido", 0) == 0 and total.get("investido", 0) > 0:
        out.append("sem gasto nos últimos 7 dias: campanha parada ou sem entrega")
    if days_left is not None and 0 <= days_left <= 3:
        out.append(f"termina em {days_left} dia(s)")
    if objective in ("vendas", "retencao", "remarketing") and total.get("investido", 0) >= 100 and not total.get("compras"):
        out.append("já investiu sem nenhuma compra registrada pelo pixel (conferir pixel/evento antes de concluir)")
    return out


def _days(start: Any, end: Any, today: date) -> Tuple[Optional[int], Optional[int]]:
    def parse(v: Any) -> Optional[date]:
        try:
            return date.fromisoformat(str(v)[:10])
        except (TypeError, ValueError):
            return None
    s, e = parse(start), parse(end)
    return ((today - s).days if s else None), ((e - today).days if e else None)


# Objetivo da Meta (API) → objetivo do MUGOVERSO, para campanhas criadas fora dele.
META_OBJECTIVE = {
    "OUTCOME_SALES": "vendas", "CONVERSIONS": "vendas", "PRODUCT_CATALOG_SALES": "vendas",
    "OUTCOME_LEADS": "leads", "LEAD_GENERATION": "leads",
    "OUTCOME_TRAFFIC": "trafego", "LINK_CLICKS": "trafego", "OUTCOME_APP_PROMOTION": "trafego", "APP_INSTALLS": "trafego",
    "OUTCOME_AWARENESS": "alcance", "REACH": "alcance", "BRAND_AWARENESS": "alcance",
    "OUTCOME_ENGAGEMENT": "engajamento", "POST_ENGAGEMENT": "engajamento", "VIDEO_VIEWS": "engajamento", "PAGE_LIKES": "engajamento",
    "MESSAGES": "whatsapp",
}
RESULT_ACTIONS = {
    "leads": ("offsite_conversion.fb_pixel_lead", "lead", "onsite_conversion.lead_grouped"),
    "vendas": PURCHASE_VALUES, "retencao": PURCHASE_VALUES, "remarketing": PURCHASE_VALUES,
    "trafego": ("link_click",), "engajamento": ("post_engagement",),
    "whatsapp": ("onsite_conversion.messaging_conversation_started_7d", "onsite_conversion.total_messaging_connection"),
}
GOOGLE = "google"
GOOGLE_DAYS = 30
ACTIVE_GOOGLE_DAYS = 3  # o Google não guarda status aqui: "no ar" = gastou nos últimos 3 dias com dados


def meta_totals(line: Dict[str, Any], objective: str) -> Dict[str, float]:
    """Uma linha de insights (nível campanha) → totais usados por kpis(). Puro, para teste."""
    actions = {a.get("action_type"): _num(a.get("value")) for a in line.get("actions") or []}
    values = {a.get("action_type"): _num(a.get("value")) for a in line.get("action_values") or []}
    out = {"spend": _num(line.get("spend")), "impressions": _num(line.get("impressions")), "reach": _num(line.get("reach")),
           "link_clicks": _num(line.get("inline_link_clicks")),
           "results": next((actions[k] for k in RESULT_ACTIONS.get(objective, ()) if k in actions), 0.0),
           "purchase_value": next((values[k] for k in PURCHASE_VALUES if k in values), 0.0)}
    if objective == "alcance":
        out["results"] = out["reach"]
    return out


def google_kpis(n: Dict[str, float]) -> Dict[str, Any]:
    """Indicadores de uma campanha do Google (Pesquisa, PMax, Shopping). Puro, para teste."""
    spend, imp, clicks = n.get("cost", 0.0), n.get("impressions", 0.0), n.get("clicks", 0.0)
    conv, value = n.get("conversions", 0.0), n.get("conversion_value", 0.0)
    return {"investido": round(spend, 2), "impressoes": int(imp), "cliques": int(clicks),
            "ctr_pct": round(clicks / imp * 100, 2) if imp else None, "cpc": round(spend / clicks, 2) if clicks else None,
            "conversoes": round(conv, 1), "custo_por_conversao": round(spend / conv, 2) if conv else None,
            "valor_de_conversoes": round(value, 2), "roas": round(value / spend, 2) if spend and value else None}


def google_campaigns(rows: List[Dict[str, Any]], today: date) -> List[Dict[str, Any]]:
    """Linhas diárias por campanha (google_ads_daily_stats) → campanhas no ar com 30 e 7 dias. Puro, para teste."""
    if not rows:
        return []
    last_day = max(str(r.get("stat_date") or "")[:10] for r in rows)
    last = date.fromisoformat(last_day)
    week_from, active_from = (last.toordinal() - 6), (last.toordinal() - ACTIVE_GOOGLE_DAYS + 1)
    keys = ("cost", "impressions", "clicks", "conversions", "conversion_value")
    by: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        cid = str(r.get("campaign_id") or "")
        if not cid:
            continue
        day = date.fromisoformat(str(r.get("stat_date"))[:10]).toordinal()
        item = by.setdefault(cid, {"name": r.get("campaign_name") or "Campanha Google", "total": dict.fromkeys(keys, 0.0),
                                   "week": dict.fromkeys(keys, 0.0), "recent": 0.0, "first": day})
        item["first"] = min(item["first"], day)
        for k in keys:
            item["total"][k] += _num(r.get(k))
            if day >= week_from:
                item["week"][k] += _num(r.get(k))
        if day >= active_from:
            item["recent"] += _num(r.get("cost"))
    out = []
    stale = (today - last).days
    for cid, item in by.items():
        if item["recent"] <= 0:
            continue
        t, w = google_kpis(item["total"]), google_kpis(item["week"])
        signals = [f"dados do Google sincronizados até {last_day}" + (f" ({stale} dia(s) atrás)" if stale > 1 else "")]
        if t["investido"] >= 100 and not t["conversoes"]:
            signals.append("já investiu sem nenhuma conversão registrada no Google (conferir a tag de conversão)")
        if t["ctr_pct"] is not None and t["impressoes"] >= 2000 and t["ctr_pct"] < 1:
            signals.append(f"CTR {t['ctr_pct']:.2f}%: baixo para Google (anúncio ou palavra-chave pouco relevante)")
        out.append({"id": f"google:{cid}", "canal": "Google", "campanha": item["name"], "objetivo": "Google Ads",
                    "objetivo_id": GOOGLE, "periodo": f"últimos {GOOGLE_DAYS} dias", "desde_o_inicio": t, "ultimos_7_dias": w,
                    "sinais": signals})
    return out


async def _meta_campaigns(client_id: str, today: date) -> List[Dict[str, Any]]:
    """Todas as campanhas ATIVAS da conta de anúncios (criadas no MUGOVERSO ou no Gerenciador)."""
    import json
    from . import meta_ad_publisher as pub
    from .meta_live_insights import _paged
    account = await pub._ad_account(client_id)
    act, token = account["act"], account["token"]
    fields = "campaign_id,spend,impressions,reach,inline_link_clicks,actions,action_values"
    camps, total_rows, week_rows = await asyncio.gather(
        _paged(f"/{act}/campaigns", token, {"limit": 100, "fields": "id,name,objective,effective_status,daily_budget,lifetime_budget,start_time,stop_time",
                                           "effective_status": json.dumps(["ACTIVE"])}),
        _paged(f"/{act}/insights", token, {"level": "campaign", "fields": fields, "date_preset": "maximum", "limit": 200}),
        _paged(f"/{act}/insights", token, {"level": "campaign", "fields": fields, "date_preset": "last_7d", "limit": 200}),
    )
    try:
        drafts = {str((r.get("meta_ids") or {}).get("campaign_id")): r.get("payload") or {}
                  for r in await pub.list_drafts(client_id) if (r.get("meta_ids") or {}).get("campaign_id")}
    except Exception:  # noqa: BLE001
        drafts = {}
    totals = {str(r.get("campaign_id")): r for r in total_rows or []}
    weeks = {str(r.get("campaign_id")): r for r in week_rows or []}
    out = []
    for c in camps or []:
        cid = str(c.get("id"))
        draft = drafts.get(cid, {})
        objective = str(draft.get("objective") or META_OBJECTIVE.get(str(c.get("objective") or ""), "engajamento"))
        t = kpis(objective, meta_totals(totals.get(cid, {}), objective))
        w = kpis(objective, meta_totals(weeks.get(cid, {}), objective))
        if not t["investido"]:
            continue
        start = draft.get("start_date") or c.get("start_time")
        end = draft.get("end_date") or c.get("stop_time")
        running, left = _days(start, end, today)
        budget = draft.get("daily_budget") or (round(_num(c.get("daily_budget")) / 100, 2) or None)
        out.append({"id": f"meta:{cid}", "canal": "Meta", "campanha": c.get("name") or draft.get("name") or "Campanha",
                    "objetivo": OBJECTIVE_LABEL.get(objective, objective), "objetivo_id": objective,
                    "criada_no_mugoverso": bool(draft), "verba_diaria": budget, "inicio": str(start or "")[:10] or None,
                    "fim": str(end or "")[:10] or None, "dias_no_ar": running, "dias_restantes": left,
                    "desde_o_inicio": t, "ultimos_7_dias": w, "sinais": flags(objective, t, w, days_running=running, days_left=left)})
    return out


FALLBACK_DAYS = 90


def _digits(value: Any) -> str:
    return "".join(ch for ch in str(value or "") if ch.isdigit())


def _line_from_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Soma linhas diárias salvas pela sincronização numa linha de insights equivalente à da Meta."""
    actions: Dict[str, float] = {}
    values: Dict[str, float] = {}
    spend = impressions = reach = 0.0
    for row in rows:
        spend += _num(row.get("spend"))
        impressions += _num(row.get("impressions"))
        reach += _num(row.get("reach"))
        raw = row.get("raw_json")
        for line in raw if isinstance(raw, list) else []:
            if not isinstance(line, dict):
                continue
            for a in line.get("actions") or []:
                actions[str(a.get("action_type"))] = actions.get(str(a.get("action_type")), 0.0) + _num(a.get("value"))
            for a in line.get("action_values") or []:
                values[str(a.get("action_type"))] = values.get(str(a.get("action_type")), 0.0) + _num(a.get("value"))
    return {"spend": spend, "impressions": impressions, "reach": reach, "inline_link_clicks": actions.get("link_click", 0.0),
            "actions": [{"action_type": k, "value": v} for k, v in actions.items()],
            "action_values": [{"action_type": k, "value": v} for k, v in values.items()]}


async def _meta_campaigns_from_db(client_id: str, today: date) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    """Último dado bom: campanhas ativas pela sincronização automática (campaign_daily_stats), sem chamar a Meta.
    Usado quando a leitura ao vivo falha, para a tela nunca ficar vazia por limite da Meta."""
    from datetime import timedelta
    from .ig_supabase import sb_select
    act = ""
    try:
        from . import meta_ad_publisher as pub
        act = _digits((await pub._ad_account(client_id)).get("act"))
    except Exception:  # noqa: BLE001 — sem conta selecionada: usa o que houver salvo da empresa
        act = ""
    since = (today - timedelta(days=FALLBACK_DAYS)).isoformat()
    rows = await sb_select("campaign_daily_stats",
                           select="campaign_id,campaign_name,campaign_status,objective,ad_account_id,stat_date,spend,impressions,reach,raw_json,updated_at",
                           filters={"client_id": f"eq.{client_id}", "stat_date": f"gte.{since}"}, order="stat_date.asc", limit=20000)
    if act:
        rows = [r for r in rows if _digits(r.get("ad_account_id")) == act] or rows
    by_campaign: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        if row.get("campaign_id"):
            by_campaign.setdefault(str(row["campaign_id"]), []).append(row)
    week_start = (today - timedelta(days=7)).isoformat()
    recent = (today - timedelta(days=2)).isoformat()
    synced_at = max((str(r.get("updated_at") or "") for r in rows), default="") or None
    out = []
    for cid, items in by_campaign.items():
        last = items[-1]
        status = str(last.get("campaign_status") or "").upper()
        spent_recently = any(_num(r.get("spend")) > 0 and str(r.get("stat_date")) >= recent for r in items)
        if status and status != "ACTIVE":
            continue
        if not status and not spent_recently:
            continue
        objective = META_OBJECTIVE.get(str(last.get("objective") or ""), "engajamento")
        t = kpis(objective, meta_totals(_line_from_rows(items), objective))
        w = kpis(objective, meta_totals(_line_from_rows([r for r in items if str(r.get("stat_date")) >= week_start]), objective))
        if not t["investido"]:
            continue
        start = str(items[0].get("stat_date") or "")[:10] or None
        running, left = _days(start, None, today)
        out.append({"id": f"meta:{cid}", "canal": "Meta", "campanha": last.get("campaign_name") or "Campanha",
                    "objetivo": OBJECTIVE_LABEL.get(objective, objective), "objetivo_id": objective,
                    "criada_no_mugoverso": False, "verba_diaria": None, "inicio": start, "fim": None,
                    "dias_no_ar": running, "dias_restantes": left, "desde_o_inicio": t, "ultimos_7_dias": w,
                    "fonte": "ultima_sincronizacao",
                    "sinais": flags(objective, t, w, days_running=running, days_left=left)})
    return out, synced_at


def _brasilia_time(iso: Optional[str]) -> str:
    if not iso:
        return ""
    try:
        from zoneinfo import ZoneInfo
        moment = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        local = moment.astimezone(ZoneInfo("America/Sao_Paulo"))
        return local.strftime("%d/%m às %H:%M")
    except (ValueError, KeyError):
        return ""


async def _google_campaigns(client_id: str, today: date) -> List[Dict[str, Any]]:
    from datetime import timedelta
    from .google_ads import resolve_google_ads_context
    from .ig_supabase import sb_select
    context = await resolve_google_ads_context(client_id)
    start = (today - timedelta(days=GOOGLE_DAYS)).isoformat()
    rows = await sb_select("google_ads_daily_stats", filters={
        "client_id": f"eq.{client_id}", "connection_id": f"eq.{context.connection_id}", "customer_id": f"eq.{context.customer_id}",
        "stat_date": f"gte.{start}"}, limit=20000)
    return google_campaigns(rows, today)


_RATE_MESSAGE = ("A {label} limitou temporariamente as leituras desta conta, então as campanhas no ar não puderam ser "
                 "listadas. Tente de novo em alguns minutos.")


def _unavailable_reason(name: str, exc: Exception) -> Optional[Dict[str, Any]]:
    """Motivo legível quando um canal CONECTADO não pôde ser lido agora. Sem esse aviso a falha virava
    "nenhuma campanha no ar". Canal sem conexão ou sem conta selecionada continua silencioso."""
    from .integration_errors import IntegrationError
    label = "Meta" if name == "meta" else "Google"
    if isinstance(exc, StudioError):
        if exc.code == "AD_META_RATE_LIMITED":
            return {"canal": label, "code": exc.code, "message": _RATE_MESSAGE.format(label=label), "retryable": True}
        if exc.code == "AD_PERMISSION_MISSING":
            return {"canal": label, "code": exc.code, "retryable": False,
                    "message": "A conexão da Meta está sem permissão para ler os anúncios. Reconecte a Meta em Integrações."}
        if exc.code == "AD_META_REJECTED":
            return {"canal": label, "code": exc.code, "retryable": True,
                    "message": f"A Meta recusou a leitura das campanhas: {str(exc)[:200]}"}
        return None
    if isinstance(exc, IntegrationError):
        if exc.status_code == 429:
            return {"canal": label, "code": exc.code, "message": _RATE_MESSAGE.format(label=label), "retryable": True}
        if exc.status_code >= 500:
            return {"canal": label, "code": exc.code, "retryable": True,
                    "message": f"Não foi possível ler as campanhas da {label} agora. Tente de novo em alguns minutos."}
        return None
    import httpx
    if isinstance(exc, httpx.HTTPError):  # timeout/queda de rede ao falar com a plataforma
        return {"canal": label, "code": f"{name.upper()}_UNAVAILABLE", "retryable": True,
                "message": f"Não foi possível ler as campanhas da {label} agora. Tente de novo em alguns minutos."}
    return None


async def collect_detailed(client_id: str, today: Optional[date] = None, *, google_only: bool = False) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Campanhas no ar agora (Meta e Google) e os canais conectados que não puderam ser lidos.
    Um canal fora do ar não derruba o outro, mas a falha não pode virar "nenhuma campanha"."""
    today = today or datetime.now(timezone.utc).date()
    found: List[Dict[str, Any]] = []
    unavailable: List[Dict[str, Any]] = []
    sources = [("google", _google_campaigns)] if google_only else [("meta", _meta_campaigns), ("google", _google_campaigns)]
    for name, load in sources:
        try:
            found.extend(await load(client_id, today))
        except Exception as exc:  # noqa: BLE001 (sem conexão do canal é normal)
            print(f"[media_live_read] {name}_unavailable client_id={client_id} error_type={type(exc).__name__}")
            reason = _unavailable_reason(name, exc)
            if reason and name == "meta" and reason.get("retryable"):
                # Limite ou instabilidade da Meta: mostra o último dado bom salvo pela sincronização automática.
                try:
                    saved, synced_at = await _meta_campaigns_from_db(client_id, today)
                except Exception as db_exc:  # noqa: BLE001
                    print(f"[media_live_read] meta_fallback_failed client_id={client_id} error_type={type(db_exc).__name__}")
                    saved, synced_at = [], None
                if saved:
                    found.extend(saved)
                    when = _brasilia_time(synced_at)
                    reason = {**reason, "fallback": True, "synced_at": synced_at, "message": (
                        f"Mostrando o último dado salvo{f' (sincronizado em {when})' if when else ''}. "
                        "A leitura ao vivo da Meta está pausada por alguns minutos; os números se atualizam sozinhos quando ela liberar.")}
            if reason:
                unavailable.append(reason)
    found.sort(key=lambda c: -(c["ultimos_7_dias"].get("investido") or 0))
    return found[:MAX_CAMPAIGNS], unavailable


async def collect(client_id: str, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """Campanhas no ar agora, Meta (conta inteira) e Google. Um canal fora do ar não derruba o outro."""
    found, _ = await collect_detailed(client_id, today)
    return found


SCHEMA_NOTE = "veredito: escalar, manter, ajustar ou pausar."
INSTRUCTIONS = (
    "Você é o gestor de tráfego sênior da agência, lendo as campanhas que estão NO AR agora na Meta e no Google. "
    "Seja sagaz, direto e específico, como num WhatsApp para o dono da marca.\n"
    "REGRAS:\n"
    "- Julgue cada campanha PELO OBJETIVO DELA: Alcance → CPM, frequência e pessoas alcançadas; Tráfego → custo por clique no "
    "link e CTR do link; Vendas → ROAS, custo por compra e valor vendido; Cadastros/WhatsApp → custo por resultado; "
    "Google Ads → custo por conversão, ROAS, CPC e CTR. "
    "Nunca diga que uma campanha de alcance ou tráfego está 'sem conversão' ou com 'ROAS zero': não é o trabalho dela. "
    "Se for o caso, diga o que ela entrega para o funil (ex.: tráfego barato que pode alimentar remarketing).\n"
    "- Compare desde o início com os últimos 7 dias para dizer se está melhorando ou piorando. Compare Meta e Google entre si "
    "quando tiverem o mesmo papel (ex.: custo por venda nos dois).\n"
    "- EXPLICAÇÕES: o que nos números explica o resultado de cada campanha (ex.: CTR baixo puxa o CPC, frequência alta encarece, "
    "fase de aprendizado). Fale em sinal, não em certeza.\n"
    "- MELHORIAS: o que mudar para melhorar, campanha por campanha, em ordem de impacto.\n"
    "- Respeite os SINAIS (fase de aprendizado, frequência alta, CTR baixo, campanha parada, termina logo).\n"
    "- Use o calendário: datas como Black Friday mudam o que fazer (ex.: aquecer público antes, converter na data).\n"
    "- Use o CÉREBRO DA MARCA e o que posts e anúncios já renderam para dar ação com cara da marca.\n"
    "- Ação concreta e executável (ex.: 'subir a verba de R$ 30 para R$ 45/dia', 'trocar o criativo 2 pelo Reels X', "
    "'criar remarketing com quem clicou'). Nada genérico como 'monitorar diariamente'.\n"
    "- Não invente número: use só os dados. Português do Brasil, sem travessão. " + SCHEMA_NOTE
)


def _schema() -> Dict[str, Any]:
    from .studio_llm import STR, arr, obj
    return obj({"resumo": STR, "campanhas": arr(obj({"id": STR, "veredito": {"type": "string", "enum": ["escalar", "manter", "ajustar", "pausar"]},
                                                      "leitura": STR, "acao": STR})),
                "explicacoes": arr(obj({"id": STR, "texto": STR})), "melhorias": arr(obj({"id": STR, "texto": STR})),
                "proximos_passos": arr(STR)})


async def read(client_id: str, *, refresh: bool = False) -> Dict[str, Any]:
    hit = _CACHE.get(client_id)
    if hit and not refresh and time.monotonic() - hit[0] < CACHE_TTL:
        return {**hit[1], "cached": True}
    import json
    from .studio_llm import llm_json
    today = datetime.now(timezone.utc).date()
    campaigns, unavailable = await collect_detailed(client_id, today)
    checked_at = datetime.now(timezone.utc).isoformat()
    if not campaigns:
        result = {"resumo": None, "campanhas": [], "proximos_passos": [], "checked_at": checked_at,
                  "explicacoes": [], "melhorias": [], "unavailable": unavailable,
                  "message": (unavailable[0]["message"] if unavailable
                              else "Nenhuma campanha no ar com investimento na Meta ou no Google agora.")}
        if not unavailable:  # falha de leitura não fica em cache como "nenhuma campanha"
            _CACHE[client_id] = (time.monotonic(), result)
        return result
    prompt = (f"HOJE: {today.isoformat()}\nCAMPANHAS NO AR (Meta e Google; valores em reais):\n"
              + json.dumps([{k: v for k, v in c.items() if k != "objetivo_id"} for c in campaigns], ensure_ascii=False)
              + "\n\nEscreva: resumo (2 a 3 frases, o que está funcionando e o que não está, com número), uma leitura e uma ação "
                "por campanha (use o id recebido), explicacoes (o que explica o resultado, uma por campanha relevante, com o id), "
                "melhorias (o que pode melhorar, com o id, em ordem de impacto) e até 4 próximos passos em ordem de prioridade.")
    data = await llm_json(brand="estrategia", client_id=client_id, instructions=INSTRUCTIONS, prompt=prompt,
                          schema_name="media_live_read", schema=_schema(), temperature=0.3, timeout=90, guidance=False)
    by_id = {c["id"]: c for c in campaigns}
    reads = []
    for item in data.get("campanhas") or []:
        c = by_id.get(str(item.get("id")))
        if c:
            reads.append({"id": c["id"], "canal": c.get("canal", "Meta"), "campanha": c["campanha"], "objetivo": c["objetivo"],
                          "veredito": item.get("veredito"),
                          "leitura": str(item.get("leitura") or "")[:600], "acao": str(item.get("acao") or "")[:400],
                          "numeros": c["desde_o_inicio"], "ultimos_7_dias": c["ultimos_7_dias"], "sinais": c["sinais"]})
    def notes(key: str) -> List[Dict[str, Any]]:
        out = []
        for item in data.get(key) or []:
            c = by_id.get(str(item.get("id")))
            if c and str(item.get("texto") or "").strip():
                out.append({"id": c["id"], "canal": c.get("canal", "Meta"), "campanha": c["campanha"], "texto": str(item["texto"])[:500]})
        return out[:8]
    result = {"resumo": str(data.get("resumo") or "")[:800] or None, "campanhas": reads,
              "explicacoes": notes("explicacoes"), "melhorias": notes("melhorias"),
              "proximos_passos": [str(p)[:300] for p in data.get("proximos_passos") or []][:4], "checked_at": checked_at}
    _CACHE[client_id] = (time.monotonic(), result)
    return result


# ------------------------------------------------------------------ Mídia On enxuta: "Sua mídia agora" (sem IA)

MIN_SPEND_TO_JUDGE = 50.0      # abaixo disso, ainda não dá para dizer se vai bem
MIN_SPEND_TO_RECOMMEND = 100.0  # recomendação da IA só com dado suficiente
MIN_DAYS_TO_RECOMMEND = 7
WORSE_THAN_AVERAGE = 1.2        # custo dos últimos 7 dias 20% acima da média desde o início
_BAD_SIGNALS = ("frequência", "CTR do link", "sem gasto", "sem nenhuma compra", "sem nenhuma conversão", "CTR ")


def headline(objective_id: str, n: Dict[str, Any]) -> Dict[str, Any]:
    """O resultado que importa para o objetivo da campanha (o mesmo critério da leitura da IA)."""
    if objective_id == GOOGLE:
        return {"label": "conversões", "value": n.get("conversoes"), "cost_label": "custo por conversão",
                "cost": n.get("custo_por_conversao"), "roas": n.get("roas")}
    if objective_id == "alcance":
        return {"label": "pessoas alcançadas", "value": n.get("alcance"), "cost_label": "CPM", "cost": n.get("cpm"), "roas": None}
    if objective_id == "trafego":
        return {"label": "cliques no link", "value": n.get("cliques_no_link"), "cost_label": "custo por clique",
                "cost": n.get("cpc_link"), "roas": None}
    if objective_id in ("vendas", "retencao", "remarketing"):
        return {"label": "compras", "value": n.get("compras"), "cost_label": "custo por compra",
                "cost": n.get("custo_por_compra"), "roas": n.get("roas")}
    return {"label": "resultados", "value": n.get("resultados"), "cost_label": "custo por resultado",
            "cost": n.get("custo_por_resultado"), "roas": None}


def verdict(c: Dict[str, Any]) -> Dict[str, str]:
    """✅ indo bem / ⚠️ atenção / ⏳ aprendendo — por regras fixas, nunca pela IA. Puro, para teste."""
    total, week = c.get("desde_o_inicio") or {}, c.get("ultimos_7_dias") or {}
    days = c.get("dias_no_ar")
    if (days is not None and days < LEARNING_DAYS) or (total.get("investido") or 0) < MIN_SPEND_TO_JUDGE:
        return {"sinal": "aprendendo", "motivo": "Começou há pouco: ainda aprendendo, cedo para julgar."}
    for s in c.get("sinais") or []:
        if any(s.startswith(b) or b in s for b in _BAD_SIGNALS) and "bom" not in s:
            return {"sinal": "atencao", "motivo": s[:1].upper() + s[1:] + "."}
    head_total = headline(c.get("objetivo_id") or "", total)
    head_week = headline(c.get("objetivo_id") or "", week)
    if head_total["cost"] and head_week["cost"] and (week.get("investido") or 0) >= MIN_SPEND_TO_JUDGE \
            and head_week["cost"] > head_total["cost"] * WORSE_THAN_AVERAGE:
        up = round((head_week["cost"] / head_total["cost"] - 1) * 100)
        return {"sinal": "atencao", "motivo": f"{head_total['cost_label'].capitalize()} {up}% acima da média nos últimos 7 dias."}
    return {"sinal": "bem", "motivo": "Dentro do esperado para o objetivo."}


def can_recommend(c: Dict[str, Any]) -> bool:
    days = c.get("dias_no_ar")
    enough_days = days is None or days >= MIN_DAYS_TO_RECOMMEND  # Google não informa o início: vale o gasto
    return enough_days and (c.get("desde_o_inicio", {}).get("investido") or 0) >= MIN_SPEND_TO_RECOMMEND


async def now(client_id: str, *, google_only: bool = False) -> Dict[str, Any]:
    """Só campanhas ATIVAS (Meta ao vivo + Google sincronizado), com o resultado do objetivo e um sinal. Sem IA."""
    today = datetime.now(timezone.utc).date()
    campaigns, unavailable = await collect_detailed(client_id, today, google_only=True) if google_only else await collect_detailed(client_id, today)
    items, spend7 = [], 0.0
    for c in campaigns:
        objective_id = c.get("objetivo_id") or ""
        spend7 += c["ultimos_7_dias"].get("investido") or 0
        items.append({"id": c["id"], "canal": c.get("canal", "Meta"), "campanha": c["campanha"], "objetivo": c["objetivo"],
                      "investido": c["desde_o_inicio"].get("investido"), "investido_7d": c["ultimos_7_dias"].get("investido"),
                      "verba_diaria": c.get("verba_diaria"), "dias_no_ar": c.get("dias_no_ar"), "fim": c.get("fim"),
                      "resultado": headline(objective_id, c["desde_o_inicio"]), "recomendavel": can_recommend(c),
                      "fonte": c.get("fonte", "ao_vivo"), **verdict(c)})
    return {"campaigns": items, "spend_7d": round(spend7, 2), "unavailable": unavailable,
            "checked_at": datetime.now(timezone.utc).isoformat()}
