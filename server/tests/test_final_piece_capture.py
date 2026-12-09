"""Capture only version-bound final decisions, without changing existing UX."""
import unittest
from unittest.mock import AsyncMock, patch
from datetime import datetime, timedelta, timezone
from uuid import UUID
from services import final_piece_capture as capture, studio_approvals as approvals
from routes import studio

CID="fictional-a"
ID="11111111-1111-4111-8111-111111111111"
ACTOR="22222222-2222-4222-8222-222222222222"
EVENT="33333333-3333-4333-8333-333333333333"
REQUEST="44444444-4444-4444-8444-444444444444"
VIEW="2027-02-01T10:00:00+00:00"
DECIDED="2027-02-01T10:01:00+00:00"
COMMIT="2027-02-01T10:01:01+00:00"
BEFORE={"client_id":CID,"id":ID,"status":"em_revisao","updated_at":VIEW,"deleted_at":None,
        "scheduled_at":"2027-02-04T10:00:00+00:00","channel":"instagram","format":"imagem","pillar":"Marca",
        "title":"Peça","hook":"Gancho","caption_draft":"Legenda","art_url":"https://example.invalid/arte.png"}
AFTER={**BEFORE,"status":"aprovado","reviewed_by":ACTOR,"reviewed_at":DECIDED,"updated_at":COMMIT}

class CaptureTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_current_panel_final_stage_can_be_captured(self):
        for row,view,open_ids,ok in (
            (BEFORE,VIEW,{ID},True),(BEFORE,None,{ID},False),(BEFORE,COMMIT,{ID},False),
            ({**BEFORE,"status":"rascunho"},VIEW,{ID},False),(BEFORE,VIEW,set(),False),
            ({**BEFORE,"client_id":"fictional-b"},VIEW,{ID},False)):
            with patch.object(capture,"sb_select",AsyncMock(return_value=[row])) as select,patch("services.studio_client.open_request_item_ids",AsyncMock(return_value=open_ids)):
                result=await capture.panel_before(CID,ID,view)
                self.assertEqual(bool(result),ok)
                if not view: select.assert_not_awaited()
                else: self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq."+CID)

    async def test_exact_revision_after_commit_and_idempotent_rpc(self):
        with patch.object(capture,"sb_rpc",AsyncMock(return_value=True)) as rpc:
            self.assertTrue(await capture.record(CID,ID,BEFORE,AFTER,viewed=VIEW,status="aprovado",actor_id=ACTOR))
            name,data=rpc.await_args.args
            self.assertEqual(name,"record_final_piece_evidence")
            self.assertEqual(data,{"p_client_id":CID,"p_item_id":ID,"p_view_revision":VIEW,"p_commit_revision":COMMIT,
                                   "p_decision_at":DECIDED,"p_decision":"approved","p_actor_id":ACTOR,
                                   "p_link_event_id":None,"p_comment":None})

    async def test_missing_or_changed_version_no_evidence_write(self):
        with patch.object(capture,"sb_rpc",AsyncMock()) as rpc:
            for before,after,view in ((None,AFTER,VIEW),(BEFORE,AFTER,None),(BEFORE,AFTER,COMMIT),
                                      (BEFORE,{**AFTER,"caption_draft":"other"},VIEW),
                                      (BEFORE,{**AFTER,"art_url":"https://example.invalid/new.png"},VIEW),
                                      (BEFORE,{**AFTER,"reels_options":{"cover_url":"https://example.invalid/new.png"}},VIEW),
                                      (BEFORE,{**AFTER,"client_id":"fictional-b"},VIEW),
                                      (BEFORE,{**AFTER,"deleted_at":COMMIT},VIEW),
                                      (BEFORE,{**AFTER,"status":"rascunho"},VIEW)):
                self.assertFalse(await capture.record(CID,ID,before,after,viewed=view,status="aprovado",actor_id=ACTOR))
            rpc.assert_not_awaited()

    async def test_adjustment_and_link_record_only_id_not_token(self):
        with patch.object(capture,"sb_rpc",AsyncMock(return_value=True)) as rpc:
            self.assertTrue(await capture.record(CID,ID,BEFORE,{**AFTER,"status":"rejeitado"},viewed=VIEW,status="rejeitado",link_event_id=EVENT,comment="Trocar texto"))
            data=rpc.await_args.args[1]
            self.assertEqual(data["p_decision"],"changes")
            self.assertEqual(data["p_link_event_id"],EVENT)
            self.assertIsNone(data["p_actor_id"])
            self.assertEqual(data["p_comment"],"Trocar texto")

    async def test_rpc_unavailable_does_not_change_approval(self):
        with patch.object(capture,"sb_rpc",AsyncMock(side_effect=RuntimeError("private error"))):
            self.assertFalse(await capture.record(CID,ID,BEFORE,AFTER,viewed=VIEW,status="aprovado",actor_id=ACTOR))

    async def test_route_retains_existing_decision_and_passes_version_to_capture(self):
        with patch.object(studio,"require_client_role",AsyncMock(return_value=CID)),patch.object(studio,"require_user_id",AsyncMock(return_value=ACTOR)),patch.object(studio,"is_agency_user",AsyncMock(return_value=True)),patch.object(studio,"update_item",AsyncMock(return_value=AFTER)) as update,patch.object(capture,"panel_before",AsyncMock(return_value=BEFORE)) as before,patch.object(capture,"record",AsyncMock(return_value=False)) as record:
            result=await studio.decide_item(CID,UUID(ID),studio.ItemDecisionInput(status="aprovado",review_revision=VIEW),authorization="Bearer fixture")
        self.assertEqual(result,{"ok":True,"item":AFTER})
        self.assertEqual(update.await_args.args[2],{"status":"aprovado"})
        before.assert_awaited_once_with(CID,ID,VIEW)
        self.assertEqual(record.await_args.kwargs["viewed"],VIEW)

    async def test_public_link_proof_uses_only_existing_event_and_reviewed_revision(self):
        req={"id":REQUEST,"client_id":CID,"item_ids":[ID],"status":"aberto","expires_at":(datetime.now(timezone.utc)+timedelta(days=1)).isoformat()}
        with patch.object(approvals,"_open_request",AsyncMock(return_value=req)),patch.object(approvals,"sb_select",AsyncMock(side_effect=[[BEFORE],[AFTER],[{"item_id":ID}]])),patch.object(approvals,"sb_update",AsyncMock(return_value=[AFTER])),patch.object(approvals,"sb_insert",AsyncMock(return_value={"id":EVENT})),patch.object(capture,"record",AsyncMock(return_value=True)) as record,patch("services.studio_team.notify_team",AsyncMock()),patch("services.studio_tasks.sync_calendar_item",AsyncMock()):
            result=await approvals.public_decide("x"*43,ID,action="aprovado",comment=None,reviewer_name="Pessoa",review_revision=VIEW)
        self.assertTrue(result["ok"])
        self.assertEqual(record.await_args.args,(CID,ID,BEFORE,AFTER))
        self.assertEqual(record.await_args.kwargs["link_event_id"],EVENT)
        self.assertNotIn("x"*43,str(record.await_args))
