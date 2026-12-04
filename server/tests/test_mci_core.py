import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from services.mci_core import AuthorizedSnapshot, preview

NOW = datetime(2026, 12, 4, 15, tzinfo=timezone.utc)


def source(key="paid_media", commercial="available", observed="observed", view=True, edit=False):
    return {"source": key, "commercial": {"state": commercial},
            "permissions": {"view": view, "module_edit": edit},
            "capabilities": {"consult": {"state": "available"},
                             "recommend": {"state": "candidate" if observed == "observed" else "unknown"}},
            "data": {"availability": observed}}


def notice(kind="custo_subindo", key="custo_subindo:c1", tenant="tenant-a", seen=NOW, level=1):
    return {"client_id": tenant, "kind": kind, "key": key, "last_seen_at": seen.isoformat(),
            "resolved_at": None, "level": level, "message": "PRIVATE RAW DATA",
            "data": {"secret": "private"}, "actions": [{"kind": "remind"}]}


def snapshot(rows=None, sources=None, routes=None):
    return AuthorizedSnapshot("tenant-a", "user-a",
        {"client_id": "tenant-a", "contract_version": 1, "sources": [source(), source("brand_context", "not_catalogued")] if sources is None else sources},
        [notice()] if rows is None else rows, frozenset(["media"] if routes is None else routes), NOW, "brand-v1")


class MciCoreTests(unittest.TestCase):
    def test_read_only_recommendation_without_edit_permission(self):
        result = preview(snapshot(), now=NOW)
        item = result["items"][0]
        self.assertEqual(item["kind"], "recommendation")
        self.assertEqual(item["execution"], "not_authorized")
        self.assertEqual(item["action"], {"type": "review", "route": "media", "requires_authorization": True})
        self.assertIsNone(item["proposal"])
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("remind", str(result))
        self.assertEqual(item["context_version"], "brand-v1")

    def test_optional_sources_not_required(self):
        pending = notice("aprovacao_parada", "aprovacao_parada:cliente")
        out = preview(snapshot([pending], [source("calendar_work_history", "not_catalogued")], ["final_approval"]), now=NOW)
        self.assertEqual(out["items"][0]["kind"], "pending")
        self.assertEqual(preview(snapshot(sources=[]), now=NOW)["total"], 0)

    def test_unknown_no_data_or_disabled_never_becomes_opportunity(self):
        for entry in (source(observed="unknown"), source(observed="not_observed"),
                      source(commercial="unknown"), source(commercial="not_in_plan"), source(view=False)):
            self.assertEqual(preview(snapshot(sources=[entry]), now=NOW)["total"], 0)

    def test_real_alert_can_exist_without_metrics(self):
        row = notice("conta_sem_saldo", "conta_sem_saldo:status")
        self.assertEqual(preview(snapshot([row], [source(observed="unknown")]), now=NOW)["items"][0]["kind"], "alert")

    def test_integration_requires_explicit_provider_and_route(self):
        row = notice("integracao_caida", "integracao_caida:shopify")
        ctx = snapshot([row], [source("ecommerce", observed="unknown")], ["integrations"])
        self.assertEqual(preview(ctx, now=NOW)["total"], 1)
        self.assertEqual(preview(replace(ctx, allowed_routes=frozenset()), now=NOW)["total"], 0)
        self.assertEqual(preview(replace(ctx, notices=[notice("integracao_caida", "integracao_caida:unknown")]), now=NOW)["total"], 0)

    def test_reject_cross_tenant_inventory_and_filter_cross_tenant_notices(self):
        ctx = snapshot([notice(tenant="tenant-b")])
        self.assertEqual(preview(ctx, now=NOW)["total"], 0)
        with self.assertRaises(ValueError):
            preview(replace(ctx, inventory={**ctx.inventory, "client_id": "tenant-b"}), now=NOW)

    def test_expiry_resolution_future_and_unavailable_scope(self):
        rows = [notice(seen=NOW-timedelta(hours=2)), notice(seen=NOW+timedelta(seconds=1)),
                {**notice(), "resolved_at": NOW.isoformat()}]
        self.assertEqual(preview(snapshot(rows), now=NOW)["total"], 0)
        expired = replace(snapshot(), inventory_checked_at=NOW-timedelta(hours=3))
        self.assertEqual(preview(expired, now=NOW)["status"], "unavailable")
        self.assertIsNone(preview(expired, now=NOW)["total"])

    def test_stable_identity_dedup_and_version_on_context_change(self):
        ctx = snapshot([notice(), notice(), notice(level=2)])
        out = preview(ctx, now=NOW)
        self.assertEqual(out["total"], 1)
        self.assertEqual(out["items"][0]["severity"], 2)
        self.assertEqual(out, preview(ctx, now=NOW+timedelta(minutes=1)))
        changed = preview(replace(ctx, context_version="brand-v2"), now=NOW)["items"][0]
        self.assertEqual(changed["id"], out["items"][0]["id"])
        self.assertNotEqual(changed["version"], out["items"][0]["version"])

    def test_dismissal_is_user_tenant_scoped_and_resurfaces_on_worse_level(self):
        ctx = snapshot()
        dismissal = {"client_id": "tenant-a", "user_id": "user-a", "notice_key": "custo_subindo:c1", "level": 1}
        self.assertEqual(preview(replace(ctx, dismissals=[dismissal]), now=NOW)["total"], 0)
        self.assertEqual(preview(replace(ctx, dismissals=[{**dismissal, "user_id": "other"}]), now=NOW)["total"], 1)
        self.assertEqual(preview(replace(ctx, dismissals=[{**dismissal, "client_id": "tenant-b"}]), now=NOW)["total"], 1)
        self.assertEqual(preview(replace(ctx, dismissals=[dismissal], notices=[notice(level=2)]), now=NOW)["total"], 1)

    def test_prioritize_critical_and_limit_deterministically(self):
        rows = [notice(key=f"custo_subindo:c{i}") for i in range(5)] + [notice("conta_sem_saldo", "conta_sem_saldo:status")]
        ctx = snapshot(rows)
        result = preview(ctx, now=NOW)
        self.assertEqual(result["total"], 6)
        self.assertEqual(len(result["items"]), 3)
        self.assertTrue(result["items"][0]["critical"])
        self.assertEqual(result, preview(replace(ctx, notices=list(reversed(rows))), now=NOW))

    def test_unknown_kind_no_route_no_access(self):
        self.assertEqual(preview(snapshot([notice("unknown", "unknown:c")]), now=NOW)["total"], 0)
        self.assertEqual(preview(snapshot(routes=[]), now=NOW)["total"], 0)

    def test_malformed_or_duplicate_inventory_rejected(self):
        ctx = snapshot(sources=[source(), source()])
        with self.assertRaises(ValueError):
            preview(ctx, now=NOW)
        with self.assertRaises(ValueError):
            preview(snapshot(), now=NOW, limit=0)

    def test_new_observation_same_facts_retains_version_and_changed_facts_invalidate(self):
        original = preview(snapshot(), now=NOW)["items"][0]
        later = NOW+timedelta(minutes=30)
        refreshed = preview(snapshot([notice(seen=later)]), now=later)["items"][0]
        self.assertEqual(original["version"], refreshed["version"])
        self.assertNotEqual(original["expires_at"], refreshed["expires_at"])
        changed = preview(snapshot([{**notice(), "data": {"cost": 100}}]), now=NOW)["items"][0]
        self.assertNotEqual(original["version"], changed["version"])

    def test_context_reference_not_disclosed_without_source_access(self):
        result = preview(snapshot(sources=[source()]), now=NOW)["items"][0]
        self.assertIsNone(result["context_version"])
