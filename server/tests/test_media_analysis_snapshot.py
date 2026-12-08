import unittest
from unittest.mock import AsyncMock, patch

from server.services import media_analysis_snapshot as snapshots


class MediaAnalysisSnapshotTests(unittest.IsolatedAsyncioTestCase):
    async def test_latest_is_tenant_scoped(self):
        with patch.object(snapshots, "sb_select", new_callable=AsyncMock) as select:
            select.return_value = []
            self.assertIsNone(await snapshots.latest("tenant-a"))
            select.assert_awaited_once_with(
                "media_analysis_snapshots",
                filters={"client_id": "eq.tenant-a"},
                order="created_at.desc,id.desc",
                limit=1,
            )

    async def test_save_requires_confirmation(self):
        with patch.object(snapshots, "sb_insert", new_callable=AsyncMock) as insert:
            insert.return_value = None
            with self.assertRaises(RuntimeError):
                await snapshots.save("tenant-a", {"resumo": "test"})
            insert.assert_awaited_once_with(
                "media_analysis_snapshots",
                {"client_id": "tenant-a", "report": {"resumo": "test"}},
            )

    async def test_save_rejects_wrong_tenant(self):
        with patch.object(snapshots, "sb_insert", new_callable=AsyncMock) as insert:
            insert.return_value = {"id": "snapshot", "client_id": "tenant-b"}
            with self.assertRaises(RuntimeError):
                await snapshots.save("tenant-a", {})
