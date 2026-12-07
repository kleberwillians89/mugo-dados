import unittest
from datetime import date
from unittest.mock import AsyncMock,patch
from uuid import UUID
from fastapi import HTTPException
from services import strategic_report as s
from routes import studio

A="00000000-0000-4000-8000-000000000001"
U="00000000-0000-4000-8000-000000000002"
RECORD={"id":A,"client_id":"a","period_start":"2026-11-01","period_end":"2026-11-30","status":"completed"}
ROW={"analysis_id":A,"client_id":"a","captured_at":"2026-12-06T13:00:00Z","evidence":{"comments":{"status":"observed"}}}

class StrategicReportTests(unittest.IsolatedAsyncioTestCase):
    async def test_evidence_capture_is_idempotent_and_has_no_ai_or_write_to_analysis(self):
        with patch.object(s,"_record",AsyncMock(return_value=RECORD)),patch.object(s,"_existing",AsyncMock(return_value=ROW)),patch.object(s,"sb_insert",AsyncMock()) as write,patch.object(s,"_comments",AsyncMock()) as comments:
            self.assertEqual(await s.capture("a",A),ROW)
        write.assert_not_awaited()
        comments.assert_not_awaited()

    async def test_capture_partial_source_failure_preserves_available_evidence(self):
        clipping={"status":"observed","sample_count":5,"articles":[]}
        with patch.object(s,"_record",AsyncMock(return_value=RECORD)),patch.object(s,"_existing",AsyncMock(return_value=None)),patch.object(s,"_comments",AsyncMock(side_effect=RuntimeError("unavailable"))),patch.object(s,"_clipping",AsyncMock(return_value=clipping)),patch.object(s,"_benchmark",AsyncMock(return_value={"status":"no_data"})),patch.object(s,"sb_insert",AsyncMock(return_value=ROW)) as write:
            await s.capture("a",A)
        saved=write.await_args.args[1]
        self.assertEqual(saved["client_id"],"a")
        self.assertEqual(saved["evidence"],{"comments":{"status":"unavailable"},"clipping":clipping,"benchmark":{"status":"no_data"},"radar":{"status":"historical_not_verified"}})

    async def test_comments_window_tenant_and_unclassified(self):
        rows=[{"comment_id":"x","sentiment":"positivo","theme":"entrega"},{"comment_id":"y","sentiment":None}]
        with patch.object(s,"sb_select",AsyncMock(return_value=rows)) as select:
            result=await s._comments("a",date(2026,11,1),date(2026,11,30))
        filters=select.await_args.kwargs["filters"]
        self.assertEqual(filters["client_id"],"eq.a")
        self.assertIn("2026-12-01T00:00:00-03:00",filters["and"])
        self.assertEqual(result["sentiment"]["sem_analise"],1)
        self.assertNotIn("username",str(select.await_args.kwargs))
        self.assertEqual(result["themes"],[{"theme":"entrega","sentiment":"positivo","count":1}])

    async def test_clipping_only_relevant_and_safe_url(self):
        rows=[{"id":"1","relevant":True,"title":"Matéria","url":"https://example.com/story"},{"id":"2","relevant":True,"url":"javascript:alert(1)"},{"id":"3","relevant":False}]
        with patch.object(s,"sb_select",AsyncMock(return_value=rows)):
            result=await s._clipping("a",date(2026,11,1),date(2026,11,30))
        self.assertEqual(len(result["articles"]),2)
        self.assertIsNone(result["articles"][1]["url"])

    async def test_note_scope_author_and_topic_and_no_other_write(self):
        with patch.object(s,"_record",AsyncMock(return_value=RECORD)),patch.object(s,"_existing",AsyncMock(return_value=ROW)),patch.object(s,"read",AsyncMock(return_value={"captured":True})) as read,patch.object(s,"sb_upsert",AsyncMock()) as write:
            await s.save_note("a",A,U,"Especialista","market","  Contexto  ")
        payload=write.await_args.args[1][0]
        self.assertEqual((payload["client_id"],payload["analysis_id"],payload["author_id"],payload["topic"],payload["body"]),("a",A,U,"market","Contexto"))
        self.assertEqual(write.await_args.kwargs["on_conflict"],"analysis_id,topic,author_id")
        read.assert_awaited_once_with("a",A,U)

    async def test_foreign_analysis_denied_before_evidence_read(self):
        with patch.object(s,"load_report",AsyncMock(side_effect=RuntimeError("REPORT_NOT_FOUND"))),patch.object(s,"_existing",AsyncMock()) as read:
            with self.assertRaises(s.StudioError):await s.read("a",A,U)
        read.assert_not_awaited()

    async def test_notes_do_not_expose_author_ids(self):
        with patch.object(s,"_record",AsyncMock(return_value=RECORD)),patch.object(s,"_existing",AsyncMock(return_value=ROW)),patch.object(s,"sb_select",AsyncMock(return_value=[{"topic":"market","author_id":U,"author_name":"Ana","body":"Análise","updated_at":"2026-12-06"}])):
            result=await s.read("a",A,U)
        self.assertTrue(result["notes"][0]["mine"])
        self.assertNotIn("author_id",result["notes"][0])

    async def test_client_with_module_read_can_read(self):
        with patch.object(studio,"require_client_read",AsyncMock(return_value="a")),patch.object(studio,"require_user_id",AsyncMock(return_value=U)),patch.object(s,"read",AsyncMock(return_value=ROW)) as read:
            self.assertEqual(await studio.strategic_report_read("a",UUID(A),"Bearer token"),ROW)
        read.assert_awaited_once_with("a",A,U)

    async def test_denied_module_read_never_reaches_report(self):
        with patch.object(studio,"require_client_read",AsyncMock(side_effect=HTTPException(403,"Sem acesso"))),patch.object(s,"read",AsyncMock()) as read:
            with self.assertRaises(HTTPException): await studio.strategic_report_read("a",UUID(A),"Bearer token")
        read.assert_not_awaited()

    async def test_denied_edit_never_generates_or_captures(self):
        from services import intelligence
        with patch.object(studio,"require_client_role",AsyncMock(side_effect=HTTPException(403,"Sem edição"))),patch.object(studio,"require_report_generation",AsyncMock(side_effect=HTTPException(403,"Sem geração"))),patch.object(intelligence,"generate_analysis",AsyncMock()) as generate,patch.object(s,"capture",AsyncMock()) as capture:
            with self.assertRaises(HTTPException): await studio.strategic_report_prepare("a",studio.StrategicPeriodInput(start="2026-11-01",end="2026-11-30"),"Bearer token")
            with self.assertRaises(HTTPException): await studio.strategic_report_capture("a",UUID(A),"Bearer token")
        generate.assert_not_awaited()
        capture.assert_not_awaited()

    def test_existing_module_codes_cover_strategic_routes(self):
        from services.team_access import route_module
        base="/api/clients/a/studio/social-report/strategic/"
        for method, path, expected in [("GET","period","view"),("GET",A,"view"),("POST","prepare","generate"),("POST",A+"/capture","edit"),("PUT",A+"/note","edit")]:
            self.assertEqual(route_module(method,base+path),("social_report","social_report."+expected))

    def test_period_must_be_exact_and_closed(self):
        self.assertEqual(s._period(RECORD),(date(2026,11,1),date(2026,11,30)))
        for row in [{**RECORD,"period_end":"2026-11-20"},{**RECORD,"period_start":"2099-01-01","period_end":"2099-01-31"}]:
            with self.assertRaises(s.StudioError):s._period(row)


    async def test_benchmark_scoped_to_observation_date(self):
        rows=[{"id":"x","title":"Oferta","category":"ecommerce","source_url":"https://example.com","observed_at":"2026-11-20"}]
        with patch.object(s,"sb_select",AsyncMock(return_value=rows)) as select:
            result=await s._benchmark("a",date(2026,11,1),date(2026,11,30))
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq.a")
        self.assertIn("observed_at.lt.2026-12-01",select.await_args.kwargs["filters"]["and"])
        self.assertEqual(result["observations"][0]["url"],"https://example.com")

    def test_transversal_uses_only_frozen_confirmed_metrics_and_observed_evidence(self):
        metric={"id":"orders","status":"confirmed","value":4,"previous_value":8,"variation_percent":-50}
        record={**RECORD,"metrics_snapshot":[metric]}
        evidence={"comments":{"status":"observed","sentiment":{"negativo":2}},
                  "benchmark":{"status":"observed","observations":[{"id":"b"}]}}
        result=s.transversal_signals(record,evidence)
        self.assertEqual([x["topic"] for x in result],["consumer","market"])
        self.assertEqual(result[0]["kind"],"hypothesis")
        self.assertEqual(result[1]["evidence_ids"],["benchmark"])
        self.assertEqual(s.transversal_signals({**record,"metrics_snapshot":[{**metric,"status":"partial"}]},evidence),[])
        self.assertEqual(s.transversal_signals(record,{"comments":{"status":"no_data","sentiment":{"negativo":2}}}),[])
        self.assertEqual(s.transversal_signals(record,{}),[])


    async def test_edit_without_view_cannot_return_report(self):
        with patch.object(studio,"require_client_role",AsyncMock(return_value="a")),patch.object(studio,"require_client_read",AsyncMock(side_effect=HTTPException(403,"Sem leitura"))),patch.object(s,"capture",AsyncMock()) as capture,patch.object(s,"save_note",AsyncMock()) as note:
            with self.assertRaises(HTTPException): await studio.strategic_report_capture("a",UUID(A),"Bearer token")
            with self.assertRaises(HTTPException): await studio.strategic_report_note("a",UUID(A),studio.StrategicNoteInput(topic="market",body="test"),"Bearer token")
        capture.assert_not_awaited()
        note.assert_not_awaited()
