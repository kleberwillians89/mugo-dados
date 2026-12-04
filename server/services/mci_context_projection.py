"""Read-only canonical context projection and internal MCI preview.

No route, scheduler, model invocation or persistence. The caller supplies a
fresh record/field-level authorization callback from the central security
layer. Until that layer is homologated, do not wire this into a user endpoint
or provider request. The inventory is not authorization.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from typing import Awaitable, Callable

from .business_context import TABLE as BUSINESS_TABLE, FIELDS as BUSINESS_FIELDS
from .brand_knowledge import KNOWLEDGE
from .studio_calendar import PROFILE_TABLE
from .ig_supabase import sb_select
from .mci_core import AuthorizedSnapshot, preview, MAX_AGE, _rule, _available
from .mci_operational_context import _visible
from .mugo_notices import NOTICES, DISMISSALS

# No fallback to the legacy schema or arbitrary document content.
PROFILE_FIELDS = ("tone_of_voice", "personality", "audience", "restrictions", "visual_identity")
EDITORIAL_FIELDS = tuple(BUSINESS_FIELDS)
MAX_EDITORIAL_CHARS = 6500
# A capability check alone cannot attest that free-form text is cleared for
# a given user and purpose. This guard must also check record/field access.
Authorize = Callable[[str, str, str, tuple[str, ...], str], Awaitable[bool]]


@dataclass(frozen=True)
class EditorialEntry:
    source: str
    field: str
    text: str
    updated_at: str
    validation: str


@dataclass(frozen=True)
class Projection:
    client_id: str
    user_id: str
    version: str | None
    status: str
    entries: tuple[EditorialEntry, ...]
    coverage: tuple[tuple[str, str], ...]


def _stamp(value, now):
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None or stamp > now:
            return None
        return stamp.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError, OverflowError):
        return None


def _text(value, limit):
    return value.strip()[:limit] if isinstance(value, str) and value.strip() else None


def _fingerprint(entries):
    if not entries:
        return None
    # Updated_at alone is not a material change.
    payload = [(r.source, r.field, r.text, r.validation) for r in entries]
    return sha256(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _valid_scope(snapshot, now):
    return (bool(snapshot.client_id and snapshot.user_id)
            and now.tzinfo is not None and snapshot.inventory_checked_at.tzinfo is not None
            and timedelta(0) <= now-snapshot.inventory_checked_at <= MAX_AGE
            and snapshot.inventory.get("client_id") == snapshot.client_id
            and snapshot.inventory.get("contract_version") == 1
            and _visible(snapshot.inventory, "brand_context"))


async def _allowed(authorize, snapshot, table, fields, purpose):
    try:
        return await authorize(snapshot.client_id, snapshot.user_id, table, fields, purpose) is True
    except Exception:
        return False


async def load_editorial_context(snapshot: AuthorizedSnapshot, *, authorize: Authorize,
                                 now: datetime) -> Projection:
    """Read actual canonical tables, scoped to the caller's authorized fields.

    Purpose is explicitly internal_preview, not external model/MCP disclosure.
    Authorization is rechecked after each read and immediately before return.
    A rejected/mismatched row is discarded, never retried without filters.
    """
    cid, uid = snapshot.client_id, snapshot.user_id
    if not _valid_scope(snapshot, now):
        return Projection(cid, uid, None, "unavailable", (), ())
    specs = (
        (BUSINESS_TABLE, ("client_id", "updated_at", *EDITORIAL_FIELDS)),
        (PROFILE_TABLE, ("client_id", "updated_at", "profile")),
        (KNOWLEDGE, ("client_id", "updated_at", "knowledge", "manual_validated")),
    )
    entries = []
    coverage = []
    accepted = []
    for table, fields in specs:
        # The profile is JSONB. Access must authorize the whole JSON column,
        # not just the projected fields; do not grant it from module view.
        if not await _allowed(authorize, snapshot, table, fields, "internal_preview"):
            continue
        try:
            rows = await sb_select(table, select=",".join(fields),
                                   filters={"client_id": f"eq.{cid}"}, limit=2)
        except Exception:
            coverage.append((table, "unavailable"))
            continue
        if not await _allowed(authorize, snapshot, table, fields, "internal_preview"):
            return Projection(cid, uid, None, "unavailable", (), ())
        accepted.append((table, fields))
        if not rows:
            coverage.append((table, "not_observed"))
            continue
        if len(rows) != 1 or rows[0].get("client_id") != cid:
            coverage.append((table, "unavailable"))
            continue
        row = rows[0]
        stamp = _stamp(row.get("updated_at"), now)
        if stamp is None:
            coverage.append((table, "unavailable"))
            continue
        if table == BUSINESS_TABLE:
            raw = [(k, row.get(k), "saved_editorial") for k in EDITORIAL_FIELDS]
        elif table == PROFILE_TABLE:
            profile = row.get("profile")
            if not isinstance(profile, dict):
                coverage.append((table, "unavailable"))
                continue
            raw = [(k, profile.get(k), "saved_editorial") for k in PROFILE_FIELDS]
        else:
            if row.get("manual_validated") is not True:
                coverage.append((table, "unvalidated"))
                continue
            raw = [("knowledge", row.get("knowledge"), "validated_editorial")]
        count = 0
        for field, value, validation in raw:
            text = _text(value, 1800 if field == "knowledge" else 650)
            if text:
                entries.append(EditorialEntry(table, field, text, stamp, validation))
                count += 1
        coverage.append((table, "available" if count else "not_observed"))

    # Recheck all previously allowed reads; if access was revoked, discard
    # both content and coverage metadata rather than expose a partial leak.
    for table, fields in accepted:
        if not await _allowed(authorize, snapshot, table, fields, "internal_preview"):
            return Projection(cid, uid, None, "unavailable", (), ())
    permitted = {table for table, fields in accepted}
    # A read failure is also sensitive metadata. Do not expose it unless its
    # scope was checked again.
    safe_coverage = []
    for table, status in coverage:
        if table not in permitted:
            fields = dict(specs)[table]
            if not await _allowed(authorize, snapshot, table, fields, "internal_preview"):
                continue
        safe_coverage.append((table, status))
    # Business/profile fields have priority. Validated consolidated memory is
    # supplemental only: no overwrite, merging or extraction of asserted facts.
    remaining = MAX_EDITORIAL_CHARS
    bounded = []
    for entry in entries:
        if remaining <= 0:
            break
        bounded.append(replace(entry, text=entry.text[:remaining]))
        remaining -= len(bounded[-1].text)
    status = "available" if bounded and all(s == "available" for _, s in safe_coverage) else (
        "partial" if bounded else "unavailable")
    return Projection(cid, uid, _fingerprint(bounded), status, tuple(bounded), tuple(safe_coverage))


def internal_specialist_context(projection: Projection) -> dict:
    """Bounded data envelope, not permission to send externally.

    No model prompt is executed here. Free text remains editorial and may
    contain sensitive information; the integration must authorize and
    minimize again for its specific consumer and destination.
    """
    return {
        "status": projection.status,
        "context_version": projection.version,
        "editorial": [
            {"source": entry.source, "field": entry.field, "text": entry.text,
             "updated_at": entry.updated_at, "validation": entry.validation}
            for entry in projection.entries
        ],
        "rules": {
            "editorial_is_not_technical_evidence": True,
            "prefer_saved_business_and_profile": True,
            "do_not_infer_failure_from_zero": True,
            "do_not_infer_sales_from_attribution": True,
            "unknown_is_not_zero": True,
            "external_disclosure_authorized": False,
        },
    }


async def load_and_preview(snapshot: AuthorizedSnapshot, *, authorize: Authorize,
                           now: datetime, limit: int = 3) -> dict:
    """First internal read-to-preview path; caller still owns all other scopes.

    Observations/notices must already be authorized by the caller. Editorial
    text is not parsed to manufacture channel strategies or technical checks.
    Returns the preview and separately scoped editorial projection; no I/O
    beyond canonical read. Not an HTTP response.
    """
    projection = await load_editorial_context(snapshot, authorize=authorize, now=now)
    # Do not reuse a prior editorial revision after a denied or failed read.
    revised = replace(snapshot, context_version=projection.version)
    return {"preview": preview(revised, now=now, limit=limit),
            "editorial_context": internal_specialist_context(projection)}


# The caller must implement record-level visibility, including client_visible,
# resource ownership and the route/module for the exact signal.
AuthorizeNotice = Callable[[str, str, dict, str, str], Awaitable[bool]]
NOTICE_FIELDS = ("client_id", "key", "kind", "level", "last_seen_at", "resolved_at", "client_visible", "data")
DISMISSAL_FIELDS = ("client_id", "user_id", "notice_key", "level")
MAX_NOTICES = 300
MAX_DISMISSALS = 500


async def _notice_allowed(guard, snapshot, row, rule):
    # A failure to check record visibility is not equivalent to a denial.
    return await guard(snapshot.client_id, snapshot.user_id,
                       dict(row), rule.source, rule.route) is True


async def load_monitor_and_preview(snapshot: AuthorizedSnapshot, *, authorize: Authorize,
                                   authorize_notice: AuthorizeNotice, now: datetime, limit: int = 3) -> dict:
    """Read canonical context + persisted monitor signals + own dismissals.

    Reuses the existing monitor; does not run detectors, change a notice,
    send reminders or create tasks. Deliberately requires the future central
    authorization adapter, not the existing role-only for_user().
    """
    projection = await load_editorial_context(snapshot, authorize=authorize, now=now)
    revised = replace(snapshot, context_version=projection.version, notices=())
    monitor_status = "unavailable"
    cid, uid = snapshot.client_id, snapshot.user_id
    scoped = (bool(cid and uid) and now.tzinfo is not None
              and snapshot.inventory_checked_at.tzinfo is not None
              and timedelta(0) <= now-snapshot.inventory_checked_at <= MAX_AGE
              and snapshot.inventory.get("client_id") == cid
              and snapshot.inventory.get("contract_version") == 1)
    if (scoped and await _allowed(authorize, snapshot, NOTICES, NOTICE_FIELDS, "internal_preview")
            and await _allowed(authorize, snapshot, DISMISSALS, DISMISSAL_FIELDS, "internal_preview")):
        try:
            rows = await sb_select(NOTICES, select=",".join(NOTICE_FIELDS),
                                   filters={"client_id": f"eq.{cid}", "resolved_at": "is.null"},
                                   order="key.asc", limit=MAX_NOTICES+1)
            dismissed = await sb_select(DISMISSALS, select=",".join(DISMISSAL_FIELDS),
                                        filters={"client_id": f"eq.{cid}", "user_id": f"eq.{uid}"},
                                        order="notice_key.asc", limit=MAX_DISMISSALS+1)
            if (len(rows) > MAX_NOTICES or len(dismissed) > MAX_DISMISSALS
                    or any(r.get("client_id") != cid for r in rows)
                    or any(r.get("client_id") != cid or r.get("user_id") != uid for r in dismissed)):
                raise ValueError("Incomplete or mismatched scope")
            sources = {s["source"]: s for s in snapshot.inventory.get("sources", [])}
            allowed = []
            for row in rows:
                kind, key = row.get("kind"), row.get("key")
                if not isinstance(kind, str) or not isinstance(key, str):
                    continue
                rule = _rule(kind, key)
                if (rule is None or rule.route not in snapshot.allowed_routes
                        or not _available(sources.get(rule.source, {}), rule)
                        or row.get("resolved_at") is not None):
                    continue
                if await _notice_allowed(authorize_notice, snapshot, row, rule):
                    allowed.append((row, rule))
            if not (await _allowed(authorize, snapshot, NOTICES, NOTICE_FIELDS, "internal_preview")
                    and await _allowed(authorize, snapshot, DISMISSALS, DISMISSAL_FIELDS, "internal_preview")):
                raise PermissionError("Read access changed")
            visible = []
            for row, rule in allowed:
                if await _notice_allowed(authorize_notice, snapshot, row, rule):
                    visible.append({k: row[k] for k in NOTICE_FIELDS if k in row})
            revised = replace(revised, notices=tuple(visible), dismissals=(*snapshot.dismissals, *dismissed))
            monitor_status = "available"
        except Exception:
            # No fallback, no status details from the provider/DB.
            pass
    # Recheck editorial fields after monitor I/O; the result can live only
    # within the authorized request. A later consumer must authorize again.
    specs = {
        BUSINESS_TABLE: ("client_id", "updated_at", *EDITORIAL_FIELDS),
        PROFILE_TABLE: ("client_id", "updated_at", "profile"),
        KNOWLEDGE: ("client_id", "updated_at", "knowledge", "manual_validated"),
    }
    for table, _ in projection.coverage:
        if not await _allowed(authorize, snapshot, table, specs[table], "internal_preview"):
            projection = Projection(cid, uid, None, "unavailable", (), ())
            revised = replace(revised, context_version=None)
            break
    if monitor_status == "available" and not (
            await _allowed(authorize, snapshot, NOTICES, NOTICE_FIELDS, "internal_preview")
            and await _allowed(authorize, snapshot, DISMISSALS, DISMISSAL_FIELDS, "internal_preview")):
        revised = replace(revised, notices=(), dismissals=snapshot.dismissals)
        monitor_status = "unavailable"
    result = preview(revised, now=now, limit=limit)
    if monitor_status != "available":
        result = {**result, "status": "partial" if result["items"] else "unavailable", "total": None}
    return {"preview": result, "monitor_status": monitor_status,
            "editorial_context": internal_specialist_context(projection)}
