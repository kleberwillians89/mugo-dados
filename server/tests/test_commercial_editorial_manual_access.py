"""Authorization for the existing manual Redação and Planejamento creation."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import _RouteContextMiddleware
from routes import content_ops, studio
from services import tenant, team_access as ta, studio_documents as documents, studio_projects as projects

CID = "fictional-a"
UID = "fixture-user"
DOC = f"/api/clients/{CID}/studio/documents"
PLAN = f"/api/clients/{CID}/studio/projects/planejamento"
EVENT = f"/api/clients/{CID}/studio/projects/evento"
STATE = {"client_id": CID, "configured": True, "operation_mode": "independent",
         "membership_guard_enabled": True, "module_keys": ["social_media", "planning"]}
MEMBER = {"role": "viewer", "status": "active",
          "codes": {"social_media.view", "social_media.edit", "tasks.view", "tasks.edit"}}


class EditorialManualAccess(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ", {"COMMERCIAL_ENFORCEMENT_TENANTS": CID}))
        self.stack.enter_context(patch.object(tenant, "get_user_id_from_bearer", AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin", AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant, "_has_agency_admin_membership", AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant, "sb_get_client_memberships", AsyncMock(return_value=[{"client_id": CID, "role": "viewer"}])))

        async def resolve(uid, requested_client_id=None):
            if requested_client_id != CID:
                raise PermissionError("other tenant")
            return CID

        self.stack.enter_context(patch.object(tenant, "sb_get_client_id_for_user", AsyncMock(side_effect=resolve)))
        self.member = self.stack.enter_context(patch.object(ta, "_member_access", AsyncMock(return_value=MEMBER)))
        self.contract = self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration", AsyncMock(return_value=STATE)))

        async def insert(table, row):
            return {"id": "fixture-record", **row}

        self.doc_insert = self.stack.enter_context(patch.object(documents, "sb_insert", AsyncMock(side_effect=insert)))
        self.project_insert = self.stack.enter_context(patch.object(projects, "sb_insert", AsyncMock(side_effect=insert)))
        self.doc_read = self.stack.enter_context(patch.object(documents, "sb_select", AsyncMock()))
        self.project_read = self.stack.enter_context(patch.object(projects, "sb_select", AsyncMock()))
        self.doc_ai = self.stack.enter_context(patch.object(documents, "ai_write", AsyncMock()))
        self.plan_ai = self.stack.enter_context(patch.object(projects, "generate_plan", AsyncMock()))
        app = FastAPI()
        app.include_router(studio.router)
        app.include_router(content_ops.router)
        app.add_middleware(_RouteContextMiddleware)
        self.client = self.stack.enter_context(TestClient(app))

    def post(self, path, **body):
        return self.client.post(path, json=body, headers={"Authorization": "Bearer fixture"})

    def assert_no_artifacts(self):
        for mock in (self.doc_insert, self.project_insert, self.doc_read, self.project_read, self.doc_ai, self.plan_ai):
            mock.assert_not_awaited()

    def test_manual_document_without_briefing_planning_or_ai(self):
        self.contract.return_value = {**STATE, "module_keys": ["social_media"]}
        self.member.return_value = {**MEMBER, "codes": {"social_media.view", "social_media.edit"}}
        r = self.post(DOC, title="Texto", kind="livre", content_html="<p>Texto manual</p>")
        self.assertEqual(r.status_code, 201, r.text)
        row = self.doc_insert.await_args.args[1]
        self.assertEqual((row["client_id"], row["created_by"], row["updated_by"]), (CID, UID, UID))
        self.assertEqual(row["content_text"], "Texto manual")
        self.assertNotIn("brief_id", row)
        self.assertEqual(r.json()["document"]["title"], "Texto")
        self.project_insert.assert_not_awaited()
        self.doc_read.assert_not_awaited()
        self.doc_ai.assert_not_awaited()

    def test_manual_planning_without_social_media_or_approval_permission(self):
        self.contract.return_value = {**STATE, "module_keys": ["planning"]}
        self.member.return_value = {**MEMBER, "codes": {"tasks.view", "tasks.edit"}}
        r = self.post(PLAN, title="Planejamento manual", inputs={"objective": "Objetivo"})
        self.assertEqual(r.status_code, 201, r.text)
        row = self.project_insert.await_args.args[1]
        self.assertEqual((row["client_id"], row["created_by"], row["kind"], row["status"]), (CID, UID, "planejamento", "fila"))
        self.assertEqual(row["inputs"], {"objective": "Objetivo"})
        self.assertNotIn("brief_id", row)
        self.assertNotIn("plan", row)
        self.assertEqual(r.json()["project"]["title"], "Planejamento manual")
        self.project_read.assert_not_awaited()
        self.plan_ai.assert_not_awaited()

    def test_contracts_and_permissions_distinct(self):
        for modules, codes in ((["planning"], MEMBER["codes"]), (["social_media"], {"social_media.view"}),
                               (["social_media"], {"social_media.edit"})):
            self.contract.return_value = {**STATE, "module_keys": modules}
            self.member.return_value = {**MEMBER, "codes": codes}
            self.assertEqual(self.post(DOC).status_code, 403)
        for modules, codes in ((["social_media"], MEMBER["codes"]), (["planning"], {"tasks.view"}),
                               (["planning"], {"tasks.edit"}), (["planning"], {"tasks.approve", "tasks.view"})):
            self.contract.return_value = {**STATE, "module_keys": modules}
            self.member.return_value = {**MEMBER, "codes": codes}
            self.assertEqual(self.post(PLAN, title="Plan").status_code, 403)
        self.assert_no_artifacts()

    def test_tenant_inactive_and_contract_error_denied_before_writes(self):
        for member in (None, {**MEMBER, "status": "inactive"}):
            self.member.return_value = member
            self.assertEqual(self.post(DOC).status_code, 403)
            self.assertEqual(self.post(PLAN, title="Plan").status_code, 403)
        self.member.return_value = MEMBER
        self.assertEqual(self.post(DOC.replace(CID, "fictional-b")).status_code, 403)
        self.assertEqual(self.post(PLAN.replace(CID, "fictional-b"), title="Plan").status_code, 403)
        self.contract.side_effect = RuntimeError("unavailable")
        self.assertEqual(self.post(DOC).status_code, 503)
        self.assertEqual(self.post(PLAN, title="Plan").status_code, 503)
        self.assert_no_artifacts()

    def test_event_and_unreviewed_artifacts_and_paid_operations_not_granted(self):
        self.assertEqual(self.post(EVENT, title="Event").status_code, 403)
        self.assertEqual(self.client.get(DOC).status_code, 403)
        self.assertEqual(self.client.get(PLAN).status_code, 403)
        self.assertEqual(self.post(DOC+"/ai", action="escrever").status_code, 403)
        self.assertEqual(self.post(PLAN+"/11111111-1111-4111-8111-111111111111/generate").status_code, 403)
        self.assert_no_artifacts()

    def test_legacy_retains_briefing_team_gate_and_event_kind(self):
        with patch.dict("os.environ", {"COMMERCIAL_ENFORCEMENT_TENANTS": ""}):
            self.assertEqual(self.post(DOC).status_code, 201)
            self.assertEqual(self.post(PLAN, title="Plan").status_code, 403)
            self.member.return_value = {**MEMBER, "codes": MEMBER["codes"] | {"tasks.approve"}}
            self.assertEqual(self.post(EVENT, title="Event").status_code, 201)
        self.contract.assert_not_awaited()
        self.assertEqual(self.project_insert.await_args.args[1]["kind"], "evento")

    def test_fresh_authorization_recheck_prevents_revoked_planning(self):
        self.contract.side_effect = [STATE, {**STATE, "module_keys": []}]
        self.assertEqual(self.post(PLAN, title="Plan").status_code, 403)
        self.assert_no_artifacts()
