"""Código de erro fora da tabela da rota não vira mais "falha do servidor" (502) por padrão."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services.error_status import fallback, status_for

SERVER = Path(__file__).resolve().parents[1]


def all_codes():
    codes = set()
    for path in SERVER.rglob("*.py"):
        if "tests" in path.parts:
            continue
        codes.update(re.findall(r'StudioError\(\s*"([A-Z0-9_]+)"', path.read_text()))
    return codes


class StatusForTests(unittest.TestCase):
    def test_examples(self):
        cases = {
            "AD_DRAFT_NOT_FOUND": 404, "CONVERSATION_NOT_FOUND": 404,
            "FORBIDDEN": 403, "AD_PERMISSION_MISSING": 403,
            "CLIPPING_COOLDOWN": 429, "AD_META_RATE_LIMITED": 429, "INTEL_LIMIT": 429, "EMAIL_OFFER_OVER_LIMIT": 429,
            "CRM_TEMPLATES_NOT_CONFIGURED": 503, "AI_DISABLED": 503, "INTEL_UNAVAILABLE": 503, "CRM_UNREACHABLE": 503,
            "AD_DRAFT_LOCKED": 409, "AD_PUBLICATION_IN_PROGRESS": 409, "AD_ALREADY_PUBLISHED": 409, "AD_ACCOUNT_CHANGED": 409,
            "BRIEFING_REQUIRED": 422, "AD_OBJECTIVE_INVALID": 422, "BRIEFING_TOO_LONG": 422, "EMPTY_MESSAGE": 422,
            "AD_PAGE_MISSING": 422, "BRIEF_NO_TERMS": 422, "GOOGLE_ADS_REJECTED": 422,
            # falha real continua 502
            "AD_SAVE_FAILED": 502, "CRM_FAILED": 502, "AI_PROVIDER_TIMEOUT": 502, "AD_PUBLICATION_UNCERTAIN": 502,
        }
        for code, status in cases.items():
            with self.subTest(code=code):
                self.assertEqual(status_for(code), status)

    def test_fallback_keeps_route_message_for_real_failures(self):
        self.assertEqual(fallback("AD_SAVE_FAILED", (502, "Não foi possível salvar.")), (502, "Não foi possível salvar."))
        self.assertEqual(fallback("AD_DRAFT_NOT_FOUND", (502, "Não foi possível salvar."))[0], 404)

    def test_user_errors_are_never_server_errors(self):
        codes = all_codes()
        self.assertGreater(len(codes), 200)
        user_error = re.compile(r"NOT_FOUND|INVALID|REQUIRED|TOO_LONG|COOLDOWN|FORBIDDEN|EMPTY|ALREADY_|LOCKED|NOTHING")
        wrong = sorted(c for c in codes if user_error.search(c) and status_for(c) >= 500 and "OUTPUT" not in c)
        self.assertEqual(wrong, [])
        server = [c for c in codes if status_for(c) >= 500]
        self.assertLess(len(server), len(codes) // 3)  # hoje: falhas reais e indisponibilidades


class RouteWiringTests(unittest.TestCase):
    def test_studio_route_uses_inferred_status(self):
        from routes import studio
        from services.studio_calendar import StudioError
        self.assertEqual(studio._http(StudioError("BRIEF_NOT_FOUND")).status_code, 404)
        self.assertEqual(studio._http(StudioError("BRIEFING_DATE_INVALID")).status_code, 422)
        self.assertEqual(studio._http(StudioError("SOMETHING_FAILED")).status_code, 502)
        known = next(iter(studio.ERRORS))
        self.assertEqual(studio._http(StudioError(known)).status_code, studio.ERRORS[known][0])


if __name__ == "__main__":
    unittest.main()
