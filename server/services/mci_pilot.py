"""Temporary, opt-in internal MCI pilot. No new grant to existing APIs.

A server-managed allowlist grants the *pilot* for explicit internal
user/company/source triples only. Direct active membership is mandatory;
global roles, legacy fallbacks and browser assertions are not accepted.
No external model, MCP, raw editorial text, execution or writes.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import os
import re
import time
from uuid import UUID

from .auth import get_user_from_bearer
from .commercial_modules import resolve_tenant_modules
from .ig_supabase import sb_select
from .mci_context_projection import (
    load_monitor_and_preview, BUSINESS_TABLE, PROFILE_TABLE, KNOWLEDGE,
    EDITORIAL_FIELDS, NOTICE_FIELDS, DISMISSAL_FIELDS, NOTICES, DISMISSALS,
)
from .mci_core import AuthorizedSnapshot
from .mci_observed_media import media_observations
from .source_capabilities import SOURCES, Dataset, _latest

PILOT_ENV = "MCI_INTERNAL_PILOT"
SCOPES = {
    "brand_context": frozenset({"brand_ai.view"}),
    "calendar_work_history": frozenset({"calendar.view", "final_approval.view"}),
    "paid_media": frozenset({"media.view"}),
    "email_marketing": frozenset({"customers.view"}),
}
ROUTES = {
    "calendar_work_history": frozenset({"calendar", "final_approval"}),
    "paid_media": frozenset({"media"}),
    "email_marketing": frozenset({"email_marketing"}),
}
INTERNAL_ROLES = {"agency_admin", "account_manager"}
CLIENT_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,100}\Z")


def _disabled():
    return {"enabled": False}


def _unavailable(client_id):
    return {"enabled": True, "client_id": client_id, "status": "unavailable", "items": [], "total": None}


def configured_scopes(client_id, uid):
    """Strict schema; malformed configuration disables the entire pilot."""
    if not isinstance(client_id, str) or not CLIENT_PATTERN.fullmatch(client_id):
        return frozenset()
    try:
        raw = os.getenv(PILOT_ENV, "")
        if not raw or len(raw) > 20000:
            return frozenset()
        value = json.loads(raw)
        if not isinstance(value, list) or len(value) > 100:
            return frozenset()
        grants = {}
        for entry in value:
            if not isinstance(entry, dict) or set(entry) != {"user_id", "client_id", "scopes"}:
                return frozenset()
            user, client, scopes = entry["user_id"], entry["client_id"], entry["scopes"]
            if (not isinstance(user, str) or str(UUID(user)) != user
                    or not isinstance(client, str) or not CLIENT_PATTERN.fullmatch(client)
                    or not isinstance(scopes, list) or not scopes
                    or any(not isinstance(s, str) or s not in SCOPES for s in scopes)
                    or len(scopes) != len(set(scopes)) or (user, client) in grants):
                return frozenset()
            grants[user, client] = frozenset(scopes)
        return grants.get((uid, client_id), frozenset())
    except (ValueError, TypeError, AttributeError):
        return frozenset()


async def _fresh_scopes(client_id, uid):
    scopes = configured_scopes(client_id, uid)
    if not scopes:
        return frozenset()
    filters = {"client_id": f"eq.{client_id}", "user_id": f"eq.{uid}"}
    # No cached role, no old-schema fallback, no inferred global membership.
    members, companies, overrides = await asyncio.gather(
        sb_select("client_memberships", select="client_id,user_id,role,status", filters=filters, limit=2),
        sb_select("clients", select="id,status", filters={"id": f"eq.{client_id}"}, limit=2),
        sb_select("client_member_permissions", select="client_id,user_id,permission_code,granted",
                  filters=filters, limit=501),
    )
    if (len(members) != 1 or len(companies) != 1 or len(overrides) > 500
            or members[0].get("client_id") != client_id or members[0].get("user_id") != uid
            or members[0].get("status") != "active" or members[0].get("role") not in INTERNAL_ROLES
            or companies[0].get("id") != client_id or companies[0].get("status") != "active"
            or any(r.get("client_id") != client_id or r.get("user_id") != uid
                   or type(r.get("granted")) is not bool for r in overrides)):
        return frozenset()
    denied = {r.get("permission_code") for r in overrides if not r["granted"]}
    # Explicit denials remain denials, even for the internal pilot.
    scopes = frozenset(s for s in scopes if not (SCOPES[s] & denied))
    if not scopes:
        return scopes
    commercial = await resolve_tenant_modules(client_id)
    if commercial.get("client_id") != client_id or commercial.get("resolution_error"):
        return frozenset()
    modules = set(commercial.get("commercial_modules", ()))
    return frozenset(s for s in scopes if SOURCES[s].module is None or SOURCES[s].module in modules)


async def _inventory(cid, scopes, now):
    """Use existing inventory's persisted evidence reader, only pilot sources."""
    gate = asyncio.Semaphore(4)

    async def describe(key):
        source = SOURCES[key]
        datasets = source.datasets
        if key == "paid_media":
            datasets = (Dataset("campaign_daily_stats", "stat_date"),)
        rows = list(await asyncio.gather(*(_latest(cid, d, gate) for d in datasets)))
        observed = any(r["availability"] == "observed" for r in rows)
        return {"source": key, "commercial": {"state": "not_catalogued" if source.module is None else "available"},
                "permissions": {"view": True, "module_edit": False},
                "data": {"availability": "observed" if observed else "unknown", "datasets": rows},
                "capabilities": {"consult": {"state": "available"},
                                 "recommend": {"state": "candidate" if observed else "unknown"}}}
    return {"client_id": cid, "contract_version": 1, "sources": list(await asyncio.gather(
        *(describe(s) for s in sorted(scopes))))}


async def internal_preview(client_id, authorization, *, prioritize=False):
    # Disabled installs do not even perform a pilot auth/DB query.
    if not os.getenv(PILOT_ENV) or not isinstance(client_id, str) or not CLIENT_PATTERN.fullmatch(client_id):
        return _disabled()
    try:
        identity = await get_user_from_bearer(authorization)
        uid = (identity or {}).get("id")
        if not configured_scopes(client_id, uid):
            return _disabled()
        scopes = await _fresh_scopes(client_id, uid)
    except Exception:
        return _disabled()
    if not scopes:
        return _disabled()
    now = datetime.now(timezone.utc)
    try:
        inventory = await _inventory(client_id, scopes, now)
        routes = frozenset(route for s in scopes for route in ROUTES.get(s, ()))
        snapshot = AuthorizedSnapshot(client_id, uid, inventory, (), routes, now)

        # These are exact, request-local scopes, NOT production authorization
        # callbacks that can be reused elsewhere. Final fresh auth below
        # discards the entire result if any grant changed during I/O.
        fields_by_table = {
            BUSINESS_TABLE: ("client_id", "updated_at", *EDITORIAL_FIELDS),
            PROFILE_TABLE: ("client_id", "updated_at", "profile"),
            KNOWLEDGE: ("client_id", "updated_at", "knowledge", "manual_validated"),
            NOTICES: NOTICE_FIELDS, DISMISSALS: DISMISSAL_FIELDS,
        }

        async def authorize(cid, user, table, fields, purpose):
            if (cid != client_id or user != uid or purpose != "internal_preview"
                    or fields_by_table.get(table) != fields):
                return False
            if table in {NOTICES, DISMISSALS}:
                return bool(routes)
            return "brand_context" in scopes

        async def authorize_notice(cid, user, row, source, route):
            # The allowlist explicitly authorizes all internal monitor records
            # in the selected source within this one company. No other records.
            return (cid == client_id and user == uid and row.get("client_id") == cid
                    and source in scopes and route in ROUTES.get(source, ()))

        result = await load_monitor_and_preview(snapshot, authorize=authorize,
            authorize_notice=authorize_notice, now=now, limit=3)
        observed = []
        evidence_partial = False
        if "paid_media" in scopes:
            try:
                observed = await media_observations(client_id, now)
            except Exception:
                evidence_partial = True
        # Validate session and memberships again without legacy caches.
        current = await get_user_from_bearer(authorization)
        if (current or {}).get("id") != uid or await _fresh_scopes(client_id, uid) != scopes:
            return _disabled()
        preview = result["preview"]
        # Explicit browser projection: no raw notices, context, references,
        # facts, IDs of business records, action payloads or model prompts.
        items = [{"id": item["id"], "title": item["title"], "explanation": item["explanation"],
                  "kind": item["kind"], "critical": item["critical"], "route": item["action"]["route"],
                  "observed_at": item["observed_at"]}
                 for item in preview["items"] if item["client_id"] == client_id
                 and item["action"]["route"] in routes]
        # Existing operational alerts take precedence. Observations are new
        # review suggestions, not duplicate legacy alerts or conversion diagnoses.
        can_prioritize = {"brand_context", "paid_media"} <= scopes and len(observed) >= 2
        ai_status = "not_requested"
        if prioritize and can_prioritize:
            editorial = await specialist_editorial_context(client_id, authorization)
            if editorial:
                observed, ai_status = await prioritize_observations(client_id, observed, editorial)
            else:
                ai_status = "unavailable"
            # Never return a result after a permission change during the model call.
            current = await get_user_from_bearer(authorization)
            if (current or {}).get("id") != uid or await _fresh_scopes(client_id, uid) != scopes:
                return _disabled()
        combined = (items + observed)[:3]
        return {"enabled": True, "client_id": client_id, "status": "partial" if evidence_partial else preview["status"],
                "items": combined, "total": None if evidence_partial or preview["total"] is None else preview["total"]+len(observed),
                "context_available": bool(result["editorial_context"]["editorial"]),
                "can_prioritize": can_prioritize, "ai_status": ai_status}
    except Exception:
        # No details or old context on failure. Recheck access even on error.
        try:
            current = await get_user_from_bearer(authorization)
            if (current or {}).get("id") == uid and await _fresh_scopes(client_id, uid) == scopes:
                return _unavailable(client_id)
        except Exception:
            pass
        return _disabled()


async def specialist_editorial_context(client_id, authorization):
    """Opt-in existing Muse request only. No new MCP permission.
    Read the same saved editorial fields as Mugô IA, with explicit pilot
    brand+media scope. Only minimized business fields go to the new recipient.
    No raw document, memory, public voice or individual record is forwarded.
    """
    try:
        identity = await get_user_from_bearer(authorization)
        uid = (identity or {}).get("id")
        if not {"brand_context", "paid_media"} <= configured_scopes(client_id, uid):
            return None
        scopes = await _fresh_scopes(client_id, uid)
        if not {"brand_context", "paid_media"} <= scopes:
            return None
        from .business_context import load_business_context
        from mcp_readonly.tools import business_text
        business = await load_business_context(client_id)
        fields = business.get("context") or {}
        # Keep destination-specific scope small; no names of contacts, credentials
        # or arbitrary document material. The same editorial fields retain their
        # labels and are treated only as premises.
        keys = ("segment","product_description","audience","positioning","commercial_context","goals")
        safe = {}
        for key in keys:
            value = business_text(fields.get(key), 320)
            if value and not re.search(r"(?i)bearer|api[_ -]?key|senha|password|token|secret|https?://",value):
                safe[key] = value
        current = await get_user_from_bearer(authorization)
        if (current or {}).get("id") != uid or await _fresh_scopes(client_id,uid) != scopes:
            return None
        return safe or None
    except Exception:
        return None


# Explicit user-triggered, per-company process-local cooldown; no cached
# content, no automatic calls on a page visit. Existing runtime handles BYOK.
_prioritize_at = {}


async def prioritize_observations(client_id, observations, editorial):
    """Model may rank existing evidence-backed suggestions, never add claims.
    Operational alerts are kept ahead of these suggestions by the caller.
    """
    if not 2 <= len(observations) <= 3 or not editorial:
        return observations, "unavailable"
    now = time.monotonic()
    if now-_prioritize_at.get(client_id, -1e9) < 60:
        return observations, "cooldown"
    if len(_prioritize_at) >= 500:
        _prioritize_at.clear()
    _prioritize_at[client_id] = now
    labels = list("ABC"[:len(observations)])
    options = dict(zip(labels,observations))
    try:
        from .studio_engines import throttle
        from .intelligence import _call_provider
        from .business_context import ANALYSIS_CONTEXT_POLICY
        throttle(client_id)
        schema = {"name":"mci_prioritization_v1","strict":True,"schema":{
            "type":"object","additionalProperties":False,"required":["order"],
            "properties":{"order":{"type":"array","items":{"type":"string","enum":labels},
                "minItems":len(labels),"maxItems":len(labels)}}}}
        payload = {"brand_context":editorial, "options":[
            {"label":k,"title":v["title"],"evidence":v["explanation"]} for k,v in options.items()]}
        result = await _call_provider(client_id=client_id,payload=payload,schema=schema,
            instructions=ANALYSIS_CONTEXT_POLICY+" Ordene as sugestões de investigação existentes segundo os objetivos editoriais e as evidências. Retorne somente a ordem dos rótulos; nunca invente nova conclusão.",
            max_output_tokens=100,timeout_seconds=12)
        order=result.get("order")
        if not isinstance(order,list) or len(order)!=len(labels) or sorted(order)!=labels:
            return observations,"unavailable"
        return [options[k] for k in order],"prioritized"
    except Exception:
        return observations,"unavailable"
