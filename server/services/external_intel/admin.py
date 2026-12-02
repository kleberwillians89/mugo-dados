"""Painel do super admin da inteligência externa (PR 6).

Lê e altera só as tabelas ``intel_*``: status e franquia dos fornecedores, consumo global e por empresa no ciclo,
histórico de requisições, erros, controle de frequência, ligar/desligar por empresa e limites por plano.
Nunca lê nem devolve chave: o estado da chave vem de ``config.describe()`` (nome da variável, não o valor).
"""
from __future__ import annotations

import math
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Optional

from . import config

LIMIT_KEYS = ("clipping_runs_per_week", "references_per_week", "manual_searches_per_month",
              "competitor_analyses_per_month", "recommendations_per_week")
PROVIDER_FIELDS = {"enabled", "monthly_limit_units", "safety_reserve_pct", "cycle_anchor_day", "min_interval_ms",
                   "allowed_client_ids", "allow_persist", "allow_cross_tenant"}


class AdminInputError(ValueError):
    pass


def cycle_start(anchor: int, today: Optional[date] = None) -> date:
    """Mesmo cálculo de ``public.intel_cycle_start`` (UTC)."""
    today = today or datetime.now(timezone.utc).date()
    anchor = max(1, min(28, int(anchor or 1)))
    if today.day >= anchor:
        return today.replace(day=anchor)
    first = today.replace(day=1)
    prev_month = (first.replace(year=first.year - 1, month=12) if first.month == 1 else first.replace(month=first.month - 1))
    return prev_month.replace(day=anchor)


def next_renewal(anchor: int, today: Optional[date] = None) -> date:
    start = cycle_start(anchor, today)
    return start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)


def _units(row: Dict[str, Any]) -> int:
    return int(row.get("units_reserved") or 0) if row.get("status") == "reserved" else int(row.get("units_used") or 0)


def summarize(providers: List[Dict[str, Any]], ledger: List[Dict[str, Any]], tenants: Dict[str, Dict[str, Any]],
              names: Dict[str, str], active_tenants: int, today: Optional[date] = None) -> Dict[str, Any]:
    """Visão do ciclo atual de cada fornecedor + consumo por empresa. Puro, para teste."""
    env = config.describe()
    out_providers: List[Dict[str, Any]] = []
    by_client: Dict[str, Dict[str, Any]] = {}
    for p in providers:
        name = p["provider"]
        start = cycle_start(p.get("cycle_anchor_day") or 1, today)
        rows = [r for r in ledger if r.get("provider") == name and str(r.get("cycle_start")) == start.isoformat()
                and r.get("status") in ("reserved", "committed")]
        used = sum(_units(r) for r in rows)
        limit = p.get("monthly_limit_units") if p.get("monthly_limit_units") is not None else p.get("reported_limit")
        reserve = int(p.get("safety_reserve_pct") or 20)
        usable = math.floor(limit * (100 - reserve) / 100) if limit is not None else None
        fair = math.floor(usable / max(1, active_tenants)) if usable is not None else None
        out_providers.append({
            "provider": name, "enabled": bool(p.get("enabled")), "unit": p.get("unit"),
            "key_configured": env.get(name, {}).get("configured", False), "key_env": env.get(name, {}).get("env"),
            "expected_env": env.get(name, {}).get("expected_env"),
            "limit": limit, "limit_source": "configurada" if p.get("monthly_limit_units") is not None else
            ("informada pelo fornecedor" if p.get("reported_limit") is not None else "desconhecida"),
            "safety_reserve_pct": reserve, "usable": usable, "used": used,
            "available": (usable - used) if usable is not None else None, "fair_share_per_company": fair,
            "reported_remaining": p.get("reported_remaining"), "reported_at": p.get("reported_at"),
            "cycle_start": start.isoformat(), "renews_at": p.get("renews_at") or next_renewal(p.get("cycle_anchor_day") or 1, today).isoformat(),
            "cycle_anchor_day": p.get("cycle_anchor_day") or 1, "min_interval_ms": p.get("min_interval_ms") or 0,
            "allowed_client_ids": p.get("allowed_client_ids"), "allow_persist": bool(p.get("allow_persist")),
            "allow_cross_tenant": bool(p.get("allow_cross_tenant")),
            "last_error_code": p.get("last_error_code"), "last_error_at": p.get("last_error_at"),
            "blocked_reason": None if p.get("enabled") and limit is not None else
            ("desligado" if not p.get("enabled") else "franquia desconhecida"),
        })
        for r in rows:
            cid = r.get("client_id") or "_publico"
            c = by_client.setdefault(cid, {"client_id": r.get("client_id"), "units": {}, "total": 0, "calls": 0,
                                           "name": names.get(cid) or ("Coleta pública compartilhada" if cid == "_publico" else cid)})
            c["units"][name] = c["units"].get(name, 0) + _units(r)
            c["total"] += _units(r)
            c["calls"] += 1
    companies = []
    for cid, name in sorted(names.items(), key=lambda kv: kv[1].lower()):
        settings = tenants.get(cid) or {}
        usage = by_client.get(cid) or {"units": {}, "total": 0, "calls": 0}
        companies.append({"client_id": cid, "name": name, "enabled": settings.get("enabled", True),
                          "plan": settings.get("plan") or "gratuito", "limits": settings.get("limits") or {},
                          "monthly_unit_cap": settings.get("monthly_unit_cap"), **{k: usage[k] for k in ("units", "total", "calls")}})
    shared = by_client.get("_publico")
    return {"providers": out_providers, "companies": companies, "shared": shared,
            "active_tenants": active_tenants}


async def overview() -> Dict[str, Any]:
    from ..ig_supabase import sb_rpc, sb_select
    providers = await sb_select("intel_providers", select="*", order="provider.asc", limit=20)
    oldest = min((cycle_start(p.get("cycle_anchor_day") or 1) for p in providers), default=datetime.now(timezone.utc).date())
    ledger = await sb_select("intel_usage_ledger", select="provider,client_id,status,units_reserved,units_used,cycle_start",
                             filters={"cycle_start": f"gte.{oldest.isoformat()}"}, limit=20000)
    clients = await sb_select("clients", select="id,name", limit=1000)
    names = {c["id"]: c.get("name") or c["id"] for c in clients}
    tenants = {t["client_id"]: t for t in await sb_select("intel_tenant_settings", select="*", limit=1000)}
    plans = await sb_select("intel_plan_limits", select="plan,limits", order="plan.asc", limit=50)
    runs = await sb_select("intel_runs", select="created_at,client_id,feature,need,status,provider,items_count,elapsed_ms,providers_tried",
                           order="created_at.desc", limit=60)
    try:
        active = int(await sb_rpc("intel_active_tenants", {}) or 0)
    except Exception:  # noqa: BLE001
        active = sum(1 for cid in names if (tenants.get(cid) or {}).get("enabled", True))
    data = summarize(providers, ledger, tenants, names, active)
    data["plans"] = plans
    data["limit_keys"] = list(LIMIT_KEYS)
    data["runs"] = [{**r, "client_name": names.get(r.get("client_id") or "", None)} for r in runs]
    data["errors"] = [r for r in data["runs"] if r.get("status") in ("unavailable", "blocked")][:20]
    data["engine_enabled"] = config.engine_enabled()
    return data


def clean_provider_patch(patch: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in (patch or {}).items():
        if key not in PROVIDER_FIELDS:
            raise AdminInputError(f"campo não permitido: {key}")
        if key in ("enabled", "allow_persist", "allow_cross_tenant"):
            out[key] = bool(value)
        elif key == "monthly_limit_units":
            out[key] = None if value in (None, "") else max(0, int(value))
        elif key == "safety_reserve_pct":
            pct = int(value)
            if pct < 20 or pct > 100:
                raise AdminInputError("a reserva de segurança é de no mínimo 20%")
            out[key] = pct
        elif key == "cycle_anchor_day":
            out[key] = max(1, min(28, int(value)))
        elif key == "min_interval_ms":
            out[key] = max(0, min(600000, int(value)))
        elif key == "allowed_client_ids":
            out[key] = None if value in (None, [], "") else [str(v)[:120] for v in value][:200]
    if not out:
        raise AdminInputError("nada para alterar")
    return out


def clean_limits(limits: Any) -> Dict[str, int]:
    if not isinstance(limits, dict):
        raise AdminInputError("limites inválidos")
    out = {}
    for key, value in limits.items():
        if key not in LIMIT_KEYS:
            raise AdminInputError(f"limite desconhecido: {key}")
        if value in (None, ""):
            continue
        out[key] = max(0, min(10000, int(value)))
    return out


async def update_provider(provider: str, patch: Dict[str, Any], *, user_id: str) -> Dict[str, Any]:
    from ..ig_supabase import sb_update
    if provider not in config.PROVIDERS:
        raise AdminInputError("fornecedor desconhecido")
    data = {**clean_provider_patch(patch), "updated_at": datetime.now(timezone.utc).isoformat(), "updated_by": user_id}
    rows = await sb_update("intel_providers", filters={"provider": f"eq.{provider}"}, patch=data)
    return rows[0] if rows else {}


async def update_tenant(client_id: str, patch: Dict[str, Any], *, user_id: str) -> Dict[str, Any]:
    from ..ig_supabase import sb_upsert
    row: Dict[str, Any] = {"client_id": client_id, "updated_at": datetime.now(timezone.utc).isoformat(), "updated_by": user_id}
    if "enabled" in patch:
        row["enabled"] = bool(patch["enabled"])
    if "plan" in patch:
        row["plan"] = str(patch["plan"] or "gratuito")[:40]
    if "limits" in patch:
        row["limits"] = clean_limits(patch["limits"] or {})
    if "monthly_unit_cap" in patch:
        cap = patch["monthly_unit_cap"]
        row["monthly_unit_cap"] = None if cap in (None, "") else max(0, int(cap))
    if len(row) <= 3:
        raise AdminInputError("nada para alterar")
    await sb_upsert("intel_tenant_settings", [row], on_conflict="client_id")
    return row


async def update_plan(plan: str, limits: Dict[str, Any]) -> Dict[str, Any]:
    from ..ig_supabase import sb_upsert
    name = str(plan or "").strip()[:40]
    if not name:
        raise AdminInputError("plano sem nome")
    clean = clean_limits(limits)
    missing = [k for k in LIMIT_KEYS if k not in clean]
    if missing:
        raise AdminInputError("informe todos os limites do plano")
    row = {"plan": name, "limits": clean, "updated_at": datetime.now(timezone.utc).isoformat()}
    await sb_upsert("intel_plan_limits", [row], on_conflict="plan")
    return row
