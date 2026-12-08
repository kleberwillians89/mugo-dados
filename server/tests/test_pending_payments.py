import unittest
from datetime import datetime, timezone, timedelta

from services.pending_payments import shopify_pix_due


class PendingPaymentTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)
        self.activated = self.now - timedelta(days=1)
        self.order = {"financial_status": "pending", "raw_payload": {
            "created_at": (self.now - timedelta(minutes=30)).isoformat(),
            "payment_gateway_names": ["PIX"]}}

    def due(self):
        return shopify_pix_due(self.order, self.now, activated_at=self.activated)

    def test_due(self):
        self.assertTrue(self.due())

    def test_paid_or_cancelled(self):
        for status in ("paid", "refunded", "authorized"):
            self.order["financial_status"] = status
            self.assertFalse(self.due())
        self.order["financial_status"] = "pending"
        self.order["cancelled_at"] = self.now.isoformat()
        self.assertFalse(self.due())

    def test_unknown_gateway(self):
        self.order["raw_payload"]["payment_gateway_names"] = ["credit card"]
        self.assertFalse(self.due())

    def test_before_delay(self):
        self.order["raw_payload"]["created_at"] = (self.now - timedelta(minutes=29)).isoformat()
        self.assertFalse(self.due())

    def test_no_backfill(self):
        self.activated = self.now
        self.assertFalse(self.due())

    def test_stale(self):
        self.order["raw_payload"]["created_at"] = (self.now - timedelta(hours=2)).isoformat()
        self.assertFalse(self.due())

    def test_missing_timestamp(self):
        del self.order["raw_payload"]["created_at"]
        self.assertFalse(self.due())
