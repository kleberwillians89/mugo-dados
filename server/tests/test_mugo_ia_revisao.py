"""Mugô IA: revisar proposta, escolher os dados, resposta ao vivo e pesquisa de mercado guardada."""
import asyncio
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from routes import studio as routes
from services import market_research as mk, mugo_ia as mi, mugo_ia_reads as reads, mugo_ia_review as rv, studio_llm
from services.ai_runtime import AiRuntime
from services.mugo_ia_stream import AnswerStream, partial_answer
from services.studio_calendar import StudioError

PLAN = {"id": "p1", "client_id": "roove", "kind": "planejamento", "title": "Verão", "status": "producao", "inputs": {"objective": "vender", "idea": "praia"},
        "plan": {"strategy": "antiga", "kpis": [{"kpi": "ROAS", "target": "3"}], "risks": ["chuva"], "research": {"x": 1}}}


def change(campo, *valor):
    return {"campo": campo, "valor": list(valor), "motivo": "porque sim"}


class ProposeTests(unittest.TestCase):
    def setUp(self):
        self.current = rv.values("planejamento", PLAN)

    def make(self, *changes):
        return rv.propose("planejamento", "p1", "Verão", self.current, list(changes))

    def test_before_and_after(self):
        out = self.make(change("strategy", "nova"), change("kpis", "ROAS | 4", "Vendas | 100 mil"))
        self.assertEqual([(c["campo"], c["antes"], c["depois"]) for c in out["campos"]],
                         [("strategy", ["antiga"], ["nova"]), ("kpis", ["ROAS | 3"], ["ROAS | 4", "Vendas | 100 mil"])])

    def test_bad_proposals_are_dropped(self):
        self.assertIsNone(self.make(change("status", "finalizado"), change("strategy", "antiga"), change("strategy", ""), change("kpis", "ROAS 4"), "x"))
        self.assertIsNone(rv.propose("briefing", "b", "t", {}, [change("deadline", "sexta")]))
        self.assertIsNone(rv.propose("planejamento", "p", "t", {}, None))

    def test_patch_keeps_everything_else(self):
        out = self.make(change("strategy", "nova"), change("kpis", "ROAS | 4"), change("objective", "vender mais"))
        patch_ = rv._patch("planejamento", PLAN, out["campos"])
        self.assertEqual(patch_["plan"], {**PLAN["plan"], "strategy": "nova", "kpis": [{"kpi": "ROAS", "target": "4"}]})
        self.assertEqual(patch_["inputs"], {"objective": "vender mais", "idea": "praia"})


class ApplyTests(unittest.IsolatedAsyncioTestCase):
    async def apply(self, fields, *, now=PLAN, status="proposta", keep=None):
        review = {**rv.propose("planejamento", "p1", "Verão", rv.values("planejamento", PLAN), [change("strategy", "nova"), change("risks", "frio")]), "status": status}
        update = AsyncMock()
        with patch("services.mugo_ia_actions._message", AsyncMock(return_value={"meta": {"revisao": review}})), \
                patch("services.studio_projects.require_project_kind", AsyncMock()), patch("services.studio_projects.get_project", AsyncMock(return_value=now)), \
                patch("services.studio_projects._keep_current", keep or AsyncMock()) as kept, patch("services.studio_projects.update_project", update), \
                patch.object(rv, "sb_update", AsyncMock()) as mark:
            try:
                return await rv.apply("roove", "m", user_id="u", user_name="K", fields=fields), update, kept, mark
            except StudioError as exc:
                return exc, update, kept, mark

    async def test_only_chosen_fields_and_history_first(self):
        out, update, kept, mark = await self.apply(["strategy"])
        self.assertEqual(update.await_args.args[2]["plan"]["strategy"], "nova")
        self.assertEqual(update.await_args.args[2]["plan"]["risks"], ["chuva"])
        kept.assert_awaited_once()
        self.assertEqual(out["revisao"]["aplicados"], ["strategy"])
        self.assertEqual(mark.await_args.kwargs["patch"]["meta"]["revisao"]["status"], "aplicada")

    async def test_someone_edited_meanwhile(self):
        out, update, *_ = await self.apply(["strategy"], now={**PLAN, "plan": {**PLAN["plan"], "strategy": "outra pessoa"}})
        self.assertEqual(out.code, "MUGO_IA_REVIEW_STALE")
        update.assert_not_awaited()
        _, update, *_ = await self.apply(["risks"], now={**PLAN, "plan": {**PLAN["plan"], "strategy": "outra pessoa"}})
        update.assert_awaited_once()  # o campo escolhido não mudou

    async def test_no_history_no_change_and_never_twice(self):
        out, update, *_ = await self.apply(["strategy"], keep=AsyncMock(side_effect=StudioError("PROJECT_VERSIONS_UNAVAILABLE")))
        self.assertEqual(out.code, "PROJECT_VERSIONS_UNAVAILABLE")
        update.assert_not_awaited()
        out, update, *_ = await self.apply(["strategy"], status="aplicada")
        self.assertTrue(out["already"])
        update.assert_not_awaited()
        out, update, *_ = await self.apply(["inventado"])
        self.assertEqual(out.code, "MUGO_IA_ACTION_INVALID")


class RouteTests(unittest.IsolatedAsyncioTestCase):
    async def post(self, path, body, **patches):
        app = FastAPI()
        app.include_router(routes.router)
        defaults = {"require_client_read": AsyncMock(return_value="roove"), "require_client_role": AsyncMock(return_value="roove"),
                    "require_user_id": AsyncMock(return_value="u1"), "is_agency_user": AsyncMock(return_value=True)}
        with patch.multiple(routes, **{**defaults, **patches}), patch("services.library_knowledge.schedule"):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
                return await client.post(f"/api/clients/roove/studio{path}", json=body)

    async def test_client_cannot_apply(self):
        apply = AsyncMock()
        with patch("services.mugo_ia_review.target", AsyncMock(return_value={"tipo": "briefing"})), patch("services.mugo_ia_review.apply", apply):
            res = await self.post(f"/mugo-ia/{uuid4()}/revisao", {"fields": ["title"]}, _brief_team_only=AsyncMock(side_effect=HTTPException(403)))
        self.assertEqual(res.status_code, 403)
        apply.assert_not_awaited()

    async def test_live_answer(self):
        async def ask(*_, on_event, **__):
            on_event({"type": "status", "text": "Consultando anúncios…"})
            on_event({"type": "delta", "text": "Olá"})
            return {"answer": "Olá", "id": "m"}
        with patch.object(mi, "ask", ask):
            res = await self.post("/mugo-ia/stream", {"question": "oi", "screen": "goals"})
        events = [json.loads(b[6:]) for b in res.text.split("\n\n") if b.startswith("data: ")]
        self.assertEqual([e["type"] for e in events], ["status", "delta", "done"])
        self.assertEqual(events[-1]["result"]["answer"], "Olá")
        self.assertIn("text/event-stream", res.headers["content-type"])

    async def test_live_error_is_clear_and_never_internal(self):
        with patch.object(mi, "ask", AsyncMock(side_effect=RuntimeError("senha=123"))):
            res = await self.post("/mugo-ia/stream", {"question": "oi"})
        self.assertIn('"type": "error"', res.text)
        self.assertNotIn("senha", res.text)
        res = await self.post("/mugo-ia/stream", {"question": "oi"}, require_client_read=AsyncMock(side_effect=HTTPException(403)))
        self.assertEqual(res.status_code, 403)


class ResilienceTests(unittest.IsolatedAsyncioTestCase):
    async def test_database_hiccup_never_loses_the_answer(self):
        llm = AsyncMock(return_value={"answer": "ok", "on_topic": True, "sources": [], "used_chunks": [], "new_facts": [], "follow_ups": [], "acoes": []})
        for fails, saved in ((1, True), (2, False)):
            with patch.object(mi, "history", AsyncMock(side_effect=RuntimeError)), patch.object(mi, "gather_context", AsyncMock(return_value={"package": {}, "live": {}, "gaps": []})), \
                    patch("services.brand_knowledge.search_chunks", AsyncMock(return_value=[])), patch.object(mi, "_client_name", AsyncMock(return_value="Roove")), \
                    patch.object(mi, "_doc_names", AsyncMock(return_value={})), patch("services.mugo_ia_web.research", AsyncMock(return_value={"status": "not_needed"})), \
                    patch("services.market_research.get", AsyncMock(return_value={})), patch("services.mugo_ia_reads.operational_context", AsyncMock(return_value=[])), \
                    patch("services.studio_engines.throttle"), patch("services.studio_llm.llm_json", llm), patch.object(mi.asyncio, "sleep", AsyncMock()), \
                    patch.object(mi, "sb_insert_many", AsyncMock(side_effect=[RuntimeError] * fails + [None])):
                out = await mi.ask("roove", "u1", "oi", team=True, screen="clipping")
            self.assertEqual((out["answer"], out["saved"], out["id"] is not None), ("ok", saved, saved))

    async def test_open_panel_spends_nothing(self):
        app = FastAPI()
        app.include_router(routes.router)
        with patch.multiple(routes, require_client_read=AsyncMock(return_value="r"), require_user_id=AsyncMock(return_value="u"), is_agency_user=AsyncMock(return_value=True)), \
                patch.object(mi, "history", AsyncMock(return_value=[])), patch("services.market_research.warm") as warm, patch("services.library_knowledge.schedule") as schedule:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
                await client.get("/api/clients/r/studio/mugo-ia?screen=briefing")
                warm.assert_not_called(); schedule.assert_not_called()
                await client.get("/api/clients/r/studio/mugo-ia")
                warm.assert_called_once()


class StreamTests(unittest.IsolatedAsyncioTestCase):
    def feed(self, answer, terms=(), size=3):
        out = []
        stream = AnswerStream(terms, out.append)
        raw = json.dumps({"answer": answer, "on_topic": True, "sources": ["kpis"]})
        for i in range(0, len(raw), size):
            stream.feed(raw[i:i + size])
        return "".join(out)

    def test_text_arrives_whole(self):
        text = 'Olá "amigo"\n- ação 😀 \\ fim'
        for size in (1, 2, 5, 400):
            self.assertEqual(self.feed(text, size=size), text)
            self.assertEqual(self.feed(text, terms=["outra marca"], size=size), text)
        self.assertEqual(partial_answer('{"on_topic":true')[0], "")

    def test_other_brand_never_reaches_the_screen(self):
        for size in (1, 7, 400):
            self.assertNotIn("Cura", self.feed("O plano está bom. A Curavino fez igual em novembro e deu certo.", terms=["curavino"], size=size))

    async def test_openai_events(self):
        lines = ['data: {"type":"response.output_text.delta","delta":"{\\"a\\":"}', ": x", 'data: {"type":"response.output_text.delta","delta":"1}"}',
                 'data: {"type":"response.completed","response":{"usage":{"input_tokens":1}}}']

        class R:
            def __init__(self, rows): self.rows = rows
            async def aiter_lines(self):
                for row in self.rows:
                    yield row
        got = []
        out = await studio_llm._read_stream(R(lines), got.append)
        self.assertEqual((out["text"], out["error_code"], len(got)), ('{"a":1}', None, 2))
        self.assertIn("interrupted", (await studio_llm._read_stream(R(lines[:1]), got.append))["error_code"])
        failed = await studio_llm._read_stream(R(['data: {"type":"response.failed","response":{"error":{"code":"rate_limit_exceeded"}}}']), got.append)
        self.assertEqual(studio_llm.provider_error_code(failed["error_code"]), "AI_PROVIDER_RATE")

    async def test_streamed_call_end_to_end(self):
        raw = json.dumps({"answer": "Tudo certo por aqui."})
        sse = "".join(f'data: {json.dumps({"type": "response.output_text.delta", "delta": raw[i:i + 4]})}\n\n' for i in range(0, len(raw), 4))
        sse += 'data: {"type":"response.completed","response":{"status":"completed","usage":{}}}\n\n'
        real = httpx.AsyncClient
        seen = {}

        def handler(request):
            seen.update(json.loads(request.content))
            return httpx.Response(200, text=sse)
        got = []
        with patch("services.ai_runtime.resolve", AsyncMock(return_value=AiRuntime("roove", "platform_managed", "openai", "gpt-5", "k"))), \
                patch("services.tenant_guard.leak_terms", AsyncMock(return_value=["curavino"])), patch("services.ai_usage.track") as track, \
                patch.object(studio_llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler))):
            data = await studio_llm.llm_json(instructions="i", prompt="p", schema_name="mugo_ia", schema={}, client_id="roove", guidance=False, on_text=got.append)
        self.assertEqual((data["answer"], "".join(got), seen["stream"]), ("Tudo certo por aqui.", "Tudo certo por aqui.", True))
        track.assert_called_once()


class ChooseTests(unittest.IsolatedAsyncioTestCase):
    TODAY = date(2026, 12, 9)

    async def choose(self, llm, question="e no mês passado?"):
        with patch("services.studio_llm.llm_json", llm):
            return await reads.choose("roove", question, self.TODAY, recent="user: ROAS da Meta")

    async def test_follow_up_is_understood(self):
        calls = await self.choose(AsyncMock(return_value={"consultas": [{"consulta": "get_paid_media", "inicio": "2026-11-01", "fim": "2026-11-30", "plataforma": "meta"}]}))
        self.assertEqual(calls, [{"name": "get_paid_media", "start": "2026-11-01", "end": "2026-11-30", "provider": "meta"}])

    async def test_failure_uses_the_rules(self):
        for llm in (AsyncMock(side_effect=RuntimeError), AsyncMock(return_value={"consultas": []})):
            self.assertEqual(len(await self.choose(llm, "ROAS este mês")), 2)

    def test_invalid_choices_are_dropped(self):
        ok = {"consulta": "get_goals", "inicio": "2026-12-01", "fim": "2026-12-31", "plataforma": "nenhuma"}
        bad = [{**ok, "consulta": "list_companies"}, {**ok, "inicio": "ontem"}, {**ok, "inicio": "2020-01-01"}, {**ok, "consulta": "get_paid_media"}, "x", ok, ok]
        self.assertEqual(reads.clean_calls(bad, self.TODAY), [{"name": "get_goals", "start": "2026-12-01", "end": "2026-12-09", "provider": None}])

    async def test_too_much_data_is_bounded(self):
        calls = [dict(name="get_goals", start="2026-12-01", end=f"2026-12-0{i}", provider=None) for i in range(1, 6)]
        with patch.object(reads, "choose", AsyncMock(return_value=calls)), patch("mcp_readonly.tools.dispatch", AsyncMock(return_value={"x": "a" * 15000})) as dispatch:
            out = await reads.operational_context("roove", "u1", "q")
        self.assertLess(len(json.dumps(out)), 50000)
        self.assertEqual(out[-1]["status"], "unavailable")
        self.assertTrue(all(c.args[0] == "u1" and c.kwargs["company_id"] == "roove" for c in dispatch.await_args_list))


class AskReviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_review_only_exists_with_an_editable_item(self):
        answer = {"answer": "Propus.", "on_topic": True, "sources": [], "used_chunks": [], "new_facts": [], "follow_ups": [], "acoes": [], "revisao": [change("strategy", "nova")]}
        item = {"tipo": "planejamento", "id": "p1", "titulo": "Verão", "texto": "x"}
        for campos, expected in ((rv.values("planejamento", PLAN), True), (None, False)):
            llm = AsyncMock(return_value=answer)
            with patch.object(mi, "history", AsyncMock(return_value=[])), patch.object(mi, "gather_context", AsyncMock(return_value={"package": {}, "live": {}, "gaps": []})), \
                    patch("services.brand_knowledge.search_chunks", AsyncMock(return_value=[])), patch.object(mi, "_client_name", AsyncMock(return_value="Roove")), \
                    patch.object(mi, "_doc_names", AsyncMock(return_value={})), patch("services.mugo_ia_web.research", AsyncMock(return_value={"status": "not_needed"})), \
                    patch("services.market_research.get", AsyncMock(return_value={})), patch("services.mugo_ia_reads.operational_context", AsyncMock(return_value=[])), \
                    patch("services.studio_engines.throttle"), patch("services.studio_llm.llm_json", llm), patch.object(mi, "sb_insert_many", AsyncMock()):
                out = await mi.ask("roove", "u1", "melhora a estratégia", team=True, screen="planning", item={**item, "campos": campos})
            self.assertEqual("revisao" in out, expected)
            self.assertEqual("revisao" in llm.await_args.kwargs["schema"]["properties"], expected)
        self.assertNotIn("revisao", mi.SCHEMA["properties"])


class DossierTests(unittest.IsolatedAsyncioTestCase):
    async def test_saved_research_is_reused_after_restart(self):
        from datetime import datetime, timezone
        row = {"data": {"status": "ok", "topics": {"mercado": "x"}}, "fetched_at": datetime.now(timezone.utc).isoformat()}
        mk._DOSSIER.clear(); mk._TASKS.clear()
        with patch.object(mk, "sb_select", AsyncMock(return_value=[row])), patch.object(mk, "dossier", AsyncMock()) as search:
            self.assertEqual((await mk.get("c-saved"))["topics"], {"mercado": "x"})
        search.assert_not_awaited()

    async def test_without_the_table_it_still_searches(self):
        mk._DOSSIER.clear(); mk._TASKS.clear()
        with patch.object(mk, "sb_select", AsyncMock(side_effect=RuntimeError)), patch("services.ig_supabase.sb_upsert", AsyncMock(side_effect=RuntimeError)), \
                patch.object(mk, "dossier", AsyncMock(return_value={"status": "ok", "topics": {"mercado": "novo"}})):
            self.assertEqual((await mk.get("c-none"))["topics"], {"mercado": "novo"})


if __name__ == "__main__":
    unittest.main()
