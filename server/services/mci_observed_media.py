"""Positive observed evidence, not coverage or attribution.

Pilot-only: no conversion or revenue inference from database default zeros.
One dated record per objective; no totals over incomplete dates/accounts.
"""
from datetime import timedelta, date
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from zoneinfo import ZoneInfo

from .ig_supabase import sb_select

OBJECTIVES = {
    "OUTCOME_SALES": ("Avalie a jornada de compra", "Relacione o tráfego à jornada de compra e às vendas efetivamente registradas nos canais comerciais. Não conclua que houve ou não houve vendas apenas com os cliques."),
    "OUTCOME_LEADS": ("Avalie a qualidade dos contatos", "Compare a entrega com os contatos qualificados e o objetivo comercial. Não trate cliques como leads."),
    "OUTCOME_ENGAGEMENT": ("Avalie o engajamento", "Compare criativos e interações compatíveis com o objetivo. Não avalie engajamento por compras."),
    "OUTCOME_TRAFFIC": ("Avalie a qualidade do tráfego", "Confira a qualidade das visitas e a experiência de destino. Cliques não equivalem a visitas ou vendas."),
    "LINK_CLICKS": ("Avalie a qualidade do tráfego", "Confira a qualidade das visitas e a experiência de destino. Cliques não equivalem a visitas ou vendas."),
}
MAX_ROWS = 500


async def media_observations(cid, now):
    end = now.astimezone(ZoneInfo("America/Sao_Paulo")).date()-timedelta(days=1)
    start = end-timedelta(days=6)
    rows = await sb_select("campaign_daily_stats",
        select="client_id,stat_date,campaign_id,ad_account_id,objective,spend,clicks",
        filters={"client_id": f"eq.{cid}", "stat_date": f"gte.{start}", "and": f"(stat_date.lte.{end},spend.gt.0,clicks.gt.0)"},
        order="stat_date.desc,campaign_id.asc", limit=MAX_ROWS+1)
    if len(rows)>MAX_ROWS or any(r.get("client_id") != cid for r in rows):
        raise ValueError("scope or limit")
    seen = set()
    candidates = {}
    for row in rows:
        try:
            day = date.fromisoformat(row["stat_date"])
            account, campaign = row["ad_account_id"], row["campaign_id"]
            objective = row["objective"]
            spend, clicks = Decimal(str(row["spend"])), Decimal(str(row["clicks"]))
            if (not isinstance(account,str) or not account or not isinstance(campaign,str) or not campaign
                    or not start<=day<=end or not spend.is_finite() or not clicks.is_finite()
                    or not 0<spend<=Decimal("1e12") or not 0<clicks<=Decimal("1e12")
                    or clicks!=clicks.to_integral_value()):
                raise ValueError("invalid evidence")
            key = (account,campaign,day)
            if key in seen:
                raise ValueError("duplicate evidence")
            seen.add(key)
            if objective not in OBJECTIVES:
                continue
            # Prefer latest day; strongest positive click evidence within that day.
            rank=(day,clicks,account,campaign)
            if objective not in candidates or rank>candidates[objective][0]:
                candidates[objective]=(rank,row)
        except (TypeError, KeyError, InvalidOperation, ValueError, OverflowError):
            raise ValueError("invalid evidence") from None
    items=[]
    for objective,(rank,row) in sorted(candidates.items(), key=lambda pair:pair[1][0],reverse=True):
        day,clicks,account,campaign=rank
        title,action=OBJECTIVES[objective]
        identity=sha256(f"mci-observed:{cid}:{objective}".encode()).hexdigest()
        items.append({"id":identity,"title":title,"explanation":
            f"Em {day.strftime('%d/%m/%Y')}, uma campanha Meta registrou investimento e {int(clicks):,} cliques totais. ".replace(",",".")
            +action+" É uma observação histórica, não diagnóstico de desempenho atual nem de mensuração.",
            "kind":"recommendation","critical":False,"route":"media","observed_at":now.isoformat()})
    return items[:3]
