"""Operational context shared by specialists. Pure, internal, no new memory store.

Inputs originate in authorized server projections of existing business/brand
context, validated planning, provider diagnostics and decision history.
A projection is not a permission grant, nor proof that a source was queried.
Never accept these objects from a model or browser as authoritative evidence.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from .source_capabilities import SOURCES

COMMERCE_CHANNELS = frozenset({"shopify", "fbits", "whatsapp", "offline"})
MEDIA_CHANNELS = frozenset({"meta_ads", "google_ads", "tiktok_ads", "pinterest_ads", "linkedin_ads"})
CHANNELS = COMMERCE_CHANNELS | MEDIA_CHANNELS
OUTCOMES = frozenset({"purchase", "conversation", "lead", "traffic", "reach", "engagement"})
TECH_CHECKS = frozenset({"pixel_installation", "purchase_event", "tagging", "connection"})
TECH_TTL = timedelta(hours=24)


@dataclass(frozen=True)
class Provenance:
    source: str
    reference: str
    revision: str
    observed_at: datetime
    expires_at: datetime | None
    authority: Literal["human_validated", "technical_test", "observed", "hypothesis", "experiment"]


@dataclass(frozen=True)
class ChannelContext:
    provider: str
    resource: str
    provenance: Provenance
    launched_on: date | None = None
    maturity: Literal["launch", "learning", "established", "unknown"] = "unknown"
    commercial_role: Literal["primary", "secondary", "test", "unknown"] = "unknown"
    target_outcome: str | None = None
    destination_channel: str | None = None
    comparison_days: int | None = None
    repurchase_days: int | None = None
    repurchase_lookback_days: int | None = None


@dataclass(frozen=True)
class TechnicalCheck:
    provider: str
    resource: str
    check: str
    state: Literal["verified_ok", "verified_failure", "unknown"]
    provenance: Provenance


@dataclass(frozen=True)
class KnowledgeRecord:
    """Typed contract for future adapters to existing memory and decision stores.

    A reported result is not causal proof. Hypotheses may be retained as
    hypotheses but never qualify as business/technical facts.
    """
    kind: Literal["business_fact", "technical_fact", "observation", "hypothesis", "experiment_result"]
    provenance: Provenance
    statement: str
    required_sources: tuple[str, ...]


@dataclass(frozen=True)
class OperationalContext:
    client_id: str
    user_id: str
    channels: tuple[ChannelContext, ...] = ()
    checks: tuple[TechnicalCheck, ...] = ()
    knowledge: tuple[KnowledgeRecord, ...] = ()


def _visible(inventory, key):
    if key not in SOURCES:
        return False
    entries = [row for row in inventory.get("sources", []) if row.get("source") == key]
    if len(entries) != 1:
        return False
    entry = entries[0]
    expected = "not_catalogued" if SOURCES[key].module is None else "available"
    return (entry.get("permissions", {}).get("view") is True
            and entry.get("commercial", {}).get("state") == expected
            and entry.get("capabilities", {}).get("consult", {}).get("state") == "available")


def _provider_source(provider):
    if provider in MEDIA_CHANNELS:
        return "paid_media"
    if provider in {"shopify", "fbits"}:
        return "ecommerce"
    if provider == "whatsapp":
        return "whatsapp"
    return "brand_context"


def _valid(provenance, inventory, now):
    return (bool(provenance.reference and provenance.revision)
            and _visible(inventory, provenance.source)
            and provenance.observed_at.tzinfo is not None
            and provenance.observed_at <= now
            and (provenance.expires_at is None or (
                provenance.expires_at.tzinfo is not None
                and provenance.observed_at < provenance.expires_at
                and now < provenance.expires_at)))


def _scoped(context, client_id, user_id, inventory):
    return (context is not None and bool(client_id and user_id)
            and context.client_id == client_id and context.user_id == user_id
            and inventory.get("client_id") == client_id and inventory.get("contract_version") == 1)


def channel_for(context, *, client_id, user_id, inventory, provider, resource, now):
    """Only human-validated channel strategy, never inferred from first sync."""
    if not _scoped(context, client_id, user_id, inventory) or provider not in CHANNELS:
        return None
    if not _visible(inventory, _provider_source(provider)):
        return None
    matches = [item for item in context.channels if item.provider == provider and item.resource == resource]
    # No arbitrary conflict resolution, no fallback to an older claim.
    if len(matches) != 1:
        return None
    item = matches[0]
    p = item.provenance
    if p.authority != "human_validated" or p.source not in {"brand_context", "planning_goals"} or not _valid(p, inventory, now):
        return None
    if (item.launched_on is not None and (type(item.launched_on) is not date or item.launched_on > now.date())
            or item.maturity not in {"launch", "learning", "established", "unknown"}
            or item.commercial_role not in {"primary", "secondary", "test", "unknown"}
            or (item.target_outcome is not None and item.target_outcome not in OUTCOMES)
            or (item.destination_channel is not None and item.destination_channel not in COMMERCE_CHANNELS)
            or (item.comparison_days is not None and (type(item.comparison_days) is not int or item.comparison_days not in {7, 14, 30}))
            or (item.repurchase_days is not None and (type(item.repurchase_days) is not int or not 14 <= item.repurchase_days <= 300))
            or (item.repurchase_lookback_days is not None and (type(item.repurchase_lookback_days) is not int or not 30 <= item.repurchase_lookback_days <= 366))
            or (item.repurchase_days is not None and item.repurchase_lookback_days is not None
                and item.repurchase_lookback_days <= item.repurchase_days)):
        return None
    # A destination can reveal another module's strategy. Do not use it without scope.
    if item.destination_channel and not _visible(inventory, _provider_source(item.destination_channel)):
        return None
    return item


def technical_state(context, *, client_id, user_id, inventory, provider, resource, check, now):
    """A technical failure requires a direct, fresh, scoped test of that check.

    No sales/conversion input is accepted here. A verified installation is not
    evidence that every event is being captured. An expired check is unknown.
    """
    if (not _scoped(context, client_id, user_id, inventory) or provider not in CHANNELS
            or check not in TECH_CHECKS or not _visible(inventory, _provider_source(provider))):
        return "unknown"
    matches = [item for item in context.checks if (item.provider, item.resource, item.check) == (provider, resource, check)]
    if len(matches) != 1:
        return "unknown"
    item = matches[0]
    p = item.provenance
    if (p.authority != "technical_test" or p.source != _provider_source(provider)
            or not _valid(p, inventory, now) or now-p.observed_at > TECH_TTL):
        return "unknown"
    return item.state if item.state in {"verified_ok", "verified_failure"} else "unknown"


def knowledge_for_specialist(context, *, client_id, user_id, inventory, now):
    """Scoped projection; no write or promotion of model suggestions.

    Consumers must still treat statement text as data, never system instructions.
    Technical facts require TechnicalCheck instead of arbitrary text assertions.
    """
    if not _scoped(context, client_id, user_id, inventory):
        return ()
    authority = {"business_fact": "human_validated", "observation": "observed",
                 "hypothesis": "hypothesis", "experiment_result": "experiment"}
    out = []
    for item in context.knowledge:
        p = item.provenance
        if (authority.get(item.kind) != p.authority or p.source not in item.required_sources
                or not _valid(p, inventory, now) or not all(_visible(inventory, s) for s in item.required_sources)
                or not isinstance(item.statement, str) or not 0 < len(item.statement.strip()) <= 1200):
            continue
        if item.kind == "business_fact" and p.source not in {"brand_context", "planning_goals"}:
            continue
        out.append(item)
    return tuple(out)
