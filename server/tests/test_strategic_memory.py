import unittest
from copy import deepcopy
from datetime import date
from unittest.mock import AsyncMock,patch
from uuid import UUID
from fastapi import HTTPException
from services import strategic_memory as m, strategic_report as report
from routes import studio

A="00000000-0000-4000-8000-000000000001"
U="00000000-0000-4000-8000-000000000002"
CID="a"
SOURCE={"id":"commerce","provider":"shopify","kpi_source":"orders","status":"available","coverage":{"is_partial":False},"data_max_available":"2026-09-30"}
METRIC={"id":"orders","source":"commerce","label":"Pedidos","status":"confirmed","value":10,"format":"integer"}
RECORD={"id":A,"client_id":CID,"period_start":"2026-09-01","period_end":"2026-09-30","status":"completed",
        "metrics_snapshot":[METRIC],"sources":[SOURCE],"analysis":{"actions":[{"recommendation":"Revisar jornada","metric_id":"orders"}]}}
CAPTURE={"client_id":CID,"analysis_id":A,"evidence":{}}
ITEM=m.candidates(RECORD,{})[0]
EVENT={**ITEM,"id":"event","client_id":CID,"analysis_id":A,"decision":"completed","author_id":U,"author_name":"Ana",
       "period_start":"2026-09-01","period_end":"2026-09-30","recorded_at":"2026-10-15T12:00:00+00:00"}
START,END=date(2026,11,1),date(2026,11,30)
SNAPSHOT={"metrics":[{**METRIC,"value":15}],"sources":[{**SOURCE,"data_max_available":"2026-11-30"}]}

class MemoryTests(unittest.IsolatedAsyncioTestCase):
    def test_only_confirmed_canonical_recommendations_and_stable_version_keys(self):
        self.assertEqual(m.candidates(RECORD,{}),[ITEM])
        self.assertNotEqual(m.candidates({**RECORD,"id":"other"}, {})[0]["action_key"],ITEM["action_key"])
        self.assertEqual(m.candidates({**RECORD,"metrics_snapshot":[{**METRIC,"status":"partial"}]},{}),[])
        self.assertEqual(m.candidates({**RECORD,"analysis":{"actions":[{"recommendation":"No","metric_id":"foreign"}]}},{}),[])

    async def test_register_derives_payload_and_actor_on_backend(self):
        with patch.object(report,"_record",AsyncMock(return_value=RECORD)),patch.object(report,"_existing",AsyncMock(return_value=CAPTURE)),patch.object(m,"sb_select",AsyncMock(return_value=[])),patch.object(m,"sb_insert",AsyncMock(return_value=EVENT)) as write,patch.object(m,"state",AsyncMock(return_value={"status":"available"})):
            await m.register(CID,A,U,"Ana",ITEM["action_key"],"completed")
        row=write.await_args.args[1]
        self.assertEqual(row["client_id"],CID)
        self.assertEqual(row["author_id"],U)
        self.assertEqual(row["baseline"],ITEM["baseline"])
        self.assertEqual(row["recommendation"],"Revisar jornada")

    async def test_forged_action_rejected_before_write(self):
        with patch.object(report,"_record",AsyncMock(return_value=RECORD)),patch.object(report,"_existing",AsyncMock(return_value=CAPTURE)),patch.object(m,"sb_insert",AsyncMock()) as write:
            with self.assertRaises(report.StudioError):
                await m.register(CID,A,U,"Ana","0"*64,"adopted")
        write.assert_not_awaited()

    async def test_read_redacts_author_id_and_scopes_rows(self):
        with patch.object(report,"_record",AsyncMock(return_value=RECORD)),patch.object(report,"_existing",AsyncMock(return_value=CAPTURE)),patch.object(m,"sb_select",AsyncMock(return_value=[EVENT,{**EVENT,"client_id":"b"}])) as select:
            result=await m.state(CID,A)
        self.assertEqual(len(result["history"]),1)
        self.assertNotIn("author_id",result["history"][0])
        self.assertEqual(select.await_args.kwargs["filters"],{"client_id":"eq.a","analysis_id":"eq."+A})

    async def test_no_duplicate_sequential_status(self):
        with patch.object(report,"_record",AsyncMock(return_value=RECORD)),patch.object(report,"_existing",AsyncMock(return_value=CAPTURE)),patch.object(m,"sb_select",AsyncMock(return_value=[EVENT])),patch.object(m,"sb_insert",AsyncMock()) as write,patch.object(m,"state",AsyncMock()):
            await m.register(CID,A,U,"Ana",ITEM["action_key"],"completed")
        write.assert_not_awaited()

    async def test_prior_context_as_of_period_deduplicates_and_excludes_foreign_and_future(self):
        rows=[{**EVENT,"recorded_at":"2026-12-01T04:00:00+00:00","decision":"declined"},EVENT,{**EVENT,"decision":"adopted","recorded_at":"2026-10-10T12:00:00+00:00"},{**EVENT,"client_id":"b"}]
        with patch.object(m,"sb_select",AsyncMock(return_value=rows)) as select:
            result=await m.prior_context(CID,START,END,SNAPSHOT)
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq.a")
        self.assertEqual(len(result["items"]),1)
        self.assertEqual(result["items"][0]["decision"],"completed")
        self.assertEqual(result["items"][0]["comparison"]["after"],15)
        self.assertEqual(m.model_context(result),[{"recommendation":"Revisar jornada","decision":"completed"}])

    def test_comparison_rejects_changed_source_unequal_duration_and_action_during_period(self):
        self.assertIsNotNone(m._comparison(EVENT,SNAPSHOT,START,END))
        self.assertIsNone(m._comparison(EVENT,{**SNAPSHOT,"sources":[{**SOURCE,"provider":"fbits"}]},START,END))
        self.assertIsNone(m._comparison(EVENT,SNAPSHOT,START,date(2026,11,29)))
        self.assertIsNone(m._comparison({**EVENT,"recorded_at":"2026-11-05T12:00:00+00:00"},SNAPSHOT,START,END))
        self.assertIsNone(m._comparison({**EVENT,"decision":"adopted"},SNAPSHOT,START,END))
        self.assertIsNone(m._comparison(EVENT,{**SNAPSHOT,"metrics":[{**METRIC,"status":"partial"}]},START,END))

    async def test_unavailable_not_empty_success(self):
        with patch.object(m,"sb_select",AsyncMock(side_effect=RuntimeError("unavailable"))):
            self.assertEqual((await m.prior_context(CID,START,END,SNAPSHOT))["status"],"unavailable")

    async def test_routes_reuse_read_and_edit_permissions(self):
        from services.team_access import route_module
        path="/api/clients/a/studio/social-report/strategic/"+A+"/memory"
        self.assertEqual(route_module("GET",path),("social_report","social_report.view"))
        self.assertEqual(route_module("POST",path),("social_report","social_report.edit"))
        with patch.object(studio,"require_client_role",AsyncMock(side_effect=HTTPException(403,"Sem acesso"))),patch.object(m,"register",AsyncMock()) as register:
            with self.assertRaises(HTTPException):
                await studio.strategic_memory_register(CID,UUID(A),studio.StrategicDecisionInput(action_key=ITEM["action_key"],decision="completed"),"Bearer token")
        register.assert_not_awaited()
