import unittest
from unittest.mock import AsyncMock, patch

from services import studio_brand_brain as profile
from services import business_brain as business


class OnboardingTests(unittest.IsolatedAsyncioTestCase):
    async def test_profile_uses_memory_and_preserves_manual_and_operations(self):
        current = profile.normalize_profile({
            "tone_of_voice": "Manual", "posts_per_week": 5,
            "formats_enabled": ["reels"], "editorial_platforms": ["instagram"],
            "restrictions": "Nunca prometer desconto",
        })
        model = AsyncMock(return_value={
            "tone_of_voice": "Substituição indevida", "personality": "Acolhedora",
            "visual_identity": "Azul e branco", "restrictions": "Apagar restrições",
            "posts_per_week": 12, "pillars": [{"name": "Produto", "weight": 100, "description": "Produtos"}],
            "notes": [],
        })
        with patch("services.brand_knowledge.knowledge_for_prompt", AsyncMock(return_value="Brand book: identidade azul e branca")), \
             patch.object(profile, "load_profile", AsyncMock(return_value={"profile": current})), \
             patch.object(profile, "llm_json", model), \
             patch.object(profile, "gather_sources", AsyncMock(side_effect=AssertionError("sem histórico"))):
            result = await profile.suggest_from_knowledge("tenant-a")
        self.assertIn("Brand book: identidade azul e branca", model.await_args.kwargs["prompt"])
        self.assertEqual(model.await_args.kwargs["client_id"], "tenant-a")
        self.assertEqual(result["profile"]["personality"], "Acolhedora")
        self.assertEqual(result["profile"]["tone_of_voice"], "Manual")
        self.assertEqual(result["profile"]["posts_per_week"], 5)
        self.assertEqual(result["profile"]["restrictions"], current["restrictions"])
        self.assertEqual(result["profile"]["editorial_platforms"], ["instagram"])

    async def test_profile_empty_memory_does_not_call_ai(self):
        with patch("services.brand_knowledge.knowledge_for_prompt", AsyncMock(return_value="")), \
             patch.object(profile, "llm_json", AsyncMock()) as model:
            with self.assertRaises(profile.StudioError) as exc:
                await profile.suggest_from_knowledge("tenant-a")
        self.assertEqual(exc.exception.code, "BRAND_KNOWLEDGE_EMPTY")
        model.assert_not_awaited()

    async def test_business_uses_memory_without_external_integrations(self):
        model = AsyncMock(return_value={"segment": "Não substituir", "positioning": "Design brasileiro", "fontes": ["brand book"]})
        with patch("services.brand_knowledge.knowledge_for_prompt", AsyncMock(return_value="Brand book: design brasileiro")), \
             patch("services.studio_calendar.load_profile", AsyncMock(return_value={"profile": {}})), \
             patch.object(business, "load_business_context", AsyncMock(return_value={"context": {"segment": "Moda"}})), \
             patch.object(business, "_company_name", AsyncMock(return_value="Empresa")), \
             patch.object(business, "build_content_intelligence", AsyncMock(side_effect=AssertionError("sem integrações"))), \
             patch.object(business, "llm_json", model):
            result = await business.suggest_business("tenant-a", from_knowledge=True)
        self.assertEqual(result["suggestion"], {"positioning": "Design brasileiro"})
        self.assertIn("Brand book: design brasileiro", model.await_args.kwargs["prompt"])
        self.assertEqual(model.await_args.kwargs["client_id"], "tenant-a")
