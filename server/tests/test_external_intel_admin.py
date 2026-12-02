"""Painel do super admin da inteligência externa (PR 6), sem banco."""
import json
import os
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

from services.external_intel import admin

PROVIDERS = [
    {"provider": "serpapi", "enabled": True, "unit": "search", "monthly_limit_units": None, "reported_limit": 250,
     "reported_remaining": 240, "safety_reserve_pct": 20, "cycle_anchor_day": 1, "min_interval_ms": 0},
    {"provider": "apify", "enabled": True, "unit": "usd_cent", "monthly_limit_units": None, "reported_limit": None,
     "safety_reserve_pct": 20, "cycle_anchor_day": 1, "allowed_client_ids": ["mugo"]},
    {"provider": "brave", "enabled": False, "unit": "request", "monthly_limit_units": 1000, "safety_reserve_pct": 20,
     "cycle_anchor_day": 15},
]
LEDGER = [
    {"provider": "serpapi", "client_id": "roove", "status": "committed", "units_used": 4, "units_reserved": 4, "cycle_start": "2026-12-01"},
    {"provider": "serpapi", "client_id": "roove", "status": "reserved", "units_reserved": 1, "cycle_start": "2026-12-01"},
    {"provider": "serpapi", "client_id": "ruah", "status": "released", "units_used": 0, "units_reserved": 1, "cycle_start": "2026-12-01"},
    {"provider": "serpapi", "client_id": None, "status": "committed", "units_used": 2, "units_reserved": 2, "cycle_start": "2026-12-01"},
    {"provider": "serpapi", "client_id": "roove", "status": "committed", "units_used": 9, "units_reserved": 9, "cycle_start": "2026-11-01"},
]
NAMES = {"roove": "Roove", "ruah": "Ruah Parfums", "mugo": "Mugô"}


class SummaryTests(unittest.TestCase):
    def test_cycle_and_renewal(self):
        self.assertEqual(admin.cycle_start(1, date(2026, 12, 2)), date(2026, 12, 1))
        self.assertEqual(admin.cycle_start(15, date(2026, 12, 2)), date(2026, 11, 15))
        self.assertEqual(admin.cycle_start(15, date(2026, 1, 2)), date(2025, 12, 15))
        self.assertEqual(admin.next_renewal(1, date(2026, 12, 2)), date(2027, 1, 1))

    def test_provider_view_and_company_usage(self):
        data = admin.summarize(PROVIDERS, LEDGER, {"ruah": {"enabled": False}}, NAMES, active_tenants=2, today=date(2026, 12, 2))
        serp = next(p for p in data["providers"] if p["provider"] == "serpapi")
        self.assertEqual((serp["limit"], serp["usable"], serp["used"], serp["available"]), (250, 200, 7, 193))
        self.assertEqual(serp["limit_source"], "informada pelo fornecedor")
        self.assertEqual(serp["fair_share_per_company"], 100)
        self.assertEqual(serp["renews_at"], "2027-01-01")
        apify = next(p for p in data["providers"] if p["provider"] == "apify")
        self.assertEqual(apify["blocked_reason"], "franquia desconhecida")
        self.assertEqual(apify["allowed_client_ids"], ["mugo"])
        brave = next(p for p in data["providers"] if p["provider"] == "brave")
        self.assertEqual(brave["blocked_reason"], "desligado")
        roove = next(c for c in data["companies"] if c["client_id"] == "roove")
        self.assertEqual((roove["total"], roove["units"]["serpapi"], roove["plan"]), (5, 5, "gratuito"))  # ciclo passado fora
        ruah = next(c for c in data["companies"] if c["client_id"] == "ruah")
        self.assertFalse(ruah["enabled"])
        self.assertEqual(ruah["total"], 0)  # reserva devolvida não conta
        self.assertEqual(data["shared"]["total"], 2)

    def test_no_secret_in_summary(self):
        with patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-SEGREDO"}):
            data = admin.summarize([{"provider": "tavily", "enabled": True, "monthly_limit_units": 10}], [], {}, NAMES, 3)
        self.assertNotIn("tvly-SEGREDO", json.dumps(data))
        self.assertTrue(data["providers"][0]["key_configured"])


class InputTests(unittest.TestCase):
    def test_reserve_never_below_20(self):
        with self.assertRaises(admin.AdminInputError):
            admin.clean_provider_patch({"safety_reserve_pct": 10})
        self.assertEqual(admin.clean_provider_patch({"safety_reserve_pct": 30})["safety_reserve_pct"], 30)

    def test_unknown_fields_and_limits_rejected(self):
        with self.assertRaises(admin.AdminInputError):
            admin.clean_provider_patch({"reported_remaining": 999999})
        with self.assertRaises(admin.AdminInputError):
            admin.clean_limits({"clipping_runs_per_week": 2, "hack": 1})
        self.assertEqual(admin.clean_limits({"clipping_runs_per_week": "3", "references_per_week": None}), {"clipping_runs_per_week": 3})

    def test_plan_needs_every_limit(self):
        async def run():
            with patch("services.ig_supabase.sb_upsert", new=AsyncMock()):
                with self.assertRaises(admin.AdminInputError):
                    await admin.update_plan("pro", {"clipping_runs_per_week": 5})
                return await admin.update_plan("pro", {k: 10 for k in admin.LIMIT_KEYS})
        import asyncio
        self.assertEqual(asyncio.run(run())["limits"]["clipping_runs_per_week"], 10)


class RouteAuthTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_platform_admin(self):
        from fastapi import HTTPException
        from routes import intel_admin
        denied = AsyncMock(side_effect=HTTPException(status_code=403, detail="no"))
        with patch.object(intel_admin, "require_platform_admin", new=denied):
            with self.assertRaises(HTTPException):
                await intel_admin.intel_overview(authorization="Bearer x")
        self.assertEqual(denied.await_args.kwargs["allow_agency_admin"], False)

    async def test_tenant_toggle_and_cap_clear(self):
        from routes import intel_admin
        upsert = AsyncMock()
        with patch.object(intel_admin, "require_platform_admin", new=AsyncMock(return_value="u1")), \
                patch("services.ig_supabase.sb_upsert", new=upsert):
            await intel_admin.intel_update_tenant("ruah", intel_admin.TenantPatch(enabled=False, clear_monthly_unit_cap=True),
                                                  authorization="Bearer x")
        row = upsert.await_args.args[1][0]
        self.assertEqual((row["client_id"], row["enabled"], row["monthly_unit_cap"]), ("ruah", False, None))


if __name__ == "__main__":
    unittest.main()
