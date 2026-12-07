"""Conta de anúncios Meta: a sincronização e o painel usam a mesma regra."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
class AdAccountRuleTests(unittest.TestCase):
    def test_sync_and_dashboard_use_the_same_rule(self):
        from services import ads_meta, ads_sync, dashboard_paid
        self.assertIs(ads_sync._ad_account_variants, ads_meta.ad_account_variants)
        self.assertIs(dashboard_paid._ad_account_variants, ads_meta.ad_account_variants)
        self.assertEqual(ads_meta.ad_account_variants(" act_123 "), ["act_123", "123"])
        self.assertEqual(ads_meta.ad_account_variants("123"), ["123", "act_123"])
        self.assertEqual(ads_meta.ad_account_variants(None), [])


if __name__ == "__main__":
    unittest.main()
