"""Sentry: liga só com SENTRY_DSN, não envia erro esperado (4xx) e não leva dado pessoal."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import error_monitoring as em


class Http4xx(Exception):
    status_code = 404


class ErrorMonitoringTests(unittest.TestCase):
    def test_without_dsn_nothing_starts(self):
        with patch.dict(os.environ, {"SENTRY_DSN": ""}):
            self.assertFalse(em.init_error_monitoring("api"))

    def test_expected_client_errors_are_dropped(self):
        self.assertIsNone(em.before_send({"message": "x"}, {"exc_info": (Http4xx, Http4xx(), None)}))

    def test_finance_events_are_never_exported(self):
        for event in (
            {"request": {"url": "https://example.test/api/organizations/demo/finance?month=2026-12-01"}, "extra": {"fixture": "confidential"}},
            {"transaction": "/api/organizations/{organization_id}/finance", "exception": {"values": [{"value": "confidential"}]}},
        ):
            self.assertIsNone(em.before_send(event))

    def test_personal_data_and_secrets_are_removed(self):
        event = {
            "user": {"email": "ana@loja.com"},
            "request": {"url": "/api/clients/x", "data": {"cpf": "1"}, "cookies": {"a": "b"}, "query_string": "token=abc",
                        "headers": {"Authorization": "Bearer abc", "User-Agent": "Chrome"}},
            "message": "falhou para ana@loja.com no +55 11 98765-4321 com token=segredo123",
        }
        out = em.before_send(event, {"exc_info": (RuntimeError, RuntimeError("x"), None)})
        self.assertNotIn("user", out)
        self.assertNotIn("data", out["request"])
        self.assertNotIn("cookies", out["request"])
        self.assertNotIn("query_string", out["request"])
        self.assertEqual(out["request"]["headers"], {"User-Agent": "Chrome"})
        self.assertNotIn("ana@loja.com", out["message"])
        self.assertNotIn("98765", out["message"])
        self.assertNotIn("segredo123", out["message"])


if __name__ == "__main__":
    unittest.main()
