import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from routes import sales_origin
from services import sales_by_origin
from services.ai_sales_attribution import classify_ai_origin, compare_ai_origins


class AiAttributionTest(unittest.TestCase):
    def test_referral_utm_and_order_metadata_have_distinct_evidence(self):
        cases = [
            ({"referrer_domain": "chatgpt.com"}, "chatgpt", "undetermined", "estimated"),
            ({"utm_source": "perplexity.ai", "utm_medium": "organic", "attribution_source": "utm"},
             "perplexity", "organic", "estimated"),
            ({"utm_source": "chatgpt", "utm_medium": "cpc", "attribution_source": "utm"},
             "chatgpt", "paid", "estimated"),
            ({"origin_detail": "ChatGPT", "attribution_source": "platform"}, "chatgpt", "undetermined", "verified"),
            ({"origin_detail": "Claude", "attribution_source": "declared"}, "claude", "undetermined", "declared"),
            ({"referrer_domain": "chatgpt.com.example"}, None, "undetermined", "unidentified"),
            ({"utm_source": "claude", "referrer_domain": "chatgpt.com"}, None, "undetermined", "unidentified"),
            ({"referrer_domain": "chatgpt.com", "attribution_source": "click_id"},
             None, "undetermined", "unidentified"),
        ]
        for order, platform, traffic, evidence in cases:
            with self.subTest(order=order):
                self.assertEqual(classify_ai_origin(order, commerce_provider="shopify")[:3], (platform, traffic, evidence))
        self.assertEqual(classify_ai_origin({"origin_detail": "ChatGPT", "attribution_source": "platform"},
                                            commerce_provider="fbits")[2], "estimated")

    def test_comparison_groups_without_exposing_ids_or_modifying_orders(self):
        order = {"id": "unique", "origin_channel": "referral", "referrer_domain": "chatgpt.com"}
        result = compare_ai_origins([order, order, {}], "id", commerce_provider="shopify")
        self.assertEqual((result["unique_orders"], result["duplicates_ignored"], result["missing_identity_excluded"]), (1, 1, 1))
        self.assertEqual(result["groups"][0]["current_channel"], "referral")
        self.assertEqual(result["groups"][0]["orders"], 1)
        self.assertNotIn("platform", order)
        self.assertNotIn("id", result["groups"][0])


class AiAttributionReadTest(unittest.IsolatedAsyncioTestCase):
    async def test_uses_existing_orders_and_exact_ga4_order_link_without_writes(self):
        orders = [{"shopify_order_id": "42", "origin_channel": "unknown", "value": 49}]
        ga4 = {"42": {"source": "chatgpt.com", "medium": "referral"}}
        with (patch.object(sales_by_origin, "resolve_commerce_provider", AsyncMock(return_value={"provider": "shopify"})),
              patch.object(sales_by_origin, "_shopify_orders", AsyncMock(return_value=(orders, False))),
              patch.object(sales_by_origin, "_ga4_transactions", AsyncMock(return_value=ga4)),
              patch.object(sales_by_origin, "sb_update", AsyncMock()) as writes):
            output = await sales_by_origin.build_sales_by_origin("tenant-a", start="2026-01-01", end="2026-01-02", compare_ai=True)
        self.assertEqual(output["ai_origin_comparison"]["groups"][0]["reason"], "ga4_transaction_attribution")
        writes.assert_not_awaited()

    async def test_denies_other_tenant_before_loading_orders(self):
        with (patch.object(sales_origin, "require_client_read", AsyncMock(side_effect=HTTPException(403))),
              patch.object(sales_origin, "build_sales_by_origin", AsyncMock()) as load):
            with self.assertRaises(HTTPException) as error:
                await sales_origin.read_ai_origin_comparison("other-tenant", date(2026, 1, 1), date(2026, 1, 2), "Bearer fixture")
        self.assertEqual(error.exception.status_code, 403)
        load.assert_not_awaited()
