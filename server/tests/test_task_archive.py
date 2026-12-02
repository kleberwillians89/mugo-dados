"""Contrato do arquivo, paginação antes da exibição e população completa dos indicadores."""
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import UUID
from fastapi import HTTPException
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import task_archive as archive, studio_tasks as tasks, studio_central
from services.studio_calendar import StudioError
from routes import crm

UID = "11111111-1111-4111-8111-111111111111"
TID = "22222222-2222-4222-8222-222222222222"


class ArchiveTests(unittest.IsolatedAsyncioTestCase):
    async def test_server_filters_precede_limit_with_scoped_stable_order(self):
        select = AsyncMock(return_value=[{"id": str(i), "title": "A", "status": "completed", "is_archived": True} for i in range(3)])
        with patch.object(archive, "sb_select", select), patch.object(tasks, "add_requirement_progress", AsyncMock()):
            out = await archive.page("tenant-a", client_view=True, only_user=UID, archive=True,
                offset=50, limit=2, query='oferta, (x) "y"', department="Design", assignee="Ana", status="completed",
                start="2026-11-01", end="2026-11-30")
        kw = select.await_args.kwargs
        self.assertEqual((kw["limit"], kw["offset"]), (3, 50))
        self.assertTrue(kw["order"].endswith(",id.asc"))
        self.assertEqual(kw["filters"]["client_id"], "eq.tenant-a")
        self.assertEqual(kw["filters"]["visible_to_client"], "is.true")
        self.assertEqual(kw["filters"]["is_archived"], "is.true")
        self.assertEqual(kw["filters"]["category"], "eq.Design")
        self.assertIn(f"created_by.eq.{UID}", kw["filters"]["and"])
        self.assertIn("due_date.gte.2026-11-01", kw["filters"]["and"])
        self.assertIn('title.ilike."%oferta, (x) \\"y\\"%"', kw["filters"]["and"])
        self.assertEqual(len(out["tasks"]), 2)
        self.assertTrue(out["has_more"])

    async def test_links_are_independent_of_page_and_filters_and_reconciled_before_read(self):
        links = [{"id": str(i), "calendar_item_id": f"post-{i}", "status": "completed"} for i in range(200)]
        last = {"id": "last", "calendar_item_id": "post-last", "status": "changes", "archive_reopened_at": None}
        events = []
        async def select(table, **kw):
            if table == "studio_tasks":
                self.assertEqual(kw["filters"]["client_id"], "eq.tenant-a")
                self.assertEqual(kw["filters"]["visible_to_client"], "is.true")
                self.assertIn(UID, kw["filters"]["or"])
                self.assertNotIn("category", kw["filters"])
                return links if kw["offset"] == 0 else [last]
            events.append("page")
            return [{"id": "other", "title": "Other", "status": "pending", "is_archived": False}]
        async def reconcile(client, rows):
            self.assertEqual(client, "tenant-a")
            self.assertEqual(rows[-1], last)
            events.append("reconcile")
            return rows
        with patch.object(archive, "sb_select", side_effect=select), patch.object(tasks, "reconcile_calendar_tasks", side_effect=reconcile), patch.object(tasks, "add_requirement_progress", AsyncMock()):
            out = await archive.page("tenant-a", client_view=True, only_user=UID, offset=50, department="Design")
        self.assertEqual(events, ["reconcile", "page"])
        self.assertEqual(len(out["linked_calendar_item_ids"]), 201)
        self.assertIn("post-last", out["linked_calendar_item_ids"])
        self.assertEqual([t["id"] for t in out["tasks"]], ["other"])

    async def test_overdue_uses_dashboard_open_statuses_before_pagination(self):
        with patch.object(archive, "sb_select", AsyncMock(return_value=[])) as select:
            await archive.page("tenant-a", client_view=True, only_user=UID, offset=50, overdue=True)
        kw = select.await_args.kwargs
        self.assertEqual(kw["offset"], 50)
        self.assertEqual(kw["filters"]["visible_to_client"], "is.true")
        self.assertIn("status.in.(" + ",".join(tasks.OPEN_STATUSES) + ")", kw["filters"]["and"])
        self.assertIn("due_date.lt." + archive.datetime.now(archive.ZoneInfo("America/Sao_Paulo")).date().isoformat(), kw["filters"]["and"])
        self.assertIn(UID, kw["filters"]["and"])

    async def test_client_status_mapping_does_not_reveal_internal_stage(self):
        with patch.object(archive, "sb_select", AsyncMock(return_value=[])) as select:
            await archive.page("a", client_view=True, only_user=None, status="in_progress")
        self.assertEqual(select.await_args.kwargs["filters"]["status"], "in.(in_progress,internal_review)")

    async def test_date_and_status_validation(self):
        for kwargs, code in (({"start": "bad"}, "DUE_DATE_INVALID"), ({"status": "bad"}, "STATUS_INVALID")):
            with patch.object(archive, "sb_select", AsyncMock()) as select:
                with self.assertRaises(StudioError) as err:
                    await archive.page("a", client_view=False, only_user=None, **kwargs)
                self.assertEqual(err.exception.code, code)
                select.assert_not_awaited()

    async def test_manual_archive_authorizes_owned_row_before_rpc(self):
        with patch.object(tasks, "_owned", AsyncMock(side_effect=StudioError("TASK_NOT_FOUND"))), patch.object(archive, "sb_rpc", AsyncMock()) as rpc:
            with self.assertRaises(StudioError):
                await archive.archive("a", TID, user_id=UID, client_view=False, only_user=UID)
        rpc.assert_not_awaited()

    async def test_pending_review_and_race_are_conflicts(self):
        for code in ("REVIEW_PENDING", "STAGE_INVALID"):
            with patch.object(tasks, "_owned", AsyncMock(return_value={"id": TID})), patch.object(archive, "sb_rpc", AsyncMock(side_effect=RuntimeError(code))):
                with self.assertRaises(StudioError) as err:
                    await archive.archive("a", TID, user_id=UID, client_view=False, only_user=None)
            self.assertEqual(err.exception.code, code)

    async def test_setting_only_changes_one_tenant_and_validates_options(self):
        with patch.object(archive, "sb_update", AsyncMock()) as update:
            for days in (7, 15, 30, 0):
                self.assertEqual(await archive.save_settings("a", days), {"days": days})
            self.assertEqual(update.await_args.kwargs, {"patch": {"task_archive_days": 0}, "filters": {"id": "eq.a"}})
            with self.assertRaises(StudioError):
                await archive.save_settings("a", 8)
            self.assertEqual(update.await_count, 4)

    async def test_route_requires_manager_and_own_task_scope(self):
        with patch.object(crm, "require_client_role", AsyncMock(side_effect=HTTPException(403))), patch.object(archive, "archive", AsyncMock()) as action:
            with self.assertRaises(HTTPException):
                await crm.task_archive_manual("a", UUID(TID), "Bearer fake")
            action.assert_not_awaited()
        with patch.object(crm, "require_client_role", AsyncMock(return_value="a")), patch.object(crm, "_task_scope", AsyncMock(return_value={"only_user": UID})), patch.object(archive, "save_settings", AsyncMock()) as save:
            with self.assertRaises(HTTPException) as err:
                await crm.task_archive_settings_save("a", crm.ArchiveSettings(days=15), "Bearer fake")
            self.assertEqual(err.exception.status_code, 403)
            save.assert_not_awaited()

    async def test_indicators_read_beyond_first_page_before_selecting_upcoming(self):
        old = [{"id": str(i), "client_id": "a", "title": "Atrasada", "status": "pending", "due_date": "2000-01-01"} for i in range(200)]
        new = {"id": TID, "client_id": "a", "title": "Nova entrega", "status": "in_progress", "due_date": "2099-01-01"}
        with patch.object(tasks, "_rows", AsyncMock(side_effect=[old, [new]])) as rows, patch.object(tasks, "add_requirement_progress", AsyncMock()):
            out = await studio_central._tasks("a", agency=True)
        self.assertEqual((out["open"], out["progress"], out["approval"], out["late"]), (201, 201, 0, 200))
        self.assertEqual(out["next"][0]["title"], "Nova entrega")
        self.assertEqual(rows.await_args.kwargs["offset"], 200)

    async def test_dashboard_and_board_share_member_visibility(self):
        with patch.object(tasks, "list_tasks", AsyncMock(return_value={"available": True, "tasks": []})) as listing:
            await studio_central._tasks("a", agency=False, task_scope={"client_view": False, "only_user": UID})
        listing.assert_awaited_once_with("a", client_view=False, only_user=UID)

    def test_reopened_linked_task_survives_old_calendar_decision(self):
        row = {"id": TID, "calendar_item_id": "post", "status": "in_progress", "archive_reopened_at": "2026-12-02T10:00:00Z"}
        old_post = {"post": {"status": "aprovado", "updated_at": "2026-12-01T10:00:00Z"}}
        self.assertEqual(tasks.stale_calendar_tasks([row], old_post), {})
        old_post["post"]["updated_at"] = "2026-12-03T10:00:00Z"
        self.assertEqual(tasks.stale_calendar_tasks([row], old_post), {TID: "completed"})
