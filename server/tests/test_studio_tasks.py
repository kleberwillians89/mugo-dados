"""Tarefas no Mugoverso: formato do quadro, visão do cliente, validação e escopo por empresa."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import unittest
from unittest.mock import AsyncMock, patch

from services import studio_tasks as st
from services.studio_calendar import StudioError

ROW = {"id": "t1", "client_id": "roove", "title": "Fotos do lançamento", "notes": "interno", "status": "pending", "priority": "high",
       "due_date": "2026-11-20", "due_time": "14:30:00", "category": "Conteúdo", "assignee_name": "Julia",
       "visible_to_client": True, "updated_at": "x"}


class ViewTests(unittest.TestCase):
    def test_same_shape_as_crm_board(self):
        v = st.task_view(ROW)
        self.assertEqual((v["due_time"], v["assignee"]["name"], v["tags"]), ("14:30", "Julia", []))
        self.assertIsNone(st.task_view({**ROW, "assignee_name": None})["assignee"])

    def test_validation(self):
        with self.assertRaises(StudioError):
            st._clean({"title": "  "}, partial=False)
        with self.assertRaises(StudioError):
            st._clean({"title": "x", "status": "feito"}, partial=False)
        self.assertIsNotNone(st._clean({"status": "completed"}, partial=True)["completed_at"])
        self.assertEqual(st._clean({"due_date": "2026-11-20T10:00"}, partial=True)["due_date"], "2026-11-20")


class ScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_progress_only_for_tasks_visible_to_active_tenant(self):
        rpc = AsyncMock(return_value=[{"task_id": "t1", "total": 2, "completed": 1}, {"task_id": "other", "total": 8, "completed": 8}])
        with patch.object(st, "_rows", AsyncMock(return_value=[ROW])), patch.object(st, "sb_rpc", rpc):
            out = await st.list_tasks("roove", status="pending", only_user="user-a")
        self.assertEqual(rpc.await_args.args[1], {"p_client_id": "roove", "p_task_ids": ["t1"]})
        self.assertEqual(out["tasks"][0]["deliverable_progress"], {"total": 2, "completed": 1})

    async def test_progress_unavailable_is_not_fabricated(self):
        with patch.object(st, "_rows", AsyncMock(return_value=[ROW])), patch.object(st, "sb_rpc", AsyncMock(side_effect=RuntimeError("unavailable"))):
            out = await st.list_tasks("roove", status="pending")
        self.assertNotIn("deliverable_progress", out["tasks"][0])

    async def test_internal_review_list_is_scoped_by_tenant_and_status(self):
        select = AsyncMock(return_value=[{**ROW, "status": "internal_review"}])
        with patch.object(st, "sb_select", select):
            out = await st.list_tasks("roove", status="internal_review")
        self.assertEqual(select.await_args.kwargs["filters"], {"client_id": "eq.roove", "status": "eq.internal_review"})
        self.assertEqual(out["tasks"][0]["status"], "internal_review")

    async def test_client_list_filters_visible_and_hides_internal_fields(self):
        select = AsyncMock(return_value=[ROW])
        with patch.object(st, "sb_select", select):
            out = await st.list_client_tasks("roove")
        self.assertEqual(select.await_args_list[0].kwargs["filters"]["visible_to_client"], "is.true")
        self.assertNotIn("notes", out["tasks"][0])
        self.assertNotIn("assignee", out["tasks"][0])

    async def test_missing_table_is_reported_not_crashed(self):
        with patch.object(st, "sb_select", AsyncMock(side_effect=RuntimeError("relation does not exist"))):
            self.assertEqual(await st.list_tasks("roove"), {"available": False, "reason": "migration_pending"})

    async def test_client_creates_visible_and_cannot_touch_internal(self):
        insert = AsyncMock(return_value={**ROW, "visible_to_client": True})
        with patch.object(st, "sb_insert", insert):
            await st.create_task("roove", {"title": "Aprovar arte", "visible_to_client": False}, user_id="u1", client_view=True)
        self.assertTrue(insert.await_args.args[1]["visible_to_client"])
        with patch.object(st, "sb_select", AsyncMock(return_value=[{**ROW, "visible_to_client": False}])):
            with self.assertRaises(StudioError) as raised:
                await st.update_task("roove", "t1", {"status": "completed"}, client_view=True)
        self.assertEqual(raised.exception.code, "TASK_NOT_FOUND")

    async def test_origin_key_recovers_concurrent_brief_task_creation(self):
        insert = AsyncMock(side_effect=RuntimeError("duplicate key"))
        select = AsyncMock(return_value=[ROW])
        with patch.object(st, "sb_insert", insert), patch.object(st, "sb_select", select):
            out = await st.create_task(
                "roove", {"title": "Aprovar arte"}, user_id="u1", client_view=False,
                origin_key="brief:b1:role:designer:assignee:u1",
            )
        self.assertEqual(out["id"], "t1")
        self.assertEqual(select.await_args.kwargs["filters"]["origin_key"],
                         "eq.brief:b1:role:designer:assignee:u1")

    async def test_update_is_scoped_to_company(self):
        update = AsyncMock(return_value=[ROW])
        with patch.object(st, "sb_select", AsyncMock(return_value=[ROW])), patch.object(st, "sb_update", update):
            await st.update_task("roove", "t1", {"title": "Novo título"}, client_view=False)
        self.assertEqual(update.await_args.kwargs["filters"], {"client_id": "eq.roove", "id": "eq.t1"})

    async def test_cancel_preserves_task_and_approval_history(self):
        rpc = AsyncMock(return_value={**ROW, "status": "cancelled"})
        with patch.object(st, "_owned", AsyncMock(return_value=ROW)), patch.object(st, "sb_rpc", rpc):
            out = await st.delete_task("roove", "t1", user_id="u1", actor_name="Danilo", is_agency=True,
                                       client_view=False)
        self.assertEqual(out["status"], "cancelled")
        self.assertEqual(rpc.await_args.args[1]["p_expected_status"], "pending")
        self.assertEqual(rpc.await_args.args[1]["p_target"], "cancelled")

    async def test_generic_patch_cannot_bypass_transition_machine(self):
        with patch.object(st, "_owned", AsyncMock(return_value=ROW)):
            with self.assertRaises(StudioError) as raised:
                await st.update_task("roove", "t1", {"status": "completed"}, client_view=False)
        self.assertEqual(raised.exception.code, "STATUS_TRANSITION_REQUIRED")

    async def test_manual_transition_records_history_and_reopen(self):
        rpc = AsyncMock(return_value={**ROW, "status": "in_progress"})
        with patch.object(st, "_owned", AsyncMock(return_value={**ROW, "status": "completed"})), \
             patch.object(st, "sb_rpc", rpc):
            out = await st.transition_task("roove", "t1", "in_progress", user_id="u1", actor_name="Danilo",
                                           is_agency=True, client_view=False)
        self.assertEqual(out["status"], "in_progress")
        self.assertEqual(rpc.await_args.args[1]["p_target"], "in_progress")
        self.assertEqual(rpc.await_args.args[1]["p_expected_status"], "completed")

    async def test_transition_failure_is_not_reported_as_success(self):
        with patch.object(st, "_owned", AsyncMock(return_value=ROW)), \
             patch.object(st, "sb_rpc", AsyncMock(side_effect=RuntimeError("storage unavailable"))):
            with self.assertRaisesRegex(RuntimeError, "storage unavailable"):
                await st.transition_task("roove", "t1", "in_progress", user_id="u1", actor_name="A", is_agency=True, client_view=False)

    async def test_completion_guard_returns_actionable_conflict(self):
        with patch.object(st, "_owned", AsyncMock(return_value={**ROW, "status": "in_progress"})), \
             patch.object(st, "sb_rpc", AsyncMock(side_effect=RuntimeError("TASK_DELIVERABLES_INCOMPLETE"))):
            with self.assertRaises(StudioError) as raised:
                await st.transition_task("roove", "t1", "completed", user_id="u1", actor_name="A", is_agency=True, client_view=False)
        self.assertEqual(raised.exception.code, "TASK_DELIVERABLES_INCOMPLETE")

    async def test_manual_transition_cannot_enter_approval_stage(self):
        with patch.object(st, "_owned", AsyncMock(return_value=ROW)):
            with self.assertRaises(StudioError) as raised:
                await st.transition_task("roove", "t1", "internal_review", user_id="u1", actor_name="Danilo",
                                         is_agency=True, client_view=False)
        self.assertEqual(raised.exception.code, "STAGE_INVALID")


if __name__ == "__main__":
    unittest.main()
