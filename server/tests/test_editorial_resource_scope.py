"""Resource identity is enforced before editorial reads, writes or AI."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import _RouteContextMiddleware
from routes import studio, content_ops
from services import studio_projects as projects, studio_project_versions as versions, studio_matrix as matrix

CID = "fictional-a"
PID = "11111111-1111-4111-8111-111111111111"
MID = "22222222-2222-4222-8222-222222222222"
OID = "33333333-3333-4333-8333-333333333333"
OTHER = "44444444-4444-4444-8444-444444444444"
PLAN = f"/api/clients/{CID}/studio/projects/planejamento/{PID}"
OPP = f"/api/clients/{CID}/studio/matrix/{MID}/opportunities/{OID}"
PROJECT_ROUTES = (
    ("PATCH", "", {"title": "Novo"}, "update_project"),
    ("DELETE", "", None, "delete_project"),
    ("POST", "/generate", {}, "generate_plan"),
    ("GET", "/versions", None, "list_versions"),
    ("GET", "/versions/1", None, "get_version"),
    ("POST", "/versions/1/restore", None, "restore_version"),
    ("POST", "/chat", {"message": "Teste"}, "chat"),
    ("POST", "/brief", None, "to_brief"),
)
MATRIX_ROUTES = (
    ("PATCH", "", {"title": "Novo"}),
    ("POST", "/refine", {}),
    ("POST", "/content", {}),
)


class ResourceRouteTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        # The prior authorization layer is isolated here; exercise the actual
        # handlers and resource checks independently of commercial activation.
        for module in (studio, content_ops):
            self.stack.enter_context(patch.object(module, "require_client_role", AsyncMock(return_value=CID)))
            self.stack.enter_context(patch.object(module, "require_user_id", AsyncMock(return_value="fixture-user")))
        self.stack.enter_context(patch.object(studio, "_brief_team_only", AsyncMock()))
        self.stack.enter_context(patch.object(studio, "_chat_author", return_value="Fixture"))
        self.project_select = self.stack.enter_context(patch.object(projects, "sb_select", AsyncMock()))
        self.project_calls = {}
        for method, suffix, body, name in PROJECT_ROUTES:
            module = versions if name in ("list_versions", "get_version") else projects
            result = [] if name == "list_versions" else {"ok": True}
            self.project_calls[name] = self.stack.enter_context(patch.object(module, name, AsyncMock(return_value=result)))
        self.opportunity_select = self.stack.enter_context(patch.object(matrix, "sb_select", AsyncMock()))
        self.matrix_update = self.stack.enter_context(patch.object(matrix, "sb_update", AsyncMock()))
        self.matrix_intelligence = self.stack.enter_context(patch.object(matrix, "build_content_intelligence", AsyncMock()))
        self.matrix_ai = self.stack.enter_context(patch.object(matrix, "llm_json", AsyncMock()))
        self.matrix_throttle = self.stack.enter_context(patch.object(matrix, "throttle"))
        self.mark_changed = self.stack.enter_context(patch.object(matrix, "_mark_changed", AsyncMock()))
        app = FastAPI()
        app.include_router(studio.router)
        app.include_router(content_ops.router)
        app.add_middleware(_RouteContextMiddleware)
        self.client = self.stack.enter_context(TestClient(app))

    def request(self, method, path, body):
        return self.client.request(method, path, **({"json": body} if body is not None else {}))

    def test_eight_project_routes_reject_wrong_kind_or_tenant(self):
        for row in (
            {"client_id": CID, "id": PID, "kind": "evento"},
            {"client_id": "fictional-b", "id": PID, "kind": "planejamento"},
            {"client_id": CID, "id": OTHER, "kind": "planejamento"},
            None,
        ):
            self.project_select.return_value = [row] if row else []
            for method, suffix, body, _ in PROJECT_ROUTES:
                with self.subTest(method=method, suffix=suffix, row=row):
                    response = self.request(method, PLAN + suffix, body)
                    self.assertEqual(response.status_code, 404, response.text)
                    self.assertEqual(self.project_select.await_args.kwargs["filters"],
                                     {"client_id": "eq."+CID, "id": "eq."+PID, "kind": "eq.planejamento"})
                    self.assertEqual(self.project_select.await_args.kwargs["select"], "id,client_id,kind")
        for mock in self.project_calls.values():
            mock.assert_not_awaited()

    def test_matching_project_kind_preserves_existing_operations(self):
        for kind in ("planejamento", "evento"):
            self.project_select.return_value = [{"client_id": CID, "id": PID, "kind": kind}]
            for method, suffix, body, name in PROJECT_ROUTES:
                response = self.request(method, PLAN.replace("planejamento", kind)+suffix, body)
                self.assertEqual(response.status_code, 201 if name == "to_brief" else 200, response.text)
                self.assertEqual(self.project_calls[name].await_args.args[:2], (CID, PID))

    def test_wrong_matrix_parent_rejected_before_writes_or_intelligence(self):
        for row in (
            {"id": OID, "client_id": CID, "matrix_id": OTHER},
            {"id": OID, "client_id": "fictional-b", "matrix_id": MID},
            {"id": OTHER, "client_id": CID, "matrix_id": MID},
            None,
        ):
            self.opportunity_select.return_value = [row] if row else []
            for method, suffix, body in MATRIX_ROUTES:
                response = self.request(method, OPP+suffix, body)
                self.assertEqual(response.status_code, 404, response.text)
                self.assertEqual(self.opportunity_select.await_args.kwargs["filters"],
                                 {"client_id":"eq."+CID,"id":"eq."+OID,"matrix_id":"eq."+MID})
        for mock in (self.matrix_update, self.matrix_intelligence, self.matrix_ai, self.mark_changed):
            mock.assert_not_awaited()
        self.matrix_throttle.assert_not_called()

    def test_matching_matrix_parent_preserves_manual_edit(self):
        row = {"id": OID, "client_id": CID, "matrix_id": MID, "status": "sugerida",
               "platform": "instagram", "format": "imagem", "title": "Antes"}
        self.opportunity_select.return_value = [row]
        self.matrix_update.return_value = [{**row, "title": "Novo"}]
        response = self.request("PATCH", OPP, {"title": "Novo"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["opportunity"]["title"], "Novo")
        self.mark_changed.assert_awaited_once_with(CID, MID)
        self.matrix_intelligence.assert_not_awaited()


class VersionScopeTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_version_queries_bind_tenant_before_reading(self):
        row = {"client_id": CID, "project_id": PID, "version": 1, "origin": "edicao",
               "plan": {"big_idea": "Fixture"}}
        with patch.object(versions, "sb_select", AsyncMock(return_value=[row])) as read:
            self.assertEqual((await versions.latest(CID, PID))["plan"], row["plan"])
            self.assertEqual((await versions.list_versions(CID, PID))[0]["version"], 1)
            self.assertEqual((await versions.get_version(CID, PID, 1))["plan"], row["plan"])
            for call in read.await_args_list:
                self.assertEqual(call.kwargs["filters"]["client_id"], "eq."+CID)
                self.assertEqual(call.kwargs["filters"]["project_id"], "eq."+PID)

    async def test_inconsistent_version_rows_fail_closed(self):
        row = {"client_id": CID, "project_id": PID, "version": 1, "origin": "edicao"}
        for altered in ({**row, "client_id": "fictional-b"}, {**row, "project_id": OTHER}):
            with patch.object(versions, "sb_select", AsyncMock(return_value=[altered])):
                for fn, args in ((versions.latest,(CID,PID)), (versions.list_versions,(CID,PID)), (versions.get_version,(CID,PID,1))):
                    with self.assertRaises(versions.VersionsUnavailable):
                        await fn(*args)
        with patch.object(versions, "sb_select", AsyncMock(return_value=[{**row,"version":2}])):
            with self.assertRaises(versions.VersionsUnavailable):
                await versions.get_version(CID, PID, 1)
