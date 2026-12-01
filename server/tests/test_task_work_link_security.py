"""O vínculo explícito exige autorização de Redação além do acesso à tarefa."""
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID
from datetime import datetime, timezone

from fastapi import HTTPException

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from routes import task_work  # noqa: E402


class WorkLinkSecurityTests(unittest.IsolatedAsyncioTestCase):
    async def test_review_decision_requires_team_scope_before_rpc(self):
        task = UUID("11111111-1111-4111-8111-111111111111")
        version = UUID("22222222-2222-4222-8222-222222222222")
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {"team": False}))), \
             patch.object(task_work, "require_client_role", AsyncMock()), \
             patch("services.ig_supabase.sb_rpc", new_callable=AsyncMock) as rpc:
            with self.assertRaises(HTTPException) as raised:
                await task_work.decide_redacao_review("tenant-a", task, version, task_work.RedacaoReviewDecision(decision="approved"), "Bearer fake")
        self.assertEqual(raised.exception.status_code, 403)
        rpc.assert_not_awaited()

    async def test_review_queue_requires_team_scope_before_read(self):
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {"team": False}))), \
             patch.object(task_work, "require_client_role", AsyncMock()), \
             patch("services.ig_supabase.sb_select", new_callable=AsyncMock) as select:
            with self.assertRaises(HTTPException) as raised:
                await task_work.list_redacao_reviews("tenant-a", "Bearer fake")
        self.assertEqual(raised.exception.status_code, 403)
        select.assert_not_awaited()

    async def test_review_targets_skip_tasks_not_authorized_to_user(self):
        from services.studio_calendar import StudioError
        doc = UUID("33333333-3333-4333-8333-333333333333")
        select = AsyncMock(return_value=[{"id": "link-a", "task_id": "task-private"}])
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {"team": True}))), \
             patch.object(task_work, "require_client_role", AsyncMock(return_value="tenant-a")), \
             patch.object(task_work.task_context, "authorized_task", AsyncMock(side_effect=StudioError("TASK_NOT_FOUND"))), \
             patch("services.ig_supabase.sb_select", select):
            out = await task_work.redacao_review_targets("tenant-a", doc, "Bearer fake")
        self.assertEqual(out, {"targets": []})
        self.assertEqual(select.await_count, 1)
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"], "eq.tenant-a")

    async def test_review_submission_checks_scope_before_privileged_rpc(self):
        body = task_work.RedacaoReviewSubmission(requirement_id=UUID("11111111-1111-4111-8111-111111111111"),
            link_id=UUID("22222222-2222-4222-8222-222222222222"), document_id=UUID("33333333-3333-4333-8333-333333333333"),
            version_id=UUID("44444444-4444-4444-8444-444444444444"), document_updated_at=datetime.now(timezone.utc))
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {"team": False, "only_user": None}))), \
             patch.object(task_work, "require_client_role", AsyncMock(return_value="tenant-a")), \
             patch("services.ig_supabase.sb_rpc", new_callable=AsyncMock) as rpc:
            with self.assertRaises(HTTPException) as raised:
                await task_work.submit_redacao_review("tenant-a", UUID("55555555-5555-4555-8555-555555555555"), body, "Bearer fake")
        self.assertEqual(raised.exception.status_code, 403)
        rpc.assert_not_awaited()

    async def test_completion_requires_manager_and_never_calls_rpc_if_denied(self):
        task = UUID("33333333-3333-4333-8333-333333333333")
        requirement = UUID("11111111-1111-4111-8111-111111111111")
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {}))), \
             patch.object(task_work, "require_client_role", AsyncMock(side_effect=HTTPException(status_code=403))), \
             patch("services.ig_supabase.sb_rpc", new_callable=AsyncMock) as rpc:
            with self.assertRaises(HTTPException) as raised:
                await task_work.complete_deliverable("tenant-a", task, requirement, task_work.CompletionInput(), "Bearer fake")
        self.assertEqual(raised.exception.status_code, 403)
        rpc.assert_not_awaited()

    async def test_requirement_list_rejects_cross_tenant_task_before_select(self):
        from services.studio_calendar import StudioError
        task = UUID("33333333-3333-4333-8333-333333333333")
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-b", {}))), \
             patch.object(task_work.task_context, "authorized_task", AsyncMock(side_effect=StudioError("TASK_NOT_FOUND"))), \
             patch("services.ig_supabase.sb_select", new_callable=AsyncMock) as select:
            with self.assertRaises(HTTPException) as raised:
                await task_work.list_deliverables("tenant-b", task, "Bearer fake")
        self.assertEqual(raised.exception.status_code, 404)
        select.assert_not_awaited()

    async def test_requirement_requires_authorized_manager(self):
        body = task_work.DeliverableAssignment(requirement_id=UUID("11111111-1111-4111-8111-111111111111"),
            link_id=UUID("22222222-2222-4222-8222-222222222222"), title="Post", content_role="final")
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {}))), \
             patch.object(task_work, "require_client_role", AsyncMock(side_effect=HTTPException(status_code=403))), \
             patch("services.ig_supabase.sb_rpc", new_callable=AsyncMock) as rpc:
            with self.assertRaises(HTTPException) as raised:
                await task_work.assign_deliverable("tenant-a", UUID("33333333-3333-4333-8333-333333333333"), body, "Bearer fake")
        self.assertEqual(raised.exception.status_code, 403)
        rpc.assert_not_awaited()

    async def test_requirement_rpc_uses_resolved_tenant_and_authorized_task(self):
        body = task_work.DeliverableAssignment(requirement_id=UUID("11111111-1111-4111-8111-111111111111"),
            link_id=UUID("22222222-2222-4222-8222-222222222222"), title="Post", content_role="final")
        task = UUID("33333333-3333-4333-8333-333333333333")
        scope = {"team": True}
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", scope))), \
             patch.object(task_work, "require_client_role", AsyncMock(return_value="tenant-a")), \
             patch.object(task_work, "require_user_id", AsyncMock(return_value="user-a")), \
             patch.object(task_work.task_context, "authorized_task", AsyncMock()) as owned, \
             patch("services.ig_supabase.sb_rpc", AsyncMock(return_value={"id": str(body.requirement_id)})) as rpc:
            await task_work.assign_deliverable("tenant-a", task, body, "Bearer fake")
        owned.assert_awaited_once_with("tenant-a", str(task), scope)
        self.assertEqual(rpc.await_args.args[1]["p_client_id"], "tenant-a")

    async def test_redacao_denied_before_link_when_role_not_authorized(self):
        body = task_work.LinkInput(module="redacao", record_id="123", deliverable="Texto")
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", {"team": False}))), \
             patch.object(task_work, "require_client_role", AsyncMock(side_effect=HTTPException(status_code=403))), \
             patch("services.redacao_from_task.link_to_task", new_callable=AsyncMock) as link:
            with self.assertRaises(HTTPException) as raised:
                await task_work.work_task_link("tenant-a", "task", body, "Bearer fake")
        self.assertEqual(raised.exception.status_code, 403)
        link.assert_not_awaited()

    async def test_redacao_links_in_resolved_tenant(self):
        body = task_work.LinkInput(module="redacao", record_id="123", deliverable="Texto")
        scope = {"team": True, "only_user": None}
        with patch.object(task_work, "_scope", AsyncMock(return_value=("tenant-a", scope))), \
             patch.object(task_work, "require_client_role", AsyncMock(return_value="tenant-a")) as role, \
             patch.object(task_work, "require_user_id", AsyncMock(return_value="user-a")), \
             patch("services.redacao_from_task.link_to_task", new_callable=AsyncMock, return_value={"ok": True}) as link:
            self.assertEqual(await task_work.work_task_link("tenant-a", "task", body, "Bearer fake"), {"ok": True})
        role.assert_awaited_once()
        link.assert_awaited_once_with("tenant-a", "task", scope, module="redacao", record_id="123", deliverable="Texto", user_id="user-a")
