"""Stage B2: explicit, dormant commercial-access pilot.

No new grants: this gate is additional to tenant membership and individual
permissions. Only explicitly allowlisted independent tenants are enforced.
Unknown/mixed routes deny access in the pilot until individually reviewed.
"""
from __future__ import annotations

import os
from contextvars import ContextVar
from typing import Any

from fastapi import HTTPException

from .commercial_modules import COMMERCIAL_MODULES
from .request_performance import request_value

# Advisory inventory classification only. Never used to authorize a request.
# Only tenant-scoped authenticated HTTP paths reaching resolve_client_id.
# Empty tuple = basic/shared infrastructure; None = not reviewed (deny).
# Mixed capabilities are ALL required, not an OR of individual permissions.
_TOP = {
    "team": (), "client-access": (),
    "customers": ("crm",), "ai-actions": ("crm",),
    "email": ("email_marketing",), "cart-recovery": ("crm",),
    "flows": ("crm",), "relationship": ("crm",),
    "google": ("google",), "fbits": ("ecommerce",), "shopify": ("ecommerce",),
    "ig": ("meta",), "campaigns": ("meta",), "ads": ("meta",),
    "comments": ("engagement",), "media": ("meta",), "months": ("meta",),
    "notes": ("meta",),
}
_CLIENT = {
    "creators": ("creators",), "benchmark": ("benchmark",),
    "radar": ("clipping",), "sales-by-origin": ("crm",),
    "whatsapp": ("whatsapp",), "meta": ("meta",), "meta-ads": ("meta",),
    "fbits": ("ecommerce",), "goals": ("planning",),
    "crm": (), "ai-settings": (),
}
_STUDIO = {
    "briefs": (), "library": (), "brand-profile": (), "knowledge": (),
    "brand-context": (), "ai-usage": (),
    "calendar": ("social_media",), "campaigns": ("social_media",),
    "matrix": ("social_media",), "agents": ("social_media",),
    "documents": ("social_media",), "approvals": ("social_media",),
    "assist": ("social_media",), "references": ("social_media",),
    "publisher": ("social_media",), "timeline": ("social_media",),
    "contacts": ("social_media",), "messages": ("social_media",),
    "chat": ("social_media",), "chat-unread": ("social_media",),
    "engagement": ("engagement",), "clipping": ("clipping",),
    "social-report": ("reports",), "monthly-report": ("reports",),
    "media": ("media",), "ads": ("media",), "google-ads": ("media",),
    "strategy": ("media",), "projects": ("planning",), "suppliers": ("planning",),
}


def route_requirement(method: str, path: str) -> tuple[str, ...] | None:
    """Candidate mapping for audit; not a security decision."""
    parts = [p for p in path.split("/") if p]
    if len(parts) < 2 or parts[0] != "api":
        return None
    head = parts[1]
    if head == "clients" and len(parts) >= 4:
        segment = parts[3]
        tail = parts[4:]
        if segment == "studio" and tail:
            # Cross-product transitions require the destination too.
            if tail[0] == "documents" and tail[-1] == "email":
                return ("social_media", "email_marketing")
            if tail[0] == "briefs" and tail[-1] == "redacao":
                return ("social_media",)
            if tail[0] == "clipping" and tail[-1] in ("calendar", "reference"):
                return ("clipping", "social_media")
            if tail[0] == "projects" and tail[-1] == "radar":
                return ("planning", "clipping")
            if tail[0] in ("brand-agent", "mugo-ia", "central", "intelligence"):
                return None  # mixed-source aggregation must be filtered first
            return _STUDIO.get(tail[0])
        if segment == "crm":
            if tail[:1] == ["conversations"]:
                return ("crm",)
            if tail[:2] == ["work", "redacao"] or "redacao-review" in tail or "social-route" in tail:
                return ("social_media",)
            if tail[:1] == ["work"] and tail[-1:] == ["email"]:
                return ("email_marketing",)
            if tail and tail[0] in ("tasks", "client-tasks", "task-notifications", "assignees", "task-board", "task-archive-settings", "work"):
                return ()
            return None
        if segment == "whatsapp" and tail[:1] == ["instagram"]:
            return ("engagement",)
        if segment == "intel":
            return None  # recommendations/digests can cross contracted sources
        return _CLIENT.get(segment)
    if head == "dashboard":
        # These endpoints are the Meta dashboard; executive aggregates are mixed.
        return ("meta",) if parts[2:] in ([], ["organic"], ["paid"], ["summary"]) else None
    if head == "channels":
        return None  # provider selection and aggregated listing need a separate review
    if head == "oauth" and len(parts) >= 3:
        return {"meta": ("meta",), "google": ("google",), "shopify": ("ecommerce",)}.get(parts[2])
    if head == "me" and parts[2:] in (["tasks"], ["notices"], ["notices", "dismiss"]):
        return ()
    if head == "relationship" and parts[2:] == ["contacts", "sync-whatsapp"]:
        return ("crm", "whatsapp")
    return _TOP.get(head)


# The matched FastAPI route, not a URL prefix or caller-supplied route name.
# Scope is populated by routing before the handler calls resolve_client_id.
REQUEST_SCOPE: ContextVar[dict | None] = ContextVar("commercial_request_scope", default=None)

# (method, registered path, handler module, handler name) -> (modules, user codes).
# Start with low-risk reads whose handlers use the canonical tenant guard.
# Shared datasets, historical generated documents, mutations and other routes
# remain pending. Adding a sibling endpoint cannot implicitly authorize it.
REVIEWED_ROUTES = {
    ("GET", "/api/team/me", "routes.team", "team_me"): ((), ()),
    ("GET", "/api/team/members", "routes.team", "team_members"): ((), ("team.view",)),
    ("GET", "/api/team/members/{user_id}/delegation", "routes.team", "team_delegation_read"): ((), ("team.view", "team.edit")),
    ("PUT", "/api/team/members/{user_id}/delegation", "routes.team", "team_delegation_save"): ((), ("team.view", "team.edit")),
    ("POST", "/api/team/members/independent", "routes.team", "team_create_independent"): ((), ("team.view", "team.edit")),
    ("GET", "/api/team/members/{user_id}/admin-permissions", "routes.team", "team_admin_permissions_read"): ((), ("team.view", "team.edit")),
    ("PUT", "/api/team/members/{user_id}/admin-permissions", "routes.team", "team_admin_permissions_save"): ((), ("team.view", "team.edit")),
    ("POST", "/api/team/members/{user_id}/local-admin", "routes.team", "team_local_admin"): ((), ("team.view", "team.edit")),
    ("POST", "/api/team/members/{user_id}/lifecycle", "routes.team", "team_member_lifecycle"): ((), ("team.view", "team.edit")),
    ("PUT", "/api/clients/{client_id}/studio/social-report/strategic/{analysis_id}/note", "routes.studio", "strategic_report_note"): (("reports",), ("social_report.view","social_report.edit")),
    ("GET", "/api/clients/{client_id}/studio/social-report/strategic/{analysis_id}/memory", "routes.studio", "strategic_memory_read"): (("reports",), ("social_report.view",)),
    ("POST", "/api/clients/{client_id}/studio/social-report/strategic/{analysis_id}/memory", "routes.studio", "strategic_memory_register"): (("reports",), ("social_report.view","social_report.edit")),
    ("GET", "/api/clients/{client_id}/studio/social-report/strategic/{analysis_id}/pdf", "routes.studio", "strategic_report_pdf"): (("reports",), ("social_report.view",)),
    ("GET", "/api/clients/{client_id}/studio/social-report/strategic/period", "routes.studio", "strategic_report_period"): (("reports",), ("social_report.view",)),
    ("POST", "/api/clients/{client_id}/studio/social-report/strategic/prepare", "routes.studio", "strategic_report_prepare"): (("reports",), ("social_report.view","social_report.generate")),
    ("GET", "/api/clients/{client_id}/studio/social-report/strategic/{analysis_id}", "routes.studio", "strategic_report_read"): (("reports",), ("social_report.view",)),
    ("POST", "/api/clients/{client_id}/studio/social-report/strategic/{analysis_id}/capture", "routes.studio", "strategic_report_capture"): (("reports",), ("social_report.view","social_report.edit")),
    ("GET", "/api/google/ga4/hourly", "routes.google", "ga4_hourly"): (("google",), ("google.view",)),
    ("GET", "/api/months", "app", "api_months"): (("meta",), ("meta.view",)),
    ("GET", "/api/dashboard", "app", "api_dashboard"): (("meta",), ("meta.view",)),
    ("GET", "/api/dashboard/organic", "app", "api_dashboard_organic"): (("meta",), ("meta.view",)),
    ("GET", "/api/dashboard/paid", "app", "api_dashboard_paid"): (("meta",), ("meta.view",)),
    ("GET", "/api/campaigns", "app", "api_campaigns"): (("meta",), ("meta.view",)),
    ("GET", "/api/ads", "app", "api_ads"): (("meta",), ("meta.view",)),
    ("GET", "/api/media", "app", "api_media"): (("meta",), ("meta.view",)),
    ("GET", "/api/media/monthly", "app", "api_media_monthly"): (("meta",), ("meta.view",)),
    ("GET", "/api/comments", "app", "api_comments"): (("engagement",), ("engagement.view",)),
    ("GET", "/api/clients/{client_id}/studio/engagement/comments", "routes.studio", "engagement_inbox"): (("engagement",), ("engagement.view",)),
    ("GET", "/api/clients/{client_id}/studio/engagement/replies", "routes.studio", "engagement_replies"): (("engagement",), ("engagement.view",)),
    # Summary embeds individual comment content; require BOTH products and rights.
    ("GET", "/api/dashboard/summary", "app", "api_dashboard_summary"): (("meta", "engagement"), ("meta.view", "engagement.view")),
    ("GET", "/api/google/ga4/report", "routes.google", "ga4_report"): (("google",), ("google.view",)),
    ("GET", "/api/google/ga4/channels", "routes.google", "ga4_channels"): (("google",), ("google.view",)),
    ("GET", "/api/google/ga4/campaigns", "routes.google", "ga4_campaigns"): (("google",), ("google.view",)),
    ("GET", "/api/google/ga4/events", "routes.google", "ga4_events"): (("google",), ("google.view",)),
    ("GET", "/api/google/ads/report", "routes.google", "google_ads_report"): (("google",), ("google.view",)),
    # Order views and the existing Shopify customers tab belong to Ecommerce.
    ("GET", "/api/fbits/dashboard", "routes.fbits", "fbits_dashboard"): (("ecommerce",), ("ecommerce.view",)),
    ("GET", "/api/fbits/orders/summary", "routes.fbits", "fbits_orders_summary"): (("ecommerce",), ("ecommerce.view",)),
    ("GET", "/api/fbits/orders", "routes.fbits", "fbits_orders"): (("ecommerce",), ("ecommerce.view",)),
    ("GET", "/api/shopify/customers", "routes.shopify", "shopify_customers"): (("ecommerce",), ("ecommerce.view",)),
    # Consolidated CRM identity/history is a separate capability. A shared
    # customers.view code granted by Email Marketing is not sufficient.
    ("GET", "/api/customers", "routes.customers", "customers_list"): (("crm",), ("customers.view",)),
    ("GET", "/api/customers/{customer_id}", "routes.customers", "customers_detail"): (("crm",), ("customers.view",)),
    # Existing editorial reads: preserve the customer-visible calendar and
    # approval-thread filters. Library and References retain Calendar access.
    ("GET", "/api/clients/{client_id}/studio/calendar", "routes.studio", "read_calendar"): (("social_media",), ("calendar.view",)),
    ("GET", "/api/clients/{client_id}/studio/library", "routes.studio", "read_library"): (("social_media",), ("calendar.view",)),
    ("GET", "/api/clients/{client_id}/studio/references", "routes.studio", "read_references"): (("social_media",), ("calendar.view",)),
    ("GET", "/api/clients/{client_id}/studio/calendar/items/{item_id}/references", "routes.studio", "read_item_references"): (("social_media",), ("calendar.view",)),
    ("GET", "/api/clients/{client_id}/studio/calendar/items/{item_id}/comments", "routes.studio", "read_item_comments"): (("social_media",), ("final_approval.view",)),
    ("GET", "/api/clients/{client_id}/studio/approvals", "routes.studio", "read_approvals"): (("social_media",), ("calendar.view",)),
    # Manual creation is independent of Briefing, other sources and paid AI.
    ("POST", "/api/clients/{client_id}/studio/documents", "routes.content_ops", "create_document"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("POST", "/api/clients/{client_id}/studio/projects/{kind}", "routes.studio", "create_project_route"): (("planning",), ("tasks.view", "tasks.edit")),
    # Persisted editorial artifacts belong to their module, regardless of creative origin.
    ("GET", "/api/clients/{client_id}/studio/documents", "routes.content_ops", "read_documents"): (("social_media",), ("social_media.view",)),
    ("GET", "/api/clients/{client_id}/studio/documents/{document_id}", "routes.content_ops", "read_document"): (("social_media",), ("social_media.view",)),
    ("PATCH", "/api/clients/{client_id}/studio/documents/{document_id}", "routes.content_ops", "update_document"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("GET", "/api/clients/{client_id}/studio/matrix", "routes.content_ops", "read_matrices"): (("social_media",), ("social_media.view",)),
    ("GET", "/api/clients/{client_id}/studio/matrix/{matrix_id}", "routes.content_ops", "read_matrix"): (("social_media",), ("social_media.view",)),
    ("POST", "/api/clients/{client_id}/studio/matrix", "routes.content_ops", "create_matrix"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("PATCH", "/api/clients/{client_id}/studio/matrix/{matrix_id}/period", "routes.content_ops", "update_matrix_period"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("DELETE", "/api/clients/{client_id}/studio/matrix/{matrix_id}", "routes.content_ops", "archive_matrix"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("PATCH", "/api/clients/{client_id}/studio/matrix/{matrix_id}/opportunities/{opportunity_id}", "routes.content_ops", "update_opportunity"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("POST", "/api/clients/{client_id}/studio/matrix/{matrix_id}/opportunities", "routes.content_ops", "add_opportunity"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("DELETE", "/api/clients/{client_id}/studio/matrix/{matrix_id}/opportunities/{opportunity_id}", "routes.content_ops", "remove_opportunity"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("POST", "/api/clients/{client_id}/studio/matrix/{matrix_id}/status", "routes.content_ops", "bulk_status"): (("social_media",), ("social_media.view", "social_media.edit")),
    ("GET", "/api/clients/{client_id}/studio/projects/{kind}", "routes.studio", "read_projects"): (("planning",), ("tasks.view",)),
    ("PATCH", "/api/clients/{client_id}/studio/projects/{kind}/{project_id}", "routes.studio", "edit_project"): (("planning",), ("tasks.view", "tasks.edit")),
    ("DELETE", "/api/clients/{client_id}/studio/projects/{kind}/{project_id}", "routes.studio", "remove_project"): (("planning",), ("tasks.view", "tasks.edit")),
    ("GET", "/api/clients/{client_id}/studio/projects/{kind}/{project_id}/versions", "routes.studio", "project_versions"): (("planning",), ("tasks.view",)),
    ("GET", "/api/clients/{client_id}/studio/projects/{kind}/{project_id}/versions/{version}", "routes.studio", "project_version"): (("planning",), ("tasks.view",)),
    ("POST", "/api/clients/{client_id}/studio/projects/{kind}/{project_id}/versions/{version}/restore", "routes.studio", "project_version_restore"): (("planning",), ("tasks.view", "tasks.edit")),
}

# Shared editorial configuration belongs to the tenant, not a purchased
# analytics module. Limit the full existing configuration to a local canonical
# administrator for now; do not grant the mixed brand_ai permission group.
LOCAL_ADMIN_CONFIGURATION_ROUTES = frozenset({
    ("GET", "/api/clients/{client_id}/studio/brand-profile", "routes.studio", "read_profile"),
    ("PUT", "/api/clients/{client_id}/studio/brand-profile", "routes.studio", "write_profile"),
    ("GET", "/api/intelligence/business-context", "routes.intelligence", "intelligence_business_context"),
    ("PUT", "/api/intelligence/business-context", "routes.intelligence", "intelligence_save_business_context"),
})
REVIEWED_ROUTES.update({key: ((), ("team.view", "team.edit")) for key in LOCAL_ADMIN_CONFIGURATION_ROUTES})


# All exact reviewed planning endpoints share a kind constraint. No prefix
# authorizes sibling routes or the separate Evento resource.
PLANNING_ROUTES = frozenset(key for key, requirement in REVIEWED_ROUTES.items()
                            if requirement[0] == ("planning",) and key[2] == "routes.studio")


def _planning_kind_is_reviewed() -> bool:
    scope = REQUEST_SCOPE.get()
    return bool(scope and (scope.get("path_params") or {}).get("kind") == "planejamento")


def matched_route_key():
    scope = REQUEST_SCOPE.get()
    if not scope:
        return None
    route = scope.get("route")
    endpoint = getattr(route, "endpoint", None)
    key = (str(scope.get("method", "")).upper(), getattr(route, "path", None),
           getattr(endpoint, "__module__", None), getattr(endpoint, "__name__", None))
    return key


def matched_requirement():
    return REVIEWED_ROUTES.get(matched_route_key())


def pilot_selected(client_id: str) -> bool:
    return client_id in {item.strip() for item in os.getenv("COMMERCIAL_ENFORCEMENT_TENANTS", "").split(",") if item.strip()}


async def contract_for(client_id: str, *, fresh: bool=False) -> dict[str, Any] | None:
    """No DB read for legacy tenants. Fresh per HTTP request for a pilot."""
    if not pilot_selected(client_id):
        return None
    key = ("commercial_access", client_id)
    cached = None if fresh else request_value(key)
    if cached is not None:
        return cached if cached["enforced"] else None
    from .tenant_commercial_config import get_configuration
    try:
        state = await get_configuration(client_id)
        if state.get("client_id") != client_id or not state.get("configured"):
            raise ValueError("commercial_configuration_missing")
        if state.get("operation_mode") == "agency_managed":
            request_value(key, {"enforced": False}, store=True)
            return None
        modules = state.get("module_keys")
        if state.get("operation_mode") != "independent" or not isinstance(modules, list) or any(m not in COMMERCIAL_MODULES for m in modules):
            raise ValueError("commercial_configuration_invalid")
        if state.get("membership_guard_enabled") is not True:
            raise ValueError("commercial_membership_guard_not_enabled")
        result = {"enforced": True, "module_keys": sorted(set(modules))}
        request_value(key, result, store=True)
        return result
    except Exception as exc:
        raise HTTPException(503, "Não foi possível verificar os módulos contratados desta empresa.") from exc


async def enforce(client_id: str, user_id: str) -> None:
    if not pilot_selected(client_id):
        return
    # Preserve linked Mugô account managers, but only active in this tenant.
    from .team_access import _member_access
    try:
        access = await _member_access(client_id, user_id, fresh=True)
    except Exception as exc:
        raise HTTPException(503, "Não foi possível verificar o acesso à empresa.") from exc
    if not access or access["status"] != "active":
        raise HTTPException(403, "Seu usuário não tem acesso ativo nesta empresa.")
    if access["role"] == "account_manager":
        return
    contract = await contract_for(client_id)
    if contract is None:
        return
    requirement = matched_requirement()
    if requirement is None or not set(requirement[0]).issubset(contract["module_keys"]):
        raise HTTPException(403, "Funcionalidade não disponível nos módulos contratados ou ainda não habilitada para esta operação.")
    if matched_route_key() in PLANNING_ROUTES and not _planning_kind_is_reviewed():
        raise HTTPException(403, "Tipo de projeto ainda não habilitado para esta operação.")
    if matched_route_key() in LOCAL_ADMIN_CONFIGURATION_ROUTES and not (
        access["role"] == "client_admin" and access.get("preset") == "administrador"
        and access.get("access_total") is True and access.get("view_all") is True
    ):
        raise HTTPException(403, "A configuração da marca exige o administrador pleno desta empresa.")
    from .commercial_delegation import project_codes
    if not set(requirement[1]).issubset(project_codes(contract["module_keys"],access["codes"])):
        raise HTTPException(403, "Seu usuário não tem permissão para esta funcionalidade.")

async def local_planning_operation_authorized(client_id: str, user_id: str) -> bool:
    """Replace the Briefing approval prerequisite only on reviewed planning operations.

    Canonical tenant and individual authorization must already have succeeded.
    Do not confer agency identity, tasks.approve, or sibling route permissions.
    """
    key = matched_route_key()
    if key not in PLANNING_ROUTES or not _planning_kind_is_reviewed():
        return False
    if not pilot_selected(client_id):
        return False
    contract = await contract_for(client_id, fresh=True)
    if contract is None:
        return False
    from .team_access import _member_access
    from .commercial_delegation import project_codes
    try:
        access = await _member_access(client_id, user_id, fresh=True)
    except Exception as exc:
        raise HTTPException(503, "Não foi possível verificar o acesso à empresa.") from exc
    if not access or access["status"] != "active" or "planning" not in contract["module_keys"]:
        raise HTTPException(403, "Acesso ao Planejamento indisponível.")
    if not set(REVIEWED_ROUTES[key][1]) <= project_codes(contract["module_keys"], access["codes"]):
        raise HTTPException(403, "Seu usuário não tem permissão para esta operação no Planejamento.")
    return True


async def local_editorial_artifact_access(client_id: str, user_id: str) -> bool:
    """Identify the independent local path after canonical route authorization.

    Used to constrain manual-only operations, never to grant access.
    """
    if not pilot_selected(client_id):
        return False
    from .member_departments import global_department_admin
    from .team_access import _member_access
    try:
        if await global_department_admin(user_id):
            return False
        access = await _member_access(client_id, user_id, fresh=True)
        if not access or access["status"] != "active":
            raise HTTPException(403, "Acesso à empresa indisponível.")
        if access["role"] == "account_manager":
            return False
        contract = await contract_for(client_id, fresh=True)
        if contract is None:
            return False
        from .commercial_delegation import project_codes
        requirement = matched_requirement()
        if (requirement is None or not set(requirement[0]) <= set(contract["module_keys"])
                or not set(requirement[1]) <= project_codes(contract["module_keys"], access["codes"])):
            raise HTTPException(403, "Acesso à operação indisponível.")
        return True
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, "Não foi possível verificar o acesso à empresa.") from exc


async def exclude_unreviewed_aggregate(client_id: str, role: str) -> bool:
    """Do not read an unreviewed mixed-source personal aggregate for a pilot."""
    if role in {"agency_admin", "platform_admin", "account_manager"}:
        return False
    if not pilot_selected(client_id):
        return False
    # Unavailable configuration must not turn into exposure.
    try:
        return await contract_for(client_id) is not None
    except HTTPException:
        return True
