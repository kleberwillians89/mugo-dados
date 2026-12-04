from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import AsyncMock, patch

from services import mci_context_projection as p
from services.mci_core import AuthorizedSnapshot

NOW = datetime(2026,12,4,21,tzinfo=timezone.utc)


def snapshot():
    inventory = {"client_id": "a", "contract_version": 1, "sources": [
        {"source": "brand_context", "commercial": {"state": "not_catalogued"},
         "permissions": {"view": True}, "capabilities": {"consult": {"state": "available"}},
         "data": {"availability": "observed"}},
        {"source": "calendar_work_history", "commercial": {"state": "not_catalogued"},
         "permissions": {"view": True}, "capabilities": {"consult": {"state": "available"}, "recommend": {"state": "candidate"}},
         "data": {"availability": "observed"}}]}
    return AuthorizedSnapshot("a", "u", inventory, (), frozenset({"calendar"}), NOW)


def rows():
    common = {"client_id": "a", "updated_at": NOW.isoformat()}
    return {
        p.BUSINESS_TABLE: [{**common, "commercial_context": "WhatsApp principal; loja em lançamento.",
                            "goals": "Conhecer o público.", "unexpected": "private"}],
        p.PROFILE_TABLE: [{**common, "profile": {"tone_of_voice": "direto", "secret": "never project"}}],
        p.KNOWLEDGE: [{**common, "knowledge": "Contexto complementar", "manual_validated": True}]
    }


async def read(table, **kwargs):
    return rows()[table]


class ContextProjectionTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_table_contract_and_editorial_precedence(self):
        guard = AsyncMock(return_value=True)
        with patch.object(p, "sb_select", AsyncMock(side_effect=read)) as select:
            result = await p.load_and_preview(snapshot(), authorize=guard, now=NOW)
        self.assertEqual(result["editorial_context"]["status"], "available")
        entries = result["editorial_context"]["editorial"]
        self.assertEqual([e["source"] for e in entries], [p.BUSINESS_TABLE,p.BUSINESS_TABLE,p.PROFILE_TABLE,p.KNOWLEDGE])
        self.assertNotIn("never project", str(result))
        self.assertNotIn("private", str(result))
        self.assertNotIn("WhatsApp principal", str(result["preview"]))
        self.assertFalse(result["editorial_context"]["rules"]["external_disclosure_authorized"])
        for call in select.await_args_list:
            self.assertEqual(call.kwargs["filters"], {"client_id": "eq.a"})
        for call in guard.await_args_list:
            self.assertEqual(call.args[:2], ("a","u"))
            self.assertEqual(call.args[-1], "internal_preview")

    async def test_no_access_no_read(self):
        guard = AsyncMock(return_value=False)
        with patch.object(p,"sb_select",AsyncMock()) as select:
            result = await p.load_editorial_context(snapshot(),authorize=guard,now=NOW)
        select.assert_not_awaited()
        self.assertEqual(result.entries, ())
        self.assertIsNone(result.version)
        self.assertEqual(result.coverage, ())

    async def test_wrong_inventory_and_expiry_fail_before_access(self):
        guard = AsyncMock(return_value=True)
        with patch.object(p,"sb_select",AsyncMock()) as select:
            for s in (replace(snapshot(),client_id="b"),
                      replace(snapshot(),inventory_checked_at=NOW-timedelta(hours=3))):
                result = await p.load_editorial_context(s,authorize=guard,now=NOW)
                self.assertEqual(result.entries, ())
        select.assert_not_awaited()
        guard.assert_not_awaited()

    async def test_revocation_discards_entire_projection(self):
        count = 0
        async def guard(cid,uid,table,fields,purpose):
            nonlocal count
            if table == p.BUSINESS_TABLE:
                count += 1
                return count < 3
            return True
        with patch.object(p,"sb_select",AsyncMock(side_effect=read)):
            result = await p.load_editorial_context(snapshot(),authorize=guard,now=NOW)
        self.assertEqual(result.entries, ())
        self.assertEqual(result.coverage, ())

    async def test_unvalidated_memory_and_cross_tenant_rows_are_excluded(self):
        data = rows()
        data[p.KNOWLEDGE][0]["manual_validated"] = False
        data[p.PROFILE_TABLE][0]["client_id"] = "b"
        with patch.object(p,"sb_select",AsyncMock(side_effect=lambda table,**kwargs:data[table])):
            result = await p.load_editorial_context(snapshot(),authorize=AsyncMock(return_value=True),now=NOW)
        self.assertEqual(result.status,"partial")
        self.assertEqual({x.source for x in result.entries},{p.BUSINESS_TABLE})
        self.assertEqual(dict(result.coverage)[p.KNOWLEDGE],"unvalidated")
        self.assertEqual(dict(result.coverage)[p.PROFILE_TABLE],"unavailable")

    async def test_failed_source_does_not_remove_other_context(self):
        async def flaky(table,**kwargs):
            if table == p.KNOWLEDGE:
                raise RuntimeError("secret DB error")
            return rows()[table]
        with patch.object(p,"sb_select",AsyncMock(side_effect=flaky)):
            result = await p.load_editorial_context(snapshot(),authorize=AsyncMock(return_value=True),now=NOW)
        self.assertEqual(result.status,"partial")
        self.assertNotIn("secret DB error",str(result))
        self.assertEqual(dict(result.coverage)[p.KNOWLEDGE],"unavailable")

    async def test_version_changes_only_with_effective_content(self):
        data = rows()
        with patch.object(p,"sb_select",AsyncMock(side_effect=lambda table,**kwargs:data[table])):
            first = await p.load_editorial_context(snapshot(),authorize=AsyncMock(return_value=True),now=NOW)
            data[p.BUSINESS_TABLE][0]["updated_at"] = (NOW-timedelta(minutes=1)).isoformat()
            second = await p.load_editorial_context(snapshot(),authorize=AsyncMock(return_value=True),now=NOW)
            data[p.BUSINESS_TABLE][0]["commercial_context"] = "Loja consolidada"
            third = await p.load_editorial_context(snapshot(),authorize=AsyncMock(return_value=True),now=NOW)
        self.assertEqual(first.version,second.version)
        self.assertNotEqual(first.version,third.version)

    async def test_no_previous_context_on_denial(self):
        with patch.object(p,"preview",return_value={}) as preview:
            await p.load_and_preview(replace(snapshot(),context_version="old"),authorize=AsyncMock(return_value=False),now=NOW)
        self.assertIsNone(preview.call_args.args[0].context_version)


    async def test_canonical_monitor_to_preview_and_user_dismissal(self):
        notice = {"client_id":"a", "key":"publicacao_falhou:post-a", "kind":"publicacao_falhou",
                  "level":1, "last_seen_at":NOW.isoformat(), "resolved_at":None,
                  "client_visible":True, "data":{"event":"failed"}}
        data = {**rows(), p.NOTICES:[notice], p.DISMISSALS:[]}
        async def read_monitor(table, **kwargs):
            return data[table]
        guard = AsyncMock(return_value=True)
        record_guard = AsyncMock(return_value=True)
        with patch.object(p,"sb_select",AsyncMock(side_effect=read_monitor)) as select:
            result = await p.load_monitor_and_preview(snapshot(),authorize=guard,
                authorize_notice=record_guard,now=NOW)
            self.assertEqual(result["monitor_status"],"available")
            self.assertEqual(result["preview"]["total"],1)
            item = result["preview"]["items"][0]
            self.assertEqual(item["title"],"Confira uma publicação com falha")
            self.assertEqual(item["context_version"],result["editorial_context"]["context_version"])
            self.assertEqual(item["execution"],"not_authorized")
            self.assertEqual(record_guard.await_args.args[-2:],("calendar_work_history","calendar"))
            self.assertEqual(select.await_args.kwargs["filters"],{"client_id":"eq.a","user_id":"eq.u"})
            data[p.DISMISSALS] = [{"client_id":"a","user_id":"u","notice_key":notice["key"],"level":1}]
            result = await p.load_monitor_and_preview(snapshot(),authorize=guard,
                authorize_notice=record_guard,now=NOW)
            self.assertEqual(result["preview"]["total"],0)

    async def test_monitor_scope_and_failures_do_not_become_healthy_zero(self):
        data = {**rows(), p.NOTICES:[], p.DISMISSALS:[]}
        guard = AsyncMock(return_value=True)
        for bad in ({"client_id":"b"}, {"client_id":"a","key":"publicacao_falhou:x","kind":"publicacao_falhou",
                    "level":1,"last_seen_at":NOW.isoformat(),"resolved_at":None}):
            data[p.NOTICES] = [bad]
            with patch.object(p,"sb_select",AsyncMock(side_effect=lambda table,**kw:data[table])):
                result = await p.load_monitor_and_preview(snapshot(),authorize=guard,
                    authorize_notice=AsyncMock(side_effect=RuntimeError("permission lookup failed")),now=NOW)
            self.assertEqual(result["monitor_status"],"unavailable")
            self.assertIsNone(result["preview"]["total"])

    async def test_monitor_record_denial_is_not_overridden_by_inventory(self):
        data = {**rows(),p.NOTICES:[{"client_id":"a","key":"publicacao_falhou:x","kind":"publicacao_falhou",
                "level":1,"last_seen_at":NOW.isoformat(),"resolved_at":None,"client_visible":False}],
                p.DISMISSALS:[]}
        with patch.object(p,"sb_select",AsyncMock(side_effect=lambda table,**kw:data[table])):
            result = await p.load_monitor_and_preview(snapshot(),authorize=AsyncMock(return_value=True),
                authorize_notice=AsyncMock(return_value=False),now=NOW)
        self.assertEqual(result["preview"]["items"],[])
        self.assertNotIn("publicacao_falhou:x",str(result))
