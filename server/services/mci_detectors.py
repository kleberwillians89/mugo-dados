"""Deterministic MCI detector inputs. No I/O or authorization grants.

All observations must be normalized by an authorized backend adapter using
canonical provider rules. Coverage must certify the actual dataset/resource,
not just the existence of a dashboard row. No adapter is wired in this PR.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Mapping
from zoneinfo import ZoneInfo

from .data_health import POLICIES

TZ = ZoneInfo("America/Sao_Paulo")
COMMERCE = frozenset({"shopify", "fbits"})
MEDIA = frozenset({"meta_ads", "google_ads"})
MAX_ROWS = 20000


@dataclass(frozen=True)
class Observation:
    client_id: str
    user_id: str
    detector: str
    provider: str
    resource: str
    definition: str
    start: date
    end: date
    checked_at: datetime
    complete: bool
    rows: tuple[Mapping[str, Any], ...]


def _instant(value):
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result if result.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def _decimal(value):
    if value is None or isinstance(value, bool):
        raise ValueError("Missing metric")
    try:
        out = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("Invalid metric") from None
    if not out.is_finite() or out < 0 or out > Decimal("1e15"):
        raise ValueError("Invalid metric")
    return out


def _count(value):
    n = _decimal(value)
    if n != n.to_integral_value():
        raise ValueError("Invalid count")
    return int(n)


def _days(start, end):
    return [start + timedelta(days=i) for i in range((end-start).days+1)]


def _scope(o, inventory, routes, now):
    spec = {
        "sales": (COMMERCE, ("ecommerce",), "ecommerce", 28, "recognized_orders_v1"),
        "recompra": (COMMERCE, ("crm", "ecommerce"), "customers", 180, "recognized_customer_orders_v1"),
        "media": (MEDIA, ("paid_media",), "media", 14, "conversion_count_brl_v1"),
    }.get(o.detector)
    if not spec:
        return None, "unsupported_detector"
    providers, required, route, length, definition = spec
    if o.provider not in providers or o.definition != definition:
        return None, "unsupported_definition"
    if route not in routes:
        return None, "scope_denied"
    sources = {s["source"]: s for s in inventory.get("sources", [])}
    for key in required:
        source = sources.get(key, {})
        if (source.get("permissions", {}).get("view") is not True
                or source.get("commercial", {}).get("state") != "available"
                or source.get("capabilities", {}).get("consult", {}).get("state") != "available"):
            return None, "scope_denied"
    if not o.resource or len(o.resource) > 100 or o.complete is not True or len(o.rows) > MAX_ROWS:
        return None, "incomplete_input"
    if (o.end != now.astimezone(TZ).date()-timedelta(days=1)
            or (o.end-o.start).days+1 != length):
        return None, "invalid_window"
    if (o.checked_at.tzinfo is None or o.checked_at > now
            or now-o.checked_at > timedelta(hours=2)):
        return None, "stale_input"
    period = inventory.get("period", {})
    if not (str(period.get("start") or "") <= o.start.isoformat()
            and period.get("start") and str(period.get("end") or "") >= o.end.isoformat()):
        return None, "unverified_coverage"
    # Inventory is necessary but not sufficient. The input adapter's complete
    # flag certifies the exact dataset/resource, including all pages and zeros.
    provider_source = sources["paid_media" if o.detector == "media" else "ecommerce"]
    matches = [row for row in provider_source.get("data", {}).get("datasets", [])
               if row.get("provider") == o.provider]
    if len(matches) != 1:
        return None, "unverified_coverage"
    health = matches[0]
    stamp = _instant(health.get("last_successful_sync_at"))
    stale = POLICIES[o.provider][1]
    if (health.get("configuration") != "configured" or health.get("freshness") != "synced"
            or health.get("reason") or health.get("period_coverage_verified") is not True
            or str(health.get("coverage_end") or "") < o.end.isoformat()
            or not stamp or stamp > now or not stale or now-stamp > timedelta(seconds=stale)):
        return None, "unverified_coverage"
    return (required, route), None


def _daily(o):
    expected = set(_days(o.start, o.end))
    seen = {}
    for row in o.rows:
        day = date.fromisoformat(row["date"])
        if day not in expected or day in seen:
            raise ValueError("Duplicate or outside window")
        seen[day] = row
    if set(seen) != expected:
        raise ValueError("Missing days; never fill zeros")
    return [seen[d] for d in sorted(expected)]


def _sales(o):
    days = _daily(o)
    a, b = [sum(_count(row["orders"]) for row in part) for part in (days[:14], days[14:])]
    if a < 20 or abs(b-a)*100 < 25*a or abs(b-a) < 5:
        return None
    return ("queda_pedidos" if b < a else "alta_pedidos",
            {"previous_orders": a, "current_orders": b}, 2 if abs(b-a)*2 >= a else 1)


def _media(o):
    days = _daily(o)
    if any(row.get("currency") != "BRL" or row.get("metric") != "conversions"
           or not isinstance(row.get("objective"), str) or not row["objective"] for row in days):
        raise ValueError("Incompatible media metric")
    if len({row["objective"] for row in days}) != 1 or len({row.get("conversion_definition") for row in days}) != 1:
        raise ValueError("Changed media objective or event")
    if not days[0].get("conversion_definition") or days[-1].get("status") != "ACTIVE":
        raise ValueError("Unconfirmed active campaign/event")
    a, b = [sum(_decimal(row["spend"]) for row in part) for part in (days[:7], days[7:])]
    x, y = [sum(_decimal(row["results"]) for row in part) for part in (days[:7], days[7:])]
    if a < 100 or b < 100 or x < 10:
        return None
    facts = {"previous_spend": str(a.normalize()), "current_spend": str(b.normalize()),
             "previous_results": str(x.normalize()), "current_results": str(y.normalize()),
             "objective": days[0]["objective"], "conversion_definition": days[0]["conversion_definition"]}
    if y == 0:
        return "sem_conversao", facts, 2
    if y < 5:
        return None  # small nonzero sample is too volatile
    if b*x >= Decimal("1.30")*a*y:
        return "custo_conversao_alto", facts, 2 if b*x >= Decimal("1.60")*a*y else 1
    return None


def _recompra(o):
    # Full 180-day history of recognized orders only. No contact details.
    # An unidentifiable order invalidates the cohort, rather than guessing.
    customers = {}
    orders = set()
    for row in o.rows:
        customer, order = row["customer_key"], row["order_key"]
        if not isinstance(customer, str) or not customer or not isinstance(order, str) or not order or order in orders:
            raise ValueError("Unresolved or duplicate identity")
        day = date.fromisoformat(row["date"])
        if not o.start <= day <= o.end:
            raise ValueError("Order outside window")
        orders.add(order)
        customers.setdefault(customer, []).append(day)
    cohort = [days for days in customers.values() if len(days) >= 2 and (o.end-max(days)).days >= 60]
    if len(cohort) < 5:
        return None
    return "recompra_inativa", {"customer_count": len(cohort), "days_without_purchase": 60,
                               "lookback_days": 180}, 2 if len(cohort) >= 20 else 1


RULES = {
    "sales": _sales, "media": _media, "recompra": _recompra,
}


def evaluate(o: Observation, *, client_id: str, user_id: str, inventory, routes, now):
    """Return (status, candidate). No raw identifiers of buyers or orders."""
    if (not client_id or not user_id or o.client_id != client_id or o.user_id != user_id
            or inventory.get("client_id") != client_id or inventory.get("contract_version") != 1):
        return "scope_denied", None
    spec, reason = _scope(o, inventory, routes, now)
    if reason:
        return reason, None
    for row in o.rows:
        if row.get("client_id") != client_id or row.get("resource") != o.resource:
            return "scope_denied", None
    try:
        found = RULES[o.detector](o)
    except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError):
        return "invalid_data", None
    if found is None:
        return "no_signal", None
    kind, facts, severity = found
    sources, route = spec
    return "candidate", {"kind": kind, "provider": o.provider, "resource": o.resource,
                         "facts": facts, "severity": severity, "sources": list(sources),
                         "route": route, "start": o.start.isoformat(), "end": o.end.isoformat(),
                         "observed_at": o.checked_at.isoformat(), "definition": o.definition}
