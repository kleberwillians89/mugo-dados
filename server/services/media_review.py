import math

def review_operation(item, campaign, planning, currency):
    """Preview only; never authorize or execute a mutation."""
    fallback = {"operation": "review"}
    if campaign.get("status") != "ACTIVE":
        return fallback
    operation = item.get("operation")
    if operation == "pause":
        return {"operation": "pause"}
    if operation != "reduce_budget" or currency != "BRL" or planning.get("status") != "aprovado":
        return fallback
    current = campaign.get("daily_budget")
    proposed = item.get("proposed_daily_budget")
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in (current, proposed)):
        return fallback
    if not 0 < proposed < current or proposed < current * 0.8:
        return fallback
    return {"operation": "reduce_budget", "current_daily_budget": round(current, 2), "proposed_daily_budget": round(proposed, 2), "currency": "BRL"}
