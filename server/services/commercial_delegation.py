"""C2a: pure policy for explicit delegation by independent tenant administrators.

This is a grant-planning primitive, not a route grant or an effective-access
resolver. Keep the current pilot dormant until the atomic writer, catalog UI
and route/source enforcement consume the same contract. Never use the mapping
below as a replacement for product-specific route authorization.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from . import team_access as ta
from .commercial_modules import COMMERCIAL_MODULES

# Each individual permission group has an explicit commercial prerequisite.
# Multiple alternative products share a code: the route must still require its
# exact product (e.g. origins.view cannot authorize WhatsApp merely via CRM).
MODULE_PREREQUISITES: dict[str, frozenset[str]] = {
    "team": frozenset(),              # local users and permissions
    "tasks": frozenset(),             # basic tasks; see exception below
    "calendar": frozenset({"social_media"}),
    "final_approval": frozenset({"social_media"}),
    "social_media": frozenset({"social_media"}),
    "ecommerce": frozenset({"ecommerce"}),
    "meta": frozenset({"meta"}),
    "google": frozenset({"google"}),
    "customers": frozenset({"crm", "email_marketing"}),
    "origins": frozenset({"crm", "whatsapp"}),
    "media": frozenset({"media"}),
    "social_report": frozenset({"reports"}),
    "clipping": frozenset({"clipping", "benchmark"}),
    "creators": frozenset({"creators"}),
    "engagement": frozenset({"engagement"}),
}
# These broad/mixed permissions are not safely separable yet. They remain
# outside local delegation until their source and action audits are complete.
UNREVIEWED_GROUPS = frozenset({"central", "brand_ai", "integrations"})
# Internal approval is an operational right; it is not a general admin grant.
# For now it requires the editorial contract. General task review is pending.
CODE_PREREQUISITES = {"tasks.approve": frozenset({"social_media"})}


@dataclass(frozen=True)
class DelegationPlan:
    """Explicit delta only; does not change roles, presets or broad flags."""
    grants: frozenset[str]
    revocations: frozenset[str]


def _codes(values: Iterable[str]) -> frozenset[str]:
    result = frozenset(values)
    if not result <= ta.ALL_CODES:
        raise ValueError("unknown_permission_code")
    return result


def eligible_codes(modules: Iterable[str]) -> frozenset[str]:
    """Catalog eligibility only, not actual access to a feature or source."""
    contracted = frozenset(modules)
    if not contracted <= COMMERCIAL_MODULES.keys():
        raise ValueError("unknown_commercial_module")
    result = set()
    for code in ta.ALL_CODES:
        group = code.split(".", 1)[0]
        if group not in MODULE_PREREQUISITES:
            continue
        prerequisites = CODE_PREREQUISITES.get(code, MODULE_PREREQUISITES[group])
        if not prerequisites or prerequisites & contracted:
            result.add(code)
    return frozenset(result)


def project_codes(modules: Iterable[str], codes: Iterable[str]) -> frozenset[str]:
    """Contract-filtered effective rights; never add permissions or authorize routes."""
    result=set(codes) & eligible_codes(modules)
    for code in tuple(result):
        if (code.endswith(".edit") or code in {"tasks.all","tasks.approve",ta.REPORT_GENERATE}) and code.split(".",1)[0]+".view" not in result:
            result.discard(code)
    if "calendar.view" in result and not {"final_approval.view","final_approval.edit"} <= result:
        result -= {"calendar.view","calendar.edit"}
    return frozenset(result)


def plan_delegation(*, modules: Iterable[str], actor_codes: Iterable[str],
                    actor_full_admin: bool, current_codes: Iterable[str],
                    requested_codes: Iterable[str], target_full_admin: bool = False,
                    target_internal: bool = False, self_edit: bool = False) -> DelegationPlan:
    """Compare explicit selections, never convert a preset into hidden grants.

    A full local admin can authorize contracted opt-ins, including paid report
    generation explicitly. A delegated manager cannot edit full admins, cannot
    delegate paid generation, and cannot grant/revoke rights beyond their own.
    Uncontracted stale rights may be explicitly revoked by a full admin, never
    newly granted. No change to an internal user or one's own permissions here.
    The existing narrow self report-generation flow requires a separate review.
    """
    eligible = eligible_codes(modules)
    actor = _codes(actor_codes)
    current = _codes(current_codes)
    wanted = _codes(requested_codes)
    if target_internal or self_edit or (target_full_admin and not actor_full_admin):
        raise PermissionError("protected_member")
    if not {"team.view", "team.edit"} <= actor:
        raise PermissionError("team_management_required")
    grants = wanted - current
    revocations = current - wanted
    if not grants <= eligible:
        raise PermissionError("permission_outside_contract")
    if not actor_full_admin:
        if (grants | revocations) & ta.EXPLICIT_ADMIN_CODES:
            raise PermissionError("explicit_admin_required")
        if not (grants | revocations) <= (actor & eligible):
            raise PermissionError("delegation_exceeds_actor")
    # Check prerequisite relationships for newly granted codes and for removal
    # of an existing prerequisite. Do not silently grant derived permissions.
    for code in wanted:
        if code.endswith(".edit") or code in {"tasks.all", "tasks.approve", ta.REPORT_GENERATE}:
            view = code.split(".", 1)[0] + ".view"
            if view not in wanted and (code in grants or view in revocations):
                raise PermissionError("view_permission_required")
    # Existing calendar compatibility derives final approval. Require it to be
    # explicitly represented before granting calendar.view in a new writer.
    if "calendar.view" in wanted and ("calendar.view" in grants or {"final_approval.view", "final_approval.edit"} & revocations):
        if not {"final_approval.view", "final_approval.edit"} <= wanted:
            raise PermissionError("calendar_approval_dependency")
    return DelegationPlan(grants, revocations)
