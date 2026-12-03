import unittest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from services import order_flows as flows


class OrderFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_shopify_paid_and_tracking_require_real_events(self):
        now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        order = {"shop_domain": "shop.myshopify.com", "shopify_order_id": "123", "email": "buyer@example.com",
                 "financial_status": "paid", "raw_payload": {"fulfillments": [
                     {"status": "success", "id": 55, "tracking_url": "https://example.com/rastreio",
                      "updated_at": "2026-12-03T11:00:00Z"},
                     {"status": "success", "id": 56, "tracking_url": "javascript:alert(1)",
                      "updated_at": "2026-12-03T11:00:00Z"}]}}
        paid = {"shop_domain": order["shop_domain"], "payload_json": {"id": 123}, "received_at": "2026-12-03T10:00:00Z"}
        settings = [{"kind": k, "delay_days": 0, "updated_at": "2026-12-03T09:00:00Z"} for k in ("compra_paga", "rastreio")]
        with patch.object(flows, "_paged", AsyncMock(side_effect=[([order, {**order, "cancelled_at": paid["received_at"]}], False), ([paid], False)])):
            result = await flows.candidates("ruah", "shopify", [{"email": order["email"]}], settings, now)
        self.assertEqual(len(result["compra_paga"]), 1)
        self.assertEqual(len(result["rastreio"]), 1)
        self.assertEqual(result["rastreio"][0][0]["link_rastreio"], "https://example.com/rastreio")

    async def test_wake_requires_paid_order(self):
        now = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)
        order = {"order_id": "789", "customer_id": "1", "approved_at": "2026-12-03T10:00:00Z", "is_valid": True}
        settings = [{"kind": "compra_paga", "delay_days": 0, "updated_at": "2026-12-03T09:00:00Z"}]
        with patch.object(flows, "_paged", AsyncMock(side_effect=[
            ([order, {**order, "order_id": "790", "is_valid": False}], False),
            ([{"fbits_customer_id": "1", "email": "buyer@example.com"}], False),
        ])):
            result = await flows.candidates("wake", "fbits", [{"email": "buyer@example.com"}], settings, now)
        self.assertEqual(len(result["compra_paga"]), 1)
        self.assertEqual(result["compra_paga"][0][0]["pedido"], "789")

    def test_wake_tracking_uses_actual_delivery_date(self):
        rows = [{"rastreamentos": [{"rastreamento": "AB1", "urlRastreamento": "https://example.com/r/AB1",
                                  "dataEnviado": "2026-12-01", "dataEstimadaEntrega": "2026-12-03"}]}]
        self.assertEqual(list(flows.wake_shipments(rows)), [("AB1", "https://example.com/r/AB1", "2026-12-01", None)])

    async def test_review_waits_three_days_after_confirmed_delivery(self):
        now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
        row = {"shop_domain": "example.myshopify.com", "shopify_order_id": "24", "email": "buyer@example.com",
               "financial_status": "paid", "fulfillment_status": "fulfilled",
               "raw_payload": {"fulfillments": [{"id": 5, "status": "success", "tracking_url": "https://example.com/ship"}]}}
        config = [{"kind": "avaliacao_entrega", "delay_days": 3, "updated_at": "2026-12-01T12:00:00Z"}]
        contact = {"email": row["email"], "last_order_at": "2026-12-07T12:00:00Z"}

        async def due(happened_at):
            delivery = {"shop_domain": row["shop_domain"], "payload_json": {
                "status": "delivered", "fulfillment_id": 5, "happened_at": happened_at}}
            with patch.object(flows, "_paged", AsyncMock(side_effect=[([row], False), ([delivery], False)])):
                return (await flows.candidates("ruah", "shopify", [contact], config, now))["avaliacao_entrega"]

        self.assertEqual(await due(None), [])
        self.assertEqual(await due("2026-12-06T12:00:00Z"), [])
        result = await due("2026-12-05T12:00:00Z")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0][0]["pedido"], "24")
        self.assertEqual(result, await due("2026-12-05T12:00:00Z"))
