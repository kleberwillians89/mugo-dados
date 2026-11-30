from pathlib import Path
import unittest

from routes.google_ads_drafts import Input as GoogleInput
from routes.meta_ads_publish import GenerateInput as MetaInput
from routes.whatsapp import BulkCampaignDraftIn

ROOT = Path(__file__).resolve().parents[2]
MIGRATION = ROOT / "supabase/migrations/20270131000500_000171_task_deliverable_completion.sql"


class ModuleContractTests(unittest.TestCase):
    def test_creation_contracts_accept_optional_task_without_requiring_it(self):
        self.assertIsNone(MetaInput().task_id)
        self.assertIsNone(GoogleInput(payload={}).task_id)
        whatsapp = BulkCampaignDraftIn(name="Campanha", template_name="convite_vip")
        self.assertIsNone(whatsapp.task_id)
        self.assertEqual((MetaInput().deliverable, GoogleInput(payload={}).deliverable, whatsapp.deliverable),
                         ("Campanha Meta Ads", "Campanha Google Ads", "Campanha de WhatsApp"))

    def test_completion_is_per_link_and_service_role_only(self):
        sql = MIGRATION.read_text().lower()
        self.assertIn("alter table public.task_work_links", sql)
        self.assertIn("where id = p_link_id and client_id = p_client_id and task_id = p_task_id", sql)
        self.assertIn("revoke all on function", sql)
        self.assertNotIn("update public.studio_tasks", sql)


if __name__ == "__main__":
    unittest.main()
