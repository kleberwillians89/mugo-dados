import os
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from services import platform_ai  # noqa: E402
from services import ai_runtime  # noqa: E402
from services.studio_calendar import StudioError  # noqa: E402


def _rows(enabled):
    return [{"value": {"enabled": enabled}, "updated_at": "2026-12-01T12:00:00+00:00", "updated_by": "u1"}]


class SwitchStatusTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        platform_ai.reset_cache()

    def tearDown(self):
        platform_ai.reset_cache()

    async def test_enabled_by_default_when_setting_cannot_be_read(self):
        with patch("services.ig_supabase.sb_select", AsyncMock(side_effect=RuntimeError("tabela ausente"))):
            self.assertTrue(await platform_ai.enabled())

    async def test_reads_disabled_and_caches(self):
        select = AsyncMock(return_value=_rows(False))
        with patch("services.ig_supabase.sb_select", select):
            self.assertFalse(await platform_ai.enabled())
            self.assertFalse(await platform_ai.enabled())
        self.assertEqual(select.await_count, 1)

    async def test_switching_clears_cache(self):
        with patch("services.ig_supabase.sb_select", AsyncMock(side_effect=[_rows(True), _rows(False)])), \
                patch("services.ig_supabase.sb_upsert", AsyncMock()) as upsert:
            self.assertTrue(await platform_ai.enabled())
            out = await platform_ai.set_enabled(False, user_id="u1")
        self.assertFalse(out["enabled"])
        row = upsert.await_args.args[1][0]
        self.assertEqual((row["key"], row["value"]), ("ai", {"enabled": False}))


class RuntimeGateTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        platform_ai.reset_cache()

    def tearDown(self):
        platform_ai.reset_cache()

    async def test_resolve_refuses_when_disabled(self):
        with patch("services.ig_supabase.sb_select", AsyncMock(return_value=_rows(False))):
            with self.assertRaises(ai_runtime.AiRuntimeError) as ctx:
                await ai_runtime.resolve("roove")
        self.assertEqual(ctx.exception.code, "AI_DISABLED")
        self.assertIsInstance(ctx.exception, StudioError)  # quem já trata erro de estúdio segue tratando

    async def test_resolve_unchanged_when_enabled(self):
        with patch.object(platform_ai, "enabled", AsyncMock(return_value=True)), \
                patch.object(ai_runtime, "_row", AsyncMock(return_value=None)), \
                patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-key-123456789"}):
            runtime = await ai_runtime.resolve("roove")
        self.assertEqual(runtime.api_key, "sk-test-key-123456789")

    async def test_whatsapp_claude_refuses_when_disabled(self):
        from services import whatsapp_ai
        with patch.object(platform_ai, "enabled", AsyncMock(return_value=False)):
            with self.assertRaises(whatsapp_ai.WhatsAppAiError) as ctx:
                await whatsapp_ai._claude("sk-ant-x", model="m", system="s", prompt="p", schema={})
        self.assertEqual(ctx.exception.code, "AI_DISABLED")


class MiddlewareTests(unittest.TestCase):
    def _app(self):
        from app import _AiSwitchMiddleware
        app = FastAPI()

        @app.get("/fail")
        async def fail():
            raise platform_ai.disabled_error()

        @app.get("/generic")
        async def generic():
            try:
                raise platform_ai.disabled_error()
            except StudioError:
                raise HTTPException(status_code=502, detail="Não foi possível concluir agora.")

        @app.get("/manual")
        async def manual():
            platform_ai.mark_hit()
            return {"ok": True}

        @app.get("/other")
        async def other():
            raise HTTPException(status_code=404, detail="nada")

        app.add_middleware(_AiSwitchMiddleware)
        return TestClient(app, raise_server_exceptions=False)

    def test_generic_route_error_becomes_ai_disabled_message(self):
        client = self._app()
        r = client.get("/generic")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["detail"]["code"], "AI_DISABLED")

    def test_success_without_ai_passes_untouched(self):
        r = self._app().get("/manual")
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True}))

    def test_unrelated_errors_untouched(self):
        r = self._app().get("/other")
        self.assertEqual((r.status_code, r.json()["detail"]), (404, "nada"))


class BlankDraftTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_campaign_is_blank_when_ai_disabled(self):
        from services import meta_ad_publisher as pub
        created = {"id": "d1", "client_id": "roove", "status": "rascunho", "payload": {}, "meta_ids": {}}
        with patch.object(platform_ai, "enabled", AsyncMock(return_value=False)), \
                patch("services.studio_calendar.load_profile", AsyncMock(return_value={"profile": {}})), \
                patch.object(pub, "sb_select", AsyncMock(return_value=[{"website": "https://roove.com.br"}])), \
                patch("services.brand_health.audience_voice", AsyncMock(return_value="")), \
                patch("services.brand_knowledge.knowledge_for_prompt", AsyncMock(return_value="")), \
                patch("services.studio_llm.llm_json", AsyncMock(side_effect=AssertionError("não pode chamar IA"))), \
                patch.object(pub, "sb_insert", AsyncMock(return_value=created)) as insert, \
                patch.object(pub, "_view", lambda row: dict(row)):
            view = await pub.generate_draft("roove", user_id="u1", month="2026-12", campaign={"campaign": "Nova campanha"},
                                            objective="trafego", days_left=7)
        self.assertIn("IA está desligada", view["manual_reason"])
        payload = insert.await_args.args[1]["payload"]
        self.assertEqual(payload["name"], "Nova campanha")

    async def test_new_campaign_survives_ai_failure(self):
        from services import meta_ad_publisher as pub
        created = {"id": "d2", "client_id": "roove", "status": "rascunho", "payload": {}, "meta_ids": {}}
        with patch.object(platform_ai, "enabled", AsyncMock(return_value=True)), \
                patch("services.studio_engines.throttle", lambda cid: None), \
                patch("services.studio_calendar.load_profile", AsyncMock(return_value={"profile": {}})), \
                patch.object(pub, "sb_select", AsyncMock(return_value=[])), \
                patch("services.brand_health.audience_voice", AsyncMock(return_value="")), \
                patch("services.brand_knowledge.knowledge_for_prompt", AsyncMock(return_value="")), \
                patch("services.studio_llm.llm_json", AsyncMock(side_effect=StudioError("AI_PROVIDER_QUOTA"))), \
                patch.object(pub, "sb_insert", AsyncMock(return_value=created)), \
                patch.object(pub, "_view", lambda row: dict(row)):
            view = await pub.generate_draft("roove", user_id="u1", month="2026-12", campaign={"campaign": "Nova campanha"},
                                            objective="trafego", days_left=7)
        self.assertIn("não respondeu", view["manual_reason"])


if __name__ == "__main__":
    unittest.main()
