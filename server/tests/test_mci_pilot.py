import json
from datetime import datetime, timezone
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import Response
from routes.me import me_mci_preview
from services import mci_pilot as p
from services import mci_context_projection as projection
from services import source_capabilities as capabilities

USER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
CONFIG = [{"user_id": USER, "client_id": "a", "scopes": ["brand_context", "calendar_work_history", "paid_media"]}]


class PilotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        env = patch.dict("os.environ", {p.PILOT_ENV: json.dumps(CONFIG)})
        env.start()
        self.addCleanup(env.stop)
        self.role = "agency_admin"
        self.status = "active"
        self.overrides = []
        self.company_status = "active"
        self.reads = []
        self.modules = ["media"]
        self.now = datetime.now(timezone.utc).isoformat()

    async def read(self, table, **kw):
        self.reads.append((table, kw))
        common = {"client_id": "a", "updated_at": self.now}
        if table == "client_memberships":
            return [{"client_id": "a", "user_id": USER, "role": self.role, "status": self.status}]
        if table == "clients":
            return [{"id": "a", "status": self.company_status}]
        if table == "client_member_permissions":
            return self.overrides
        if table == p.BUSINESS_TABLE:
            return [{**common, "commercial_context": "private editorial text"}]
        if table == p.PROFILE_TABLE:
            return [{**common, "profile": {"tone_of_voice": "direto"}}]
        if table == p.KNOWLEDGE:
            return [{**common, "knowledge": "private memory", "manual_validated": True}]
        if table == p.NOTICES:
            return [{"client_id": "a", "key": "custo_subindo:private-record", "kind": "custo_subindo",
                     "level": 2, "last_seen_at": self.now, "resolved_at": None, "client_visible": False,
                     "data": {"contact": "private contact"}}]
        if table == p.DISMISSALS:
            return []
        if table == "campaign_daily_stats":
            return [{"client_id": "a", "stat_date": self.now[:10]}]
        return []

    async def run_preview(self, client="a", identity=None):
        auth = AsyncMock(return_value={"id": USER} if identity is None else identity)
        commercial = AsyncMock(return_value={"client_id": "a", "commercial_modules": self.modules})
        with (patch.object(p, "get_user_from_bearer", auth),
              patch.object(p, "sb_select", self.read),
              patch.object(p, "resolve_tenant_modules", commercial),
              patch.object(projection, "sb_select", self.read),
              patch.object(capabilities, "sb_select", self.read),
              patch.object(p, "media_observations", AsyncMock(return_value=[]))):
            result = await p.internal_preview(client, "Bearer test")
        return result, auth

    async def test_success_read_only_projection_and_exact_filters(self):
        result, auth = await self.run_preview()
        self.assertTrue(result["enabled"])
        self.assertEqual(auth.await_count, 2)
        self.assertEqual(result["client_id"], "a")
        self.assertTrue(result["context_available"])
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["items"][0]["route"], "media")
        self.assertNotIn("private", str(result))
        self.assertNotIn("context_version", str(result))
        for table, kw in self.reads:
            expected = {"id": "eq.a"} if table == "clients" else {"client_id": "eq.a"}
            self.assertTrue(expected.items() <= kw["filters"].items())
            if table in {"client_memberships", "client_member_permissions", p.DISMISSALS}:
                self.assertEqual(kw["filters"]["user_id"], f"eq.{USER}")

    async def test_disabled_default_and_bad_config_never_authenticate(self):
        for value in ("", "bad", json.dumps(CONFIG + CONFIG), json.dumps([{**CONFIG[0], "scopes": ["*"]}])):
            with patch.dict("os.environ", {p.PILOT_ENV: value}):
                result, auth = await self.run_preview()
            self.assertEqual(result, {"enabled": False})
            self.assertEqual(self.reads, [])
            if not value:
                auth.assert_not_awaited()

    async def test_unlisted_user_tenant_or_missing_session_never_read(self):
        for client, identity in (("b", {"id": USER}), ("a", {"id": OTHER}), ("a", {}), ("a,or", {"id": USER})):
            result, _ = await self.run_preview(client, identity)
            self.assertEqual(result, {"enabled": False})
        self.assertEqual(self.reads, [])

    async def test_inactive_and_client_roles_denied_even_when_listed(self):
        for role, status in (("agency_admin", "inactive"), ("client_admin", "active"), ("viewer", "active")):
            self.role, self.status = role, status
            self.reads.clear()
            result, _ = await self.run_preview()
            self.assertEqual(result, {"enabled": False})
            self.assertTrue(all(t in {"client_memberships","clients","client_member_permissions"} for t, _ in self.reads))

    async def test_denied_scope_and_uncontracted_module_not_read(self):
        self.overrides = [{"client_id": "a", "user_id": USER, "permission_code": "brand_ai.view", "granted": False}]
        self.modules = []
        result, _ = await self.run_preview()
        self.assertTrue(result["enabled"])
        self.assertFalse(result["context_available"])
        self.assertEqual(result["items"], [])
        self.assertFalse(any(t in {p.BUSINESS_TABLE,p.KNOWLEDGE,p.PROFILE_TABLE,"campaign_daily_stats"} for t, _ in self.reads))

    async def test_revocation_while_reading_discards_result(self):
        original = self.read
        async def revoke(table, **kw):
            if table == p.NOTICES:
                self.status = "inactive"
            return await original(table, **kw)
        self.read = revoke
        result, _ = await self.run_preview()
        self.assertEqual(result, {"enabled": False})

    async def test_mismatched_monitor_row_not_returned(self):
        original = self.read
        async def cross_tenant(table, **kw):
            rows = await original(table, **kw)
            if table == p.NOTICES:
                rows[0]["client_id"] = "b"
            return rows
        self.read = cross_tenant
        result, _ = await self.run_preview()
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["total"])
        self.assertEqual(result["items"], [])

    async def test_endpoint_never_cache(self):
        response = Response()
        with patch.object(p, "internal_preview", AsyncMock(return_value={"enabled": False})):
            result = await me_mci_preview(response, "a", "Bearer test")
        self.assertEqual(result, {"enabled": False})
        self.assertIn("no-store", response.headers["cache-control"])
        self.assertEqual(response.headers["vary"], "Authorization")


    async def test_specialist_context_is_pilot_scoped_minimized_and_rechecked(self):
        from services import business_context
        with (patch.object(p, "get_user_from_bearer", AsyncMock(return_value={"id":USER})),
              patch.object(p, "_fresh_scopes", AsyncMock(return_value=frozenset({"brand_context","paid_media"}))),
              patch.object(business_context,"load_business_context",AsyncMock(return_value={"context":{
                  "commercial_context":"WhatsApp principal","goals":"Crescer","audience":"email@example.test",
                  "product_description":"senha secreta","brand_memory":"private"}})) as load):
            result=await p.specialist_editorial_context("a","Bearer test")
            self.assertEqual(result,{"commercial_context":"WhatsApp principal","goals":"Crescer"})
            self.assertIsNone(await p.specialist_editorial_context("b","Bearer test"))
            self.assertEqual(load.await_count,1)
        with (patch.object(p,"get_user_from_bearer",AsyncMock(return_value={"id":USER})),
              patch.object(p,"_fresh_scopes",AsyncMock(side_effect=[frozenset({"brand_context","paid_media"}),frozenset()])),
              patch.object(business_context,"load_business_context",AsyncMock(return_value={"context":{"goals":"Crescer"}}))):
            self.assertIsNone(await p.specialist_editorial_context("a","Bearer test"))
