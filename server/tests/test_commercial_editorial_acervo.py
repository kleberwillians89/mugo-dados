"""Existing artifacts are authorized by tenant, module and action, not origin."""
import unittest
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import _RouteContextMiddleware
from routes import content_ops, studio
from services import tenant, team_access as ta, studio_documents as documents, studio_projects as projects
from services import studio_matrix as matrix, studio_project_versions as versions

CID = "fictional-a"
UID = "fixture-user"
ID = "11111111-1111-4111-8111-111111111111"
OP = "22222222-2222-4222-8222-222222222222"
BASE = f"/api/clients/{CID}/studio"
DOC = BASE + "/documents"
MAT = BASE + "/matrix"
PLAN = BASE + "/projects/planejamento"
STATE = {"client_id": CID, "configured": True, "membership_guard_enabled": True,
         "operation_mode": "independent", "module_keys": ["social_media", "planning"]}
MEMBER = {"role": "viewer", "status": "active",
          "codes": {"social_media.view", "social_media.edit", "tasks.view", "tasks.edit"}}
SOCIAL_READ = (
    ("GET", DOC, None, documents, "list_documents"),
    ("GET", DOC+"/"+ID, None, documents, "get_document"),
    ("GET", MAT, None, matrix, "list_matrices"),
    ("GET", MAT+"/"+ID, None, matrix, "get_matrix"),
)
SOCIAL_WRITE = (
    ("PATCH", DOC+"/"+ID, {"content_html":"<p>Texto externo</p>"}, documents, "update_document"),
    ("POST", MAT, {"manual":True}, matrix, "generate"),
    ("PATCH", MAT+"/"+ID+"/period", {"weeks":4,"start":"2027-02-01"}, matrix, "set_period"),
    ("DELETE", MAT+"/"+ID, None, matrix, "archive"),
    ("PATCH", MAT+"/"+ID+"/opportunities/"+OP, {"title":"Pauta"}, matrix, "update_opportunity"),
    ("POST", MAT+"/"+ID+"/opportunities", {"platform":"instagram","pillar":"Marca","week":1,"weekday":0,"format":"imagem","title":"Pauta"}, matrix, "create_opportunity"),
    ("DELETE", MAT+"/"+ID+"/opportunities/"+OP, None, matrix, "delete_opportunity"),
    ("POST", MAT+"/"+ID+"/status", {"ids":[OP],"status":"selecionada"}, matrix, "set_many_status"),
)
PLAN_READ = (
    ("GET", PLAN, None, projects, "list_projects"),
    ("GET", PLAN+"/"+ID+"/versions", None, versions, "list_versions"),
    ("GET", PLAN+"/"+ID+"/versions/1", None, versions, "get_version"),
)
PLAN_WRITE = (
    ("PATCH", PLAN+"/"+ID, {"title":"Plano","status":"finalizado","plan":{"strategy":"Manual"}}, projects, "update_project"),
    ("DELETE", PLAN+"/"+ID, None, projects, "delete_project"),
    ("POST", PLAN+"/"+ID+"/versions/1/restore", None, projects, "restore_version"),
)
ALL = (*SOCIAL_READ,*SOCIAL_WRITE,*PLAN_READ,*PLAN_WRITE)
ARTIFACT = {"id":ID,"client_id":CID,"title":"Conteúdo histórico", "created_by":"old-operator",
            "content_html":"<p>Criado externamente</p>","kind":"planejamento"}


class AcervoAccess(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":CID}))
        self.stack.enter_context(patch.object(tenant,"get_user_id_from_bearer",AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)))
        self.stack.enter_context(patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"sb_get_client_memberships",AsyncMock(return_value=[{"client_id":CID,"role":"viewer"}])))
        async def resolve(uid, requested_client_id=None):
            if requested_client_id != CID:
                raise PermissionError("other tenant")
            return CID
        self.stack.enter_context(patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(side_effect=resolve)))
        self.member=self.stack.enter_context(patch.object(ta,"_member_access",AsyncMock(return_value=MEMBER)))
        self.contract=self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration",AsyncMock(return_value=STATE)))
        self.kind_read=self.stack.enter_context(patch.object(projects,"sb_select",AsyncMock(return_value=[{"id":ID,"client_id":CID,"kind":"planejamento"}])))
        self.loaders={}
        for _,_,_,module,name in ALL:
            result=[ARTIFACT] if name.startswith("list_") else ARTIFACT
            self.loaders[(module,name)]=self.stack.enter_context(patch.object(module,name,AsyncMock(return_value=result)))
        app=FastAPI()
        app.include_router(studio.router)
        app.include_router(content_ops.router)
        app.add_middleware(_RouteContextMiddleware)
        self.client=self.stack.enter_context(TestClient(app))

    def request(self, route, *, path=None, body=None):
        method, url, default, _, _=route
        payload=default if body is None else body
        return self.client.request(method,path or url,headers={"Authorization":"Bearer fixture"},
                                   **({"json":payload} if payload is not None else {}))

    def no_loaders(self):
        for loader in self.loaders.values():
            loader.assert_not_awaited()
        self.kind_read.assert_not_awaited()

    def test_all_existing_operations_allow_matching_tenant_and_module(self):
        for route in ALL:
            method,url,_,module,name=route
            r=self.request(route)
            self.assertEqual(r.status_code,201 if name in ("generate","create_opportunity") else 200,(url,r.text))
            self.assertEqual(self.loaders[(module,name)].await_args.args[0],CID)
        self.assertEqual(self.loaders[(documents,"get_document")].await_args.args,(CID,ID))
        self.assertTrue(self.loaders[(matrix,"generate")].await_args.args[1]["manual"])
        self.assertEqual(self.loaders[(matrix,"update_opportunity")].await_args.kwargs["matrix_id"],ID)
        self.assertEqual(self.loaders[(projects,"update_project")].await_args.args[2]["status"],"finalizado")
        self.assertEqual(self.loaders[(versions,"get_version")].await_args.args,(CID,ID,1))

    def test_product_boundaries_and_read_only_individual_rights(self):
        for modules,codes,allowed in (
            (["social_media"],MEMBER["codes"],(*SOCIAL_READ,*SOCIAL_WRITE)),
            (["planning"],MEMBER["codes"],(*PLAN_READ,*PLAN_WRITE)),
            (["social_media","planning"],{"social_media.view","tasks.view"},(*SOCIAL_READ,*PLAN_READ)),
            (["social_media","planning"],{"social_media.edit","tasks.edit"},()),
            ([],MEMBER["codes"],()),
        ):
            self.contract.return_value={**STATE,"module_keys":modules}
            self.member.return_value={**MEMBER,"codes":codes}
            for route in ALL:
                r=self.request(route)
                self.assertEqual(r.status_code,
                                 (201 if route[-1] in ("generate","create_opportunity") else 200) if route in allowed else 403,(route[1],r.text))

    def test_missing_inactive_foreign_or_contract_failure_denied_before_data(self):
        for member in (None,{**MEMBER,"status":"inactive"}):
            self.member.return_value=member
            for route in ALL:
                self.assertEqual(self.request(route).status_code,403,route[1])
        self.member.return_value=MEMBER
        for route in ALL:
            self.assertEqual(self.request(route,path=route[1].replace(CID,"fictional-b")).status_code,403,route[1])
        self.contract.side_effect=RuntimeError("unavailable")
        for route in ALL:
            self.assertEqual(self.request(route).status_code,503,route[1])
        self.no_loaders()

    def test_event_and_wrong_project_kind_blocked(self):
        for route in (*PLAN_READ,*PLAN_WRITE):
            self.assertEqual(self.request(route,path=route[1].replace("planejamento","evento")).status_code,403)
        self.no_loaders()
        self.kind_read.return_value=[{"client_id":CID,"id":ID,"kind":"evento"}]
        for route in (*PLAN_READ[1:],*PLAN_WRITE):
            self.assertEqual(self.request(route).status_code,404,route[1])
        for loader in self.loaders.values():
            loader.assert_not_awaited()

    def test_paid_generation_and_source_attachment_stay_denied(self):
        route=SOCIAL_WRITE[1]
        for body in ({},{"manual":False},{"manual":True,"brief_id":ID}):
            self.assertEqual(self.request(route,body=body).status_code,403)
        for method,path,body in (
            ("POST",DOC+"/ai",{"action":"escrever"}),
            ("POST",DOC+"/"+ID+"/email",{}),
            ("POST",DOC+"/"+ID+"/calendar",{}),
            ("POST",MAT+"/"+ID+"/complete",{}),
            ("POST",MAT+"/"+ID+"/calendar",{}),
            ("POST",MAT+"/"+ID+"/opportunities/"+OP+"/refine",{}),
            ("PATCH",MAT+"/"+ID+"/briefing",{"brief_id":ID}),
            ("POST",MAT+"/"+ID+"/approval/submit",{}),
            ("POST",PLAN+"/"+ID+"/generate",{}),
            ("POST",PLAN+"/"+ID+"/chat",{"message":"Olá"}),
            ("POST",PLAN+"/"+ID+"/brief",{"assignee_user_id":ID}),
        ):
            r=self.client.request(method,path,json=body,headers={"Authorization":"Bearer fixture"})
            self.assertEqual(r.status_code,403,(path,r.text))
        self.no_loaders()

    def test_revocation_between_checks_denies_before_manual_matrix_creation(self):
        self.contract.side_effect=[STATE,{**STATE,"module_keys":["planning"]}]
        self.assertEqual(self.request(SOCIAL_WRITE[1]).status_code,403)
        self.no_loaders()

    def test_legacy_retains_team_gate_and_generation(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}):
            self.assertEqual(self.request(SOCIAL_WRITE[1],body={"manual":False}).status_code,201)
            self.assertEqual(self.request(PLAN_READ[0]).status_code,403)
            self.member.return_value={**MEMBER,"codes":MEMBER["codes"]|{"tasks.approve"}}
            self.assertEqual(self.request(PLAN_READ[0]).status_code,200)
        self.contract.assert_not_awaited()

    def test_existing_manual_matrix_branch_never_calls_provider(self):
        # Exercise the real service, not merely the route's argument.
        self.loaders[(matrix,"generate")].side_effect=self.original_generate
        self.loaders[(matrix,"get_matrix")].return_value=ARTIFACT
        with patch.object(matrix,"load_profile",AsyncMock(return_value={"profile":{"pillars":[{"name":"Marca","weight":100}],"platforms":["instagram"]}})), \
             patch.object(matrix,"normalize_request",return_value={"week_start":__import__("datetime").date(2027,2,1),"weeks":4,"platforms":["instagram"],"pillars":["Marca"],"focus":""}), \
             patch.object(matrix,"sb_insert",AsyncMock(return_value={"id":ID})) as insert, \
             patch.object(matrix,"llm_json",AsyncMock()) as ai, \
             patch.object(matrix,"build_content_intelligence",AsyncMock()) as intel, \
             patch.object(matrix,"throttle") as throttle:
            self.assertEqual(self.request(SOCIAL_WRITE[1]).status_code,201)
            self.assertEqual(insert.await_args.args[1]["client_id"],CID)
            ai.assert_not_awaited();intel.assert_not_awaited();throttle.assert_not_called()

    original_generate=staticmethod(matrix.generate)
