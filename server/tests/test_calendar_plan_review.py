import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from services import calendar_plan_review as plan
from services import team_access as ta
from routes import content_ops as routes
from fastapi import HTTPException

START=date(2026,12,1)
END=date(2027,1,1)
ROW={"id":"p1","period_start":str(START),"period_end":str(END),"version":1,"status":"final_review",
     "snapshot":[{"id":"i1","title":"Tema","day":"2026-12-07"}],"updated_at":"2026-12-05",
     "history":[{"id":"a","version":1,"action":"internal_approve","comment":"privado","actor_name":"Equipe"},
                {"id":"b","version":1,"action":"forward","actor_name":"Equipe"}]}
class PlanTests(unittest.IsolatedAsyncioTestCase):
    def test_month_or_monday_week(self):
        self.assertEqual(plan.period(START,END)["p_end"],str(END))
        plan.period(date(2026,12,28),date(2027,1,4))
        with self.assertRaises(plan.StudioError):plan.period(date(2026,12,2),date(2026,12,9))
    async def test_queue_scope_and_public_preview(self):
        with patch.object(plan,"sb_select",AsyncMock(return_value=[ROW])) as read:
            out=await plan.queue("a","2026-12",True)
        self.assertEqual(read.await_args.kwargs["filters"]["client_id"],"eq.a")
        self.assertEqual(read.await_args.kwargs["filters"]["status"],"eq.final_review")
        self.assertNotIn("privado",str(out))
        self.assertNotIn("Equipe",str(out))
    async def test_internal_queue_retains_approved_calendar_until_forwarded(self):
        row={**ROW,"status":"internal_approved"}
        with patch.object(plan,"sb_select",AsyncMock(return_value=[row])) as read:
            out=await plan.queue("a","2026-12")
        self.assertEqual(read.await_args.kwargs["filters"]["status"],"in.(internal_review,internal_approved)")
        self.assertEqual(out[0]["status"],"internal_approved")

    async def test_version_and_action_passed_to_atomic_rpc(self):
        with patch.object(plan,"sb_rpc",AsyncMock(return_value=ROW)) as rpc:
            await plan.transition("a",START,END,"forward",1,"u1","Ana")
        self.assertEqual(rpc.await_args.args[0],"transition_calendar_plan")
        self.assertEqual(rpc.await_args.args[1]["p_version"],1)
        self.assertEqual(rpc.await_args.args[1]["p_client_id"],"a")
    async def test_final_route_cannot_submit_or_forward(self):
        self.assertEqual(ta.route_module("POST","/api/clients/a/studio/approvals/calendar-plans"),("final_approval","final_approval.edit"))
        body=routes.CalendarPlanAction(start=START,end=END,version=1,action="forward")
        with patch.object(routes,"require_client_role",AsyncMock(return_value="a")),patch.object(routes,"_final_matrix_access",AsyncMock()),patch.object(plan,"transition",AsyncMock()) as write:
            with self.assertRaises(HTTPException) as err:
                await routes.final_calendar_plan_action("a",body,"Bearer token")
            self.assertEqual(err.exception.status_code,403);write.assert_not_awaited()
    async def test_state_detects_calendar_changes(self):
        with patch.object(plan,"_row",AsyncMock(return_value=ROW)),patch.object(plan,"sb_rpc",AsyncMock(return_value=[])):
            out=await plan.state("a",START,END)
        self.assertTrue(out["changed"])
