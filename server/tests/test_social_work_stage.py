import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from services import social_work_stage as s, task_archive as archive, studio_tasks as tasks

T = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
M = "33333333-3333-4333-8333-333333333333"
O = "44444444-4444-4444-8444-444444444444"
P = "55555555-5555-4555-8555-555555555555"
OTHER = "66666666-6666-4666-8666-666666666666"
TASK = {"id": T, "status": "pending", "category": "Social media"}

class StageTests(unittest.IsolatedAsyncioTestCase):
    async def test_exact_brief_reconstructs_stage_across_sessions(self):
        matrix = {"id": M, "brief_id": B, "approval_status": "rascunho", "approval_version": 1}
        opp = {"id": O, "matrix_id": M, "status": "sugerida"}
        async def read(table, tenant, cols, filters):
            self.assertEqual(tenant, "a")
            if table == "studio_briefs":
                self.assertIn(T, filters["tasks"])
                return [{"id": B, "tasks": [{"role": "social_media", "task_id": T}]}]
            return []
        async def by_ids(table, tenant, cols, field, ids, extra=None):
            self.assertEqual(tenant, "a")
            if table == "studio_content_matrices" and field == "brief_id":
                self.assertEqual(list(ids), [B])
                return [matrix]
            if table == "studio_matrix_opportunities":
                return [opp]
            if table == "studio_matrix_approval_events":
                return [{"matrix_id": M, "version": 1, "action":"enviada", "snapshot": {"opportunities": [opp.copy()]}}, {"matrix_id":M,"version":1,"action":"aprovada"}, {"matrix_id":M,"version":1,"action":"ajuste_final_solicitado"}]
            if table == "studio_calendar_items" and P in ids:
                return [{"id": P, "status": "em_revisao"}]
            return []
        with patch.object(s, "_all", side_effect=read), patch.object(s, "_by_ids", side_effect=by_ids):
            self.assertEqual(await s.stage_for_task("a", TASK), {"status":"in_progress","source":"social_media"})
            matrix["approval_status"] = "em_revisao"
            self.assertEqual(await s.stage_for_task("a", TASK), {"status":"internal_review","source":"matrix"})
            matrix["approval_status"] = "em_aprovacao_final"
            self.assertEqual(await s.stage_for_task("a", TASK), {"status":"client_review","source":"matrix"})
            matrix["approval_status"] = "ajuste_solicitado"
            self.assertEqual(await s.stage_for_task("a",TASK),{"status":"changes","source":"matrix"})
            matrix["approval_status"] = "aprovada_final"
            self.assertEqual((await s.stage_for_task("a", TASK))["status"], "in_progress")
            opp["calendar_item_id"] = P
            self.assertEqual(await s.stage_for_task("a", TASK), {"status":"internal_review","source":"calendar"})
        self.assertEqual(TASK["status"], "pending")

    async def test_ambiguous_brief_and_unrelated_work_do_not_advance(self):
        with patch.object(s, "_all", AsyncMock(side_effect=[[], [{"id":B,"tasks":[{"role":"social_media","task_id":T},{"role":"social_media","task_id":OTHER}]}]])), patch.object(s,"_by_ids",AsyncMock(return_value=[])) as read:
            self.assertIsNone(await s.stage_for_task("a",TASK))
            self.assertEqual(list(read.await_args_list[0].args[4]), [])
        with patch.object(s,"_all",AsyncMock(return_value=[{"module":"redacao"}])) as read:
            self.assertIsNone(await s.stage_for_task("a",TASK))
            self.assertEqual(read.await_count,1)
        with patch.object(s,"_all",AsyncMock()) as read:
            self.assertIsNone(await s.stage_for_task("a",{**TASK,"status":"completed"}))
            read.assert_not_awaited()

    async def test_scope_and_filter_before_pagination(self):
        stage = {T: {"status":"internal_review","source":"matrix"}}
        row = {**TASK, "title":"Social", "is_archived":False}
        with patch.object(s,"scoped_stages",AsyncMock(return_value=stage)) as scoped, patch.object(archive,"scoped_calendar_links",AsyncMock(return_value=[])), patch.object(archive,"sb_select",AsyncMock(return_value=[row])) as read, patch.object(tasks,"add_requirement_progress",AsyncMock()):
            out = await archive.page("a",client_view=False,only_user=OTHER,status="internal_review",offset=50)
        scoped.assert_awaited_once_with("a",OTHER)
        self.assertIn(T,read.await_args.kwargs["filters"]["and"])
        self.assertEqual(read.await_args.kwargs["offset"],50)
        self.assertEqual(out["tasks"][0]["status"],"pending")
        self.assertEqual(out["tasks"][0]["social_work_stage"],stage[T])
        self.assertNotIn("social_work_stage",s.attach([{**TASK,"status":"completed"}],stage)[0])

    async def test_final_link_not_confused_with_internal_review(self):
        async def read(table,tenant,cols,filters):
            if table=="task_work_links": return [{"module":"calendar","record_id":P}]
            if table=="studio_approval_requests": return [{"item_ids":[P]}]
            return []
        async def by_ids(table,*args,**kwargs):
            return [{"id":P,"status":"em_revisao"}] if table=="studio_calendar_items" else []
        with patch.object(s,"_all",side_effect=read),patch.object(s,"_by_ids",side_effect=by_ids):
            self.assertEqual((await s.stage_for_task("a",TASK))["status"],"client_review")

    async def test_monthly_task_does_not_duplicate_individual_adjustment_and_tracks_matrix_final(self):
        matrix={"id":M,"brief_id":B,"approval_status":"em_aprovacao_final","approval_version":3}
        ops=[{"id":O,"matrix_id":M,"status":"exportada","calendar_item_id":P},
             {"id":OTHER,"matrix_id":M,"status":"exportada","calendar_item_id":T}]
        posts=[{"id":P,"status":"rejeitado"},{"id":T,"status":"em_revisao"}]
        async def read(table,tenant,cols,filters):
            self.assertEqual(tenant,"a")
            if table=="studio_briefs": return [{"id":B,"tasks":[{"role":"social_media","task_id":T}]}]
            return []
        async def by_ids(table,tenant,cols,field,ids,extra=None):
            self.assertEqual(tenant,"a")
            if table=="studio_content_matrices" and field=="brief_id":return [matrix]
            if table=="studio_matrix_opportunities":return ops
            if table=="studio_matrix_approval_events":
                return [{"matrix_id":M,"version":3,"action":"enviada","snapshot":{"opportunities":ops}},{"matrix_id":M,"version":3,"action":"aprovada"}]
            if table=="studio_calendar_items":return posts
            if table=="studio_tasks":
                self.assertEqual(set(ids),{P})
                return [{"id":OTHER,"calendar_item_id":P,"status":"changes"}]
            return []
        with patch.object(s,"_all",side_effect=read),patch.object(s,"_by_ids",side_effect=by_ids):
            self.assertEqual(await s.stage_for_task("a",TASK),{"status":"client_review","source":"matrix"})
            matrix["approval_status"]="aprovada_final"
            self.assertEqual(await s.stage_for_task("a",TASK),{"status":"internal_review","source":"calendar"})
            posts[1]["status"]="rascunho"
            self.assertEqual(await s.stage_for_task("a",TASK),{"status":"in_progress","source":"social_media"})
        self.assertEqual(TASK["status"],"pending")

    async def test_calendar_plan_tracks_monthly_task_without_changing_posts(self):
        matrix={"id":M,"brief_id":B,"approval_status":"aprovada_final","approval_version":3}
        plan={"id":OTHER,"status":"internal_review","snapshot":[{"id":P}]}
        async def read(table,tenant,cols,filters):
            self.assertEqual(tenant,"a")
            if table=="studio_briefs":return [{"id":B,"tasks":[{"role":"social_media","task_id":T}]}]
            if table=="studio_calendar_plan_reviews":return [plan] if plan["status"]!="approved" else []
            return []
        async def by_ids(table,tenant,cols,field,ids,extra=None):
            if table=="studio_content_matrices" and field=="brief_id":return [matrix]
            if table=="studio_matrix_opportunities":return [{"id":O,"matrix_id":M,"status":"exportada","calendar_item_id":P}]
            if table=="studio_calendar_items":return [{"id":P,"status":"rascunho"}]
            return []
        with patch.object(s,"_all",side_effect=read),patch.object(s,"_by_ids",side_effect=by_ids):
            for state,stage in (("internal_review","internal_review"),("internal_approved","in_progress"),("final_review","client_review"),("changes","changes")):
                plan["status"]=state
                self.assertEqual(await s.stage_for_task("a",TASK),{"status":stage,"source":"calendar_plan"})
            plan["status"]="approved"
            self.assertEqual(await s.stage_for_task("a",TASK),{"status":"in_progress","source":"social_media"})

    async def test_task_level_decision_cannot_bypass_actual_review(self):
        with patch.object(tasks,"_owned",AsyncMock(return_value=TASK)),patch.object(s,"stage_for_task",AsyncMock(return_value={"status":"internal_review","source":"matrix"})),patch.object(tasks,"sb_rpc",AsyncMock()) as rpc:
            with self.assertRaises(tasks.StudioError) as err:
                await tasks.approval_action("a",T,"submit",comment=None,user_id=OTHER,actor_name="A",is_agency=True)
            self.assertEqual(err.exception.code,"REVIEW_PENDING")
            rpc.assert_not_awaited()
