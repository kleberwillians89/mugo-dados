import os
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from services import studio_briefs  # noqa: E402
from services.studio_calendar import StudioError  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from routes import studio  # noqa: E402
from uuid import UUID  # noqa: E402


class ForwardRedacaoTests(unittest.IsolatedAsyncioTestCase):
    async def test_reuses_task_and_requires_transactional_link_confirmation(self):
        brief = {"id": "brief-a", "brief": {"title": "Campanha"}, "request": "Pedido"}
        create = AsyncMock(return_value=brief)
        select = AsyncMock(return_value=[{"id": "task-a"}])
        rpc = AsyncMock(return_value={"brief": brief, "task_id": "task-a", "document_id": "doc-a"})
        with patch.object(studio_briefs, "create_person_task", create), patch.object(studio_briefs, "sb_select", select), \
             patch("services.ig_supabase.sb_rpc", rpc):
            out = await studio_briefs.forward_redacao("tenant-a", "brief-a", role="redator", user_id="user-a",
                assignee_user_id="author-a", assignee_name="Ana", due_date=None, note=None)
        self.assertEqual(out["document_id"], "doc-a")
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"], "eq.tenant-a")
        self.assertEqual(rpc.await_args.args[1]["p_task_id"], "task-a")

    async def test_missing_confirmation_does_not_report_success(self):
        brief = {"brief": {}, "request": "Pedido"}
        with patch.object(studio_briefs, "create_person_task", AsyncMock(return_value=brief)), \
             patch.object(studio_briefs, "sb_select", AsyncMock(return_value=[{"id": "task-a"}])), \
             patch("services.ig_supabase.sb_rpc", AsyncMock(return_value={})):
            with self.assertRaises(StudioError):
                await studio_briefs.forward_redacao("tenant-a", "brief-a", role="redator", user_id="user-a",
                    assignee_user_id=None, assignee_name=None, due_date=None, note=None)

    async def test_route_rejects_non_team_before_creating_anything(self):
        body = studio.BriefTaskInput(role="redator")
        with patch.object(studio, "require_client_role", AsyncMock(return_value="tenant-a")), \
             patch.object(studio, "_brief_team_only", AsyncMock(side_effect=HTTPException(status_code=403))), \
             patch.object(studio_briefs, "forward_redacao", AsyncMock()) as forward:
            with self.assertRaises(HTTPException) as raised:
                await studio.brief_forward_redacao("tenant-a", UUID("22222222-2222-4222-8222-222222222222"), body, "Bearer fixture")
        self.assertEqual(raised.exception.status_code, 403)
        forward.assert_not_awaited()
