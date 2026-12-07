"""Bounded read-only operational queries for the authorized Mugô IA conversation."""
import asyncio
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def plan(question, today):
    q = unicodedata.normalize("NFKD", question.lower())
    q = "".join(c for c in q if not unicodedata.combining(c))
    dates = re.findall(r"(?<!\d)(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?!\d)", q)
    try:
        if len(dates) == 2:
            start, end = [date(int(y or today.year), int(m), int(d)) for d,m,y in dates]
        elif len(dates) == 1 and re.search(r"desde|ate|agora", q):
            d,m,y = dates[0]
            start,end = date(int(y or today.year),int(m),int(d)),today
        elif dates:
            return []
        elif "ontem" in q:
            start = end = today - timedelta(days=1)
        elif "hoje" in q:
            start = end = today
        elif match := re.search(r"ultimos?\s+(\d+)\s+dias?", q):
            start,end = today-timedelta(days=int(match[1])-1),today
        elif re.search(r"este mes|esse mes|mes atual", q):
            start,end = today.replace(day=1),today
        else:
            return []
        if not 0 <= (end-start).days < 366 or end > today:
            return []
    except (ValueError, OverflowError):
        return []
    calls = []
    def add(name, provider=None):
        calls.append(dict(name=name, start=start.isoformat(), end=end.isoformat(), provider=provider))
    if re.search(r"roas|cpc|cpa|anuncio|midia paga|google ads|meta ads|trafego pago", q):
        if "google" in q:
            add("get_paid_media","google_ads")
        elif re.search(r"meta|facebook|instagram", q):
            add("get_paid_media","meta")
        else:
            add("get_paid_media","meta")
            add("get_paid_media","google_ads")
    if re.search(r"ga4|sessoe|visitas|trafego do site", q):
        add("get_site_traffic")
    if re.search(r"origem das vendas|origem dos pedidos|vendas por origem", q):
        add("get_sales_by_origin")
    if re.search(r"recompra|clientes novos|clientes recorrentes|ticket por grupo", q):
        add("get_customer_summary")
    if re.search(r"\bmeta[s]?\b|objetivo de faturamento", q) and not re.search(r"meta ads|facebook", q):
        add("get_goals")
    if re.search(r"faturamento|receita|quantos pedidos|total de vendas", q):
        add("get_business_overview")
    if re.search(r"carrinh|checkout", q):
        add("cart_summary")
    if re.search(r"whatsapp|conversas|atendimento", q):
        add("whatsapp_summary")
    if re.search(r"e-mail|email|newsletter", q):
        add("email_summary")
    if re.search(r"automac|fluxos? automatic", q):
        add("flow_summary")
    if re.search(r"melhor(?:es)? horario|horario.*post", q):
        add("get_best_posting_times")
    if re.search(r"relatorio social|desempenho.*(?:instagram|conteudo|post)", q):
        add("get_social_report")
    return calls[:3]


async def operational_context(client_id, user_id, question):
    from mcp_readonly.tools import dispatch
    today = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    calls = plan(question, today)
    async def read(call):
        try:
            async with asyncio.timeout(25):
                if call["name"] in {"cart_summary", "whatsapp_summary", "email_summary", "flow_summary"}:
                    from .mugo_ia_relationship_reads import read_relationship
                    data = await read_relationship(client_id, user_id, **call)
                else:
                    data = await dispatch(user_id, company_id=client_id, **call)
            if len(json.dumps(data, ensure_ascii=False, default=str)) > 18000:
                return {**call, "status": "unavailable", "reason": "Resultado excede limite; reduza o período."}
            return {**call, "status": "returned", "data": data}
        except Exception:
            return {**call, "status": "unavailable"}
    return await asyncio.gather(*(read(call) for call in calls))
