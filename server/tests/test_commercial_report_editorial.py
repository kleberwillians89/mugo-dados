"""Editorial contribution isolation; no real provider or database calls."""
import unittest
from unittest.mock import AsyncMock,patch
from uuid import UUID
from fastapi import HTTPException
from services import strategic_report as r, strategic_memory as m, commercial_report_scope as c
from services import strategic_synthesis, intelligence_reports, strategic_report_logo
from routes import studio
import test_commercial_report_routes as route_tests
from test_commercial_report_routes import CID,UID,AID,START,END,SCOPE,ROW,MEMBER

EVIDENCE={"comments":{"status":"no_data"}}
RECORD={**ROW,"data_quality":{**ROW["data_quality"],strategic_synthesis.PRIVATE_SNAPSHOT:{"version":strategic_synthesis.VERSION,"evidence":EVIDENCE}},
        "metrics_snapshot":[{"id":"sessions","label":"Sessões","source":"ga4","status":"confirmed","value":10,"format":"integer"}],
        "sources":[{"id":"ga4","status":"available","coverage":{"is_partial":False}}],
        "analysis":{"actions":[{"recommendation":"Revisar tráfego","metric_id":"sessions"}]}}
CAPTURE={"client_id":CID,"analysis_id":AID,"captured_at":"fixture","evidence":EVIDENCE}
NOTE={"client_id":CID,"analysis_id":AID,"scope_marker":SCOPE.marker,"topic":"market","author_id":UID,"author_name":"Pessoa","body":"Observação","updated_at":"fixture"}
ITEM=m.candidates(RECORD,EVIDENCE)[0]
EVENT={**ITEM,"id":"fixture","client_id":CID,"analysis_id":AID,"period_start":START,"period_end":END,"decision":"adopted","author_name":"Pessoa"}

class EditorialServices(unittest.IsolatedAsyncioTestCase):
    async def test_scoped_note_write_and_read_never_use_legacy_notes(self):
        with patch.object(r,"_record",AsyncMock(return_value=RECORD)),patch.object(r,"_existing",AsyncMock(return_value=CAPTURE)),patch.object(r,"sb_upsert",AsyncMock()) as write,patch.object(r,"sb_select",AsyncMock(return_value=[NOTE,{**NOTE,"scope_marker":"other","body":"privado"},{**NOTE,"client_id":"other"},{**NOTE,"analysis_id":"other"}])) as read:
            result=await r.save_note(CID,AID,UID,"Pessoa","market","Observação",source_scope=SCOPE)
        self.assertEqual(write.await_args.args[0],r.SCOPED_NOTES)
        self.assertEqual(write.await_args.args[1][0]["scope_marker"],SCOPE.marker)
        self.assertEqual(write.await_args.kwargs["on_conflict"],"analysis_id,scope_marker,topic,author_id")
        self.assertEqual(read.await_args.args[0],r.SCOPED_NOTES)
        self.assertEqual(len(result["notes"]),1)
        self.assertTrue(result["notes"][0]["mine"])
        self.assertNotIn("author_id",result["notes"][0])

    async def test_wrong_version_denied_before_editorial_reads_or_writes(self):
        for rec,cap in [(ROW,CAPTURE),(RECORD,{**CAPTURE,"evidence":{"foreign":True}}),({**RECORD,"data_quality":{}},CAPTURE)]:
            with patch.object(r,"_record",AsyncMock(return_value=rec)),patch.object(r,"_existing",AsyncMock(return_value=cap)),patch.object(r,"sb_upsert",AsyncMock()) as write,patch.object(r,"sb_select",AsyncMock()) as notes,patch.object(m,"sb_select",AsyncMock()) as decisions,patch.object(m,"sb_insert",AsyncMock()) as insert:
                for call in (lambda:r.read(CID,AID,UID,source_scope=SCOPE),lambda:r.save_note(CID,AID,UID,"Pessoa","market","Texto",source_scope=SCOPE),lambda:m.state(CID,AID,source_scope=SCOPE),lambda:m.register(CID,AID,UID,"Pessoa",ITEM["action_key"],"completed",source_scope=SCOPE)):
                    with self.assertRaises(r.StudioError):await call()
                for mock in (write,notes,decisions,insert):mock.assert_not_awaited()

    async def test_decisions_only_canonical_version(self):
        with patch.object(r,"_record",AsyncMock(return_value=RECORD)),patch.object(r,"_existing",AsyncMock(return_value=CAPTURE)),patch.object(m,"sb_select",AsyncMock(return_value=[EVENT,{**EVENT,"recommendation":"private"},{**EVENT,"client_id":"other"},{**EVENT,"baseline":{}},{**EVENT,"period_end":"2026-10-30"}])):
            result=await m.state(CID,AID,source_scope=SCOPE)
        self.assertEqual(result["candidates"],[ITEM])
        self.assertEqual(len(result["history"]),1)

class EditorialRoutes(route_tests.ScopedReportRoutes):
    async def test_notes_and_decisions_use_scope(self):
        with patch.object(r,"save_note",AsyncMock(return_value={})) as note,patch.object(m,"state",AsyncMock(return_value={})) as state,patch.object(m,"register",AsyncMock(return_value={})) as register:
            await studio.strategic_report_note(CID,UUID(AID),studio.StrategicNoteInput(topic="market",body="Texto"),"Bearer fixture")
            await studio.strategic_memory_read(CID,UUID(AID),"Bearer fixture")
            await studio.strategic_memory_register(CID,UUID(AID),studio.StrategicDecisionInput(action_key=ITEM["action_key"],decision="adopted"),"Bearer fixture")
            self.assertEqual(note.await_args.kwargs["source_scope"],SCOPE)
            self.assertEqual(state.await_args.kwargs["source_scope"],SCOPE)
            self.assertEqual(register.await_args.kwargs["source_scope"],SCOPE)
            self.member.return_value={**MEMBER,"codes":{"social_report.view","google.view"}}
            with self.assertRaises(HTTPException):await studio.strategic_report_note(CID,UUID(AID),studio.StrategicNoteInput(topic="market",body="Texto"),"Bearer fixture")
            with self.assertRaises(HTTPException):await studio.strategic_memory_register(CID,UUID(AID),studio.StrategicDecisionInput(action_key=ITEM["action_key"],decision="adopted"),"Bearer fixture")
            self.assertEqual(note.await_count,1)
            self.assertEqual(register.await_count,1)

    async def test_pdf_rechecks_version_and_never_loads_unreviewed_logo(self):
        from services import strategic_report_pdf as pdf
        state={"captured":True,"notes":[],"evidence":EVIDENCE}
        with patch.object(r,"read",AsyncMock(return_value=state)) as read,patch.object(intelligence_reports,"load_report",AsyncMock(return_value=(RECORD,"Empresa"))) as load,patch.object(m,"state",AsyncMock(return_value={})) as memory,patch.object(strategic_report_logo,"load_logo",AsyncMock()) as logo,patch.object(pdf,"render_editorial",return_value=b"%PDF-fixture") as render:
            result=await studio.strategic_report_pdf(CID,UUID(AID),"Bearer fixture")
            self.assertEqual(result.body,b"%PDF-fixture")
            read.assert_awaited_once_with(CID,AID,UID,source_scope=SCOPE)
            memory.assert_awaited_once_with(CID,AID,source_scope=SCOPE)
            logo.assert_not_awaited()
            self.assertIsNone(render.call_args.args[-1])
            load.return_value=(ROW,"Empresa")
            with self.assertRaises(HTTPException) as exc:await studio.strategic_report_pdf(CID,UUID(AID),"Bearer fixture")
            self.assertEqual(exc.exception.status_code,404)
            self.assertEqual(render.call_count,1)
