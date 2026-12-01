"""IA ligada ou desligada, ela nunca impede de criar: sem IA, campanhas do estúdio nascem em branco para escrever à mão."""
import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import platform_ai
from services import studio_campaigns as camp
from services.ai_runtime import AiRuntimeError
from services.studio_calendar import StudioError


class IsAiFailureTests(unittest.TestCase):
    def test_ai_errors_fall_back_business_errors_do_not(self):
        self.assertTrue(platform_ai.is_ai_failure(StudioError("AI_PROVIDER_QUOTA")))
        self.assertTrue(platform_ai.is_ai_failure(StudioError("AI_RATE_LIMIT")))
        self.assertTrue(platform_ai.is_ai_failure(platform_ai.disabled_error()))
        self.assertTrue(platform_ai.is_ai_failure(AiRuntimeError("AI_KEY_MISSING", "sem chave")))
        self.assertTrue(platform_ai.is_ai_failure(TimeoutError()))
        self.assertFalse(platform_ai.is_ai_failure(StudioError("BRIEFING_REQUIRED")))
        self.assertFalse(platform_ai.is_ai_failure(ValueError("bug")))

    def test_reason_uses_switch_message_when_switched_off(self):
        self.assertEqual(platform_ai.manual_reason(platform_ai.disabled_error(platform_ai.CLIENT_DISABLED_MESSAGE)),
                         platform_ai.CLIENT_DISABLED_MESSAGE)
        self.assertEqual(platform_ai.manual_reason(StudioError("AI_DISABLED")), platform_ai.DISABLED_MESSAGE)
        self.assertEqual(platform_ai.manual_reason(StudioError("AI_PROVIDER_TIMEOUT")), platform_ai.MANUAL_MESSAGE)


class CampaignWithoutAiTests(unittest.IsolatedAsyncioTestCase):
    BRIEF = {"name": "Natal Ruah", "objective": "Vender kits", "channels": ["post", "meta_ads", "email"]}

    async def test_campaign_is_created_with_blank_pieces(self):
        insert = AsyncMock(side_effect=lambda table, row: {**row, "id": "c1"})
        with patch.object(camp, "throttle", side_effect=StudioError("AI_PROVIDER_QUOTA")), \
             patch.object(camp, "sb_insert", insert), redirect_stdout(io.StringIO()):
            out = await camp.generate("ruah", self.BRIEF, user_id="u1")
        package = out["package"]
        self.assertTrue(package["manual"])
        self.assertEqual(set(package["pieces"]), {"post", "meta_ads", "email"})
        self.assertEqual(package["pieces"]["post"]["content"], {"legenda": "", "cta": "", "ideia_visual": ""})
        self.assertEqual(out["name"], "Natal Ruah")

    async def test_empty_pieces_are_not_shared_between_campaigns(self):
        insert = AsyncMock(side_effect=lambda table, row: {**row, "id": "c1"})
        with patch.object(camp, "throttle", side_effect=StudioError("AI_DISABLED")), \
             patch.object(camp, "sb_insert", insert), redirect_stdout(io.StringIO()):
            out = await camp.generate("ruah", self.BRIEF, user_id="u1")
        out["package"]["pieces"]["meta_ads"]["content"][0]["titulo"] = "mexido"
        self.assertEqual(camp.EMPTY_PIECES["meta_ads"][0]["titulo"], "")

    async def test_missing_briefing_still_raises(self):
        with self.assertRaises(StudioError) as ctx:
            await camp.generate("ruah", {"name": "", "objective": ""}, user_id="u1")
        self.assertEqual(ctx.exception.code, "BRIEFING_REQUIRED")


if __name__ == "__main__":
    unittest.main()
