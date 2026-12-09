"""Fresh, bounded editorial evidence in existing intelligence consumers."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from services import editorial_final_evidence as ev, studio_intelligence as si
from services import brand_signals as bs, studio_brand_brain as bb
from services.tenant import _REQUEST_CLIENT

CID="fictional-a"
ID="11111111-1111-4111-8111-111111111111"
EVENT="22222222-2222-4222-8222-222222222222"
ACTOR="33333333-3333-4333-8333-333333333333"
NOW=datetime.now(timezone.utc)
SINCE=(NOW-timedelta(days=30)).isoformat()
ROW={"id":EVENT,"item_id":ID,"client_id":CID,"authority":"authenticated_final","actor_id":ACTOR,
     "link_event_id":None,"decision":"approved","decision_at":(NOW-timedelta(minutes=1)).isoformat(),
     "view_revision":(NOW-timedelta(minutes=2)).isoformat(),"invalidated_at":None,
     "snapshot":{"title":"Pauta validada","caption_draft":"Legenda válida","internal":"private","art_url":"https://example.invalid/arte.png"}}
EMPTY={"pieces":[],"plans":[]}

class FinalConsumerTests(unittest.IsolatedAsyncioTestCase):
    async def test_current_piece_minimal_projection_and_tenant_filter(self):
        with patch.object(ev,"_legacy_editorial_scope",AsyncMock(return_value=True)),patch.object(ev,"sb_select",AsyncMock(return_value=[ROW,ROW,{**ROW,"client_id":"fictional-b"},{**ROW,"invalidated_at":NOW.isoformat()}])) as select:
            result=await ev.recent_editorial_evidence(CID,since=SINCE)
        self.assertEqual(len(result["pieces"]),1)
        p=result["pieces"][0]
        self.assertEqual(p["caption_draft"],"Legenda válida")
        self.assertNotIn("private",str(p))
        self.assertNotIn(ACTOR,str(p))
        self.assertNotIn("https://",str(p))
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq."+CID)
        self.assertEqual(select.await_args.kwargs["filters"]["invalidated_at"],"is.null")

    def test_invalid_rows_and_adjustment_never_become_examples(self):
        for row in ({**ROW,"invalidated_at":NOW.isoformat()}, {**ROW,"actor_id":None},
                    {**ROW,"decision_at":(NOW-timedelta(days=60)).isoformat()},
                    {**ROW,"view_revision":NOW.isoformat()}):
            self.assertIsNone(ev._piece_example(row,CID,datetime.fromisoformat(SINCE)))
        p=ev._piece_example({**ROW,"decision":"changes","comment":"Evitar descontos"},CID,datetime.fromisoformat(SINCE))
        out=ev.piece_signals([p])
        self.assertEqual(out["aprovados"],[])
        self.assertEqual(out["ajustes_pedidos"][0]["comentario"],"Evitar descontos")
        self.assertNotIn("Legenda válida",str(out))

    async def test_no_new_independent_access_or_foreign_request(self):
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":CID}),patch.object(ev,"sb_select",AsyncMock()) as select:
            self.assertEqual(await ev.recent_editorial_evidence(CID,since=SINCE),EMPTY)
            select.assert_not_awaited()
        with patch.dict("os.environ",{"COMMERCIAL_ENFORCEMENT_TENANTS":""}),patch.object(ev,"sb_select",AsyncMock(return_value=[{"client_id":CID,"operation_mode":"independent","membership_guard_enabled":True}])) as select:
            self.assertEqual(await ev.recent_editorial_evidence(CID,since=SINCE),EMPTY)
            self.assertEqual(select.await_count,1)
        t=_REQUEST_CLIENT.set("fictional-b")
        try:
            with patch.object(ev,"sb_select",AsyncMock()) as select:
                self.assertEqual(await ev.recent_editorial_evidence(CID,since=SINCE),EMPTY)
                select.assert_not_awaited()
        finally:
            _REQUEST_CLIENT.reset(t)

    async def test_revoked_scope_and_unavailable_source_fail_closed(self):
        with patch.object(ev,"_legacy_editorial_scope",AsyncMock(side_effect=[True,False])),patch.object(ev,"sb_select",AsyncMock(return_value=[ROW])):
            self.assertEqual(await ev.recent_editorial_evidence(CID,since=SINCE),EMPTY)
        with patch.object(ev,"_legacy_editorial_scope",AsyncMock(return_value=True)),patch.object(ev,"sb_select",AsyncMock(side_effect=RuntimeError)):
            self.assertEqual(await ev.recent_editorial_evidence(CID,since=SINCE),EMPTY)

    async def test_cached_package_never_reuses_approval_after_invalidation(self):
        si.invalidate(CID)
        self.addCleanup(si.invalidate,CID)
        import time
        si._CACHE[f"{CID}:90"]=(time.monotonic(),{"marca":{"tone_of_voice":"manual"},"aprendizados":{"aprovados":[{"pauta":"stale"}]},"lacunas":[]})
        with patch.object(si,"approval_learnings",AsyncMock(return_value={"aprovados":[],"ajustes_pedidos":[]})) as read:
            pkg=await si.build_content_intelligence(CID)
        read.assert_awaited_once_with(CID)
        self.assertNotIn("stale",si.to_prompt(pkg))
        self.assertEqual(pkg["marca"],{"tone_of_voice":"manual"})

    async def test_usage_and_brand_profile_do_not_infer_from_legacy_status(self):
        p=ev._piece_example(ROW,CID,datetime.fromisoformat(SINCE))
        with patch.object(ev,"recent_editorial_evidence",AsyncMock(return_value={"pieces":[p],"plans":[]})),patch.object(bs,"sb_select",AsyncMock(return_value=[])) as read,patch.object(bb,"sb_select",AsyncMock(return_value=[])) as profile_read:
            signals=await bs.usage_signals(CID,since=SINCE)
            validations=await bb._validations(CID)
        self.assertEqual(signals["aprovados_pelo_cliente"][0]["pauta"],"Pauta validada")
        self.assertEqual(validations["aprovados"][0]["pauta"],"Pauta validada")
        self.assertTrue(all(c.args[0]!="studio_calendar_items" for c in read.await_args_list+profile_read.await_args_list))
