import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import migration_ledger_check as m


class StructuralCheckTests(unittest.TestCase):
    def test_collects_tables_columns_and_functions(self):
        items = m.objects()
        kinds = {kind for _, kind, _, _ in items}
        self.assertEqual(kinds, {"table", "column", "function"})
        names = {(kind, obj) for _, kind, obj, _ in items}
        self.assertIn(("table", "client_goals"), names)
        self.assertIn(("function", "refresh_dashboard_read_model"), names)

    def test_query_is_read_only(self):
        sql = m.query(m.objects()).lower()
        for word in ("insert ", "update ", "delete ", "drop ", "alter ", "truncate ", "grant "):
            self.assertNotIn(word, sql)
        self.assertNotIn("create ", sql.replace("created", ""))


if __name__ == "__main__":
    unittest.main()
