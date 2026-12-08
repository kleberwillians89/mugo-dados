"""HTTP scope wiring and paid authorization, exclusively fake data/provider."""
import unittest
from contextlib import ExitStack
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from uuid import UUID
from fastapi import HTTPException
from routes import studio
from services import commercial_access as ca,commercial_report_scope as c
from services import strategic_report as sr,intelligence,team_access as ta

CID="a"
UID="00000000-0000-4000-8000-000000000002"
AID="00000000-0000-4000-8000-000000000001"
START,END="2026-11-01","2026-11-30"
BODY=studio.StrategicPeriodInput(start=START,end=END)
MEMBER={"status":"active","role":"viewer","codes":{"social_report.view","social_report.edit","social_report.generate","google.view","meta.view"}}
CONTRACT={"enforced":True,"module_keys":["reports","google"]}
SCOPE=c.resolve_scope(CONTRACT["module_keys"],MEMBER["codes"])
ROW={"id":AID,"client_id":CID,"period_start":START,"period_end":END,"status":"completed","data_quality":{c.SCOPE_KEY:SCOPE.marker}}

class ScopedReportRoutes(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":CID}))
        self.stack.enter_context(patch("services.member_departments.global_department_admin",AsyncMock(return_value=False)))
        self.member=self.stack.enter_context(patch.object(ta,"_member_access",AsyncMock(return_value=MEMBER)))
        self.contract=self.stack.enter_context(patch.object(ca,"contract_for",AsyncMock(return_value=CONTRACT)))
        self.stack.enter_context(patch.object(studio,"require_client_read",AsyncMock(return_value=CID)))
        self.stack.enter_context(patch.object(studio,"require_client_role",AsyncMock(return_value=CID)))
        self.stack.enter_context(patch.object(studio,"require_report_generation",AsyncMock(return_value=CID)))
        self.stack.enter_context(patch.object(studio,"require_user_id",AsyncMock(return_value=UID)))
        self.throttle=self.stack.enter_context(patch("routes.intelligence._ai_throttle"))

    async def test_scope_resolved_server_side_for_all_four_routes(self):
        with patch.object(sr,"latest_for_period",AsyncMock(return_value={"analysis":ROW})) as latest,patch.object(sr,"read",AsyncMock(return_value={"captured":True,"notes":[]})) as read,patch.object(sr,"capture",AsyncMock()) as capture,patch.object(intelligence,"generate_analysis",AsyncMock(return_value={"analysis":ROW,"status":"completed","snapshot":{"secret":"never returned"}})) as generate:
            await studio.strategic_report_period(CID,date.fromisoformat(START),date.fromisoformat(END),"Bearer fixture")
            await studio.strategic_report_read(CID,UUID(AID),"Bearer fixture")
            await studio.strategic_report_capture(CID,UUID(AID),"Bearer fixture")
            result=await studio.strategic_report_prepare(CID,BODY,"Bearer fixture")
        latest.assert_awaited_once_with(CID,START,END,source_scope=SCOPE)
        self.assertEqual(read.await_count,2)
        read.assert_awaited_with(CID,AID,UID,source_scope=SCOPE)
        self.assertEqual(capture.await_count,2)
        capture.assert_awaited_with(CID,AID,source_scope=SCOPE)
        self.assertEqual(generate.await_args.kwargs["source_scope"],SCOPE)
        self.assertEqual(result,{"analysis":ROW,"status":"completed"})
        self.contract.assert_awaited_with(CID,fresh=True)
        self.member.assert_awaited_with(CID,UID,fresh=True)

    async def test_denied_no_provider_or_capture_or_throttle(self):
        cases=[
            ({**MEMBER,"status":"inactive"},CONTRACT,403),
            ({**MEMBER,"codes":{"social_report.view","google.view"}},CONTRACT,403),
            (MEMBER,{"enforced":True,"module_keys":["google"]},403),
            (MEMBER,{"enforced":True,"module_keys":["reports"]},403),
            (None,CONTRACT,403),
        ]
        with patch.object(intelligence,"generate_analysis",AsyncMock()) as generate,patch.object(sr,"capture",AsyncMock()) as capture:
            for member,contract,status in cases:
                self.member.return_value=member
                self.contract.return_value=contract
                with self.assertRaises(HTTPException) as exc:
                    await studio.strategic_report_prepare(CID,BODY,"Bearer fixture")
                self.assertEqual(exc.exception.status_code,status)
            self.member.return_value=MEMBER
            self.contract.side_effect=RuntimeError("unavailable")
            with self.assertRaises(HTTPException) as exc:
                await studio.strategic_report_prepare(CID,BODY,"Bearer fixture")
            self.assertEqual(exc.exception.status_code,503)
        generate.assert_not_awaited()
        capture.assert_not_awaited()
        self.throttle.assert_not_called()

    async def test_generation_rejects_wrong_scope_and_rechecks_revocation(self):
        with patch.object(sr,"capture",AsyncMock()) as capture,patch.object(intelligence,"generate_analysis",AsyncMock(return_value={"analysis":{**ROW,"data_quality":{}},"status":"completed"})) as generate:
            with self.assertRaises(HTTPException) as exc:
                await studio.strategic_report_prepare(CID,BODY,"Bearer fixture")
            self.assertEqual(exc.exception.status_code,404)
            generate.return_value={"analysis":ROW,"status":"completed"}
            self.contract.side_effect=[CONTRACT,{"enforced":True,"module_keys":["reports","meta"]}]
            with self.assertRaises(HTTPException) as exc:
                await studio.strategic_report_prepare(CID,BODY,"Bearer fixture")
            self.assertEqual(exc.exception.status_code,409)
        capture.assert_not_awaited()

    async def test_legacy_no_additional_database_reads(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}),patch.object(sr,"read",AsyncMock(return_value={})) as read:
            await studio.strategic_report_read(CID,UUID(AID),"Bearer fixture")
        read.assert_awaited_once_with(CID,AID,UID)
        self.contract.assert_not_awaited()
        self.member.assert_not_awaited()

    async def test_linked_staff_preserve_existing_flow(self):
        self.member.return_value={**MEMBER,"role":"account_manager"}
        self.assertIsNone(await c.scope_for_authorized_request(CID,UID))
        self.contract.assert_not_awaited()

    def test_exact_route_registration_no_sibling_inheritance(self):
        prefix="/api/clients/{client_id}/studio/social-report/strategic/"
        for method,tail,handler,expected in [
            ("GET","period",studio.strategic_report_period,(("reports",),("social_report.view",))),
            ("POST","prepare",studio.strategic_report_prepare,(("reports",),("social_report.view","social_report.generate"))),
            ("GET","{analysis_id}",studio.strategic_report_read,(("reports",),("social_report.view",))),
            ("POST","{analysis_id}/capture",studio.strategic_report_capture,(("reports",),("social_report.view","social_report.edit"))),
            ("GET","{analysis_id}/pdf",studio.strategic_report_pdf,(("reports",),("social_report.view",))),
            ("PUT","{analysis_id}/note",studio.strategic_report_note,(("reports",),("social_report.view","social_report.edit"))),
            ("GET","{analysis_id}/memory",studio.strategic_memory_read,(("reports",),("social_report.view",))),
            ("POST","{analysis_id}/memory",studio.strategic_memory_register,(("reports",),("social_report.view","social_report.edit"))),
        ]:
            token=ca.REQUEST_SCOPE.set({"method":method,"route":SimpleNamespace(path=prefix+tail,endpoint=handler)})
            try:self.assertEqual(ca.matched_requirement(),expected)
            finally:ca.REQUEST_SCOPE.reset(token)
