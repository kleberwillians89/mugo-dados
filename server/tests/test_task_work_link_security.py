"""O vínculo explícito exige autorização de Redação além do acesso à tarefa."""
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from routes import task_work  # noqa: E402


class WorkLinkSecurityTests(unittest.IsolatedAsyncioTestCase):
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
