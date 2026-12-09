"""Only explicit, current final decisions yield version-bound evidence."""
import unittest
from datetime import date
from copy import deepcopy
from unittest.mock import AsyncMock, patch
from services import editorial_final_evidence as evidence, studio_matrix as matrix

CID = "fictional-a"
MID = "11111111-1111-4111-8111-111111111111"
OID = "22222222-2222-4222-8222-222222222222"
EID = "33333333-3333-4333-8333-333333333333"
ACTOR = "44444444-4444-4444-8444-444444444444"
START, END = date(2027,2,1),date(2027,3,1)
EVENT = {"id":EID,"actor_id":ACTOR,"actor_name":"private name","created_at":"2027-02-01T10:00:00Z","version":1}
def mrow():
    row = {"id":MID,"client_id":CID,"status":"ativa","approval_status":"aprovada_final","approval_version":1,
           "focus":"internal","opportunities":[{"id":OID,"client_id":CID,"matrix_id":MID,"status":"selecionada","title":"Approved","hook":"Hook","caption_draft":"Caption","rationale":"internal"}]}
    row["approval_events"]=[{**EVENT,"client_id":CID,"matrix_id":MID,"action":"enviada","snapshot":matrix._approval_snapshot(row)},
                           {**EVENT,"client_id":CID,"matrix_id":MID,"action":"aprovada_final"}]
    return row
def crow():
    snapshot=[{"id":OID,"title":"Approved plan","channel":"instagram","format":"imagem","day":"2027-02-01","time":"10:00","caption_draft":"not plan evidence"}]
    return {"id":MID,"client_id":CID,"period_start":START.isoformat(),"period_end":END.isoformat(),"status":"approved","version":1,
            "snapshot":snapshot,"history":[{**EVENT,"action":"submit","snapshot":snapshot},{**EVENT,"action":"final_approve"}]}

class EvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_matrix_uses_exact_final_snapshot_and_minimal_projection(self):
        row=mrow()
        with patch.object(matrix,"get_matrix",AsyncMock(return_value=row)) as get:
            result=await evidence.matrix_evidence(CID,MID)
        self.assertEqual(get.await_count,2)
        self.assertTrue(all(call.args==(CID,MID) for call in get.await_args_list))
        self.assertEqual(result["decision"],"approved")
        self.assertEqual(result["version"],1)
        self.assertEqual(result["decision_id"],EID)
        self.assertEqual(result["examples"],[{"title":"Approved","hook":"Hook","caption_draft":"Caption"}])
        self.assertNotIn(ACTOR,str(result))
        self.assertNotIn("internal",str(result))

    async def test_matrix_rejects_internal_changed_foreign_or_unversioned(self):
        for change in ("internal","changed","foreign","actor","version","duplicate","foreign_child","archived"):
            row=mrow()
            if change=="internal": row["approval_status"]="aprovada"
            elif change=="changed": row["opportunities"][0]["title"]="Edited"
            elif change=="foreign": row["client_id"]="fictional-b"
            elif change=="actor": row["approval_events"][1]["actor_id"]=None
            elif change=="version": row["approval_version"]=2
            elif change=="duplicate": row["approval_events"].append(row["approval_events"][1])
            elif change=="foreign_child": row["opportunities"][0]["client_id"]="fictional-b"
            elif change=="archived": row["status"]="arquivada"
            with patch.object(matrix,"get_matrix",AsyncMock(return_value=row)):
                self.assertIsNone(await evidence.matrix_evidence(CID,MID),change)

    async def test_final_changes_are_not_approved_examples(self):
        row=mrow()
        row["approval_status"]="ajuste_solicitado"
        row["approval_events"][1].update(action="ajuste_final_solicitado",comment="Evitar descontos")
        with patch.object(matrix,"get_matrix",AsyncMock(return_value=row)):
            result=await evidence.matrix_evidence(CID,MID)
        self.assertEqual(result["decision"],"changes")
        self.assertEqual(result["comment"],"Evitar descontos")
        self.assertNotIn("examples",result)

    async def test_calendar_approval_is_schedule_only(self):
        row=crow()
        with patch.object(evidence,"sb_select",AsyncMock(return_value=[row])) as select,patch.object(evidence,"sb_rpc",AsyncMock(return_value=row["snapshot"])) as rpc:
            result=await evidence.calendar_evidence(CID,START,END)
        self.assertEqual(result["decision"],"approved")
        self.assertNotIn("caption_draft",result["examples"][0])
        self.assertEqual(result["examples"][0]["day"],"2027-02-01")
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq."+CID)
        rpc.assert_awaited_once_with("calendar_plan_snapshot",{"p_client_id":CID,"p_start":START.isoformat(),"p_end":END.isoformat()})

    async def test_calendar_stale_internal_and_concurrent_revisions_denied(self):
        for change in ("stale","internal","foreign","actor","concurrent","version"):
            row=crow()
            current=deepcopy(row)
            live=deepcopy(row["snapshot"])
            if change=="stale": live[0]["title"]="Edited"
            elif change=="internal": row["status"]="internal_approved"
            elif change=="foreign": row["client_id"]="fictional-b"
            elif change=="actor": row["history"][1]["actor_id"]=None
            elif change=="concurrent": current["version"]=2
            elif change=="version": row["history"][1]["version"]=2
            if change!="concurrent": current=deepcopy(row)
            with patch.object(evidence,"sb_select",AsyncMock(side_effect=[[row],[current]])),patch.object(evidence,"sb_rpc",AsyncMock(return_value=live)):
                self.assertIsNone(await evidence.calendar_evidence(CID,START,END),change)
