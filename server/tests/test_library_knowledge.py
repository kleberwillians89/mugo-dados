"""Library extraction prepares reference material, never automatic brand rules."""
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import library_knowledge as lk  # noqa: E402
from services.brand_context_health import evaluate  # noqa: E402
from services.studio_calendar import StudioError  # noqa: E402

PDF = "application/pdf"
URL = "https://sb.supabase.co/storage/v1/object/public/ig-media/studio-library/roove/a.pdf"


def item(title, mime=PDF, note="", kind="arquivo", **extra):
    return {"id": title, "kind": kind, "title": title, "mime_type": mime, "note": note, "url": URL, "category": "documento", **extra}


class PendingTests(unittest.TestCase):
    def test_only_unread_documents(self):
        library = [item("Roove_plan.pdf"), item("Logo", mime="image/png"), item("Site", kind="link"),
                   item("Brand book", note="Conhecimento da marca · doc:123"), item("Já lido.pdf"), item("Apresentação", mime=
                   "application/vnd.openxmlformats-officedocument.presentationml.presentation")]
        out = lk.pending_items(library, {"Já lido.pdf"})
        self.assertEqual([i["title"] for i in out], ["Roove_plan.pdf", "Apresentação"])
        self.assertEqual(lk.file_name(out[1]), "Apresentação.pptx")  # a extensão decide como extrair

    def test_health_points_to_unread_library(self):
        base = dict(profile={}, profile_saved=False, business={}, knowledge="", knowledge_max=6000, documents=[], competitors=0, new_signals=0)
        with_lib = evaluate(**base, library_pending=2)
        self.assertIn("2 documento(s) da Biblioteca", " ".join(i["title"] for i in with_lib["items"]))
        self.assertNotIn("biblioteca", [i["id"] for i in evaluate(**base)["items"]])


class SyncTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        lk._FAILED.clear()
        lk._RUNNING.clear()

    async def test_reads_as_reference_and_skips_large(self):
        todo = [item("Roove_plan.pdf"), item("Catalogo.pdf", size_bytes=50 * 1024 * 1024)]
        save = AsyncMock(return_value={"id": "d1", "status": "referencia"})
        with patch.object(lk, "pending", AsyncMock(return_value=todo)), patch.object(lk, "sb_select", AsyncMock(return_value=[])), patch.object(lk, "_download", AsyncMock(return_value=b"%PDF")), \
                patch("services.brand_knowledge.extract_text", return_value="Plano de campanha Black Friday da Roove " * 3), \
                patch("services.brand_knowledge.save_source", save), patch("services.brand_knowledge.learn", AsyncMock()) as learn:
            out = await lk.sync("roove", user_id="u1")
        self.assertEqual([r["name"] for r in out["read"]], ["Roove_plan.pdf"])
        self.assertEqual(out["skipped"][0]["reason"], "maior que 10 MB")
        self.assertEqual(save.await_args.kwargs["kind"], "institucional")
        self.assertEqual(save.await_args.kwargs["status"], "referencia")
        self.assertEqual(out["read"][0]["status"], "referencia")
        learn.assert_not_awaited()

    async def test_scanned_pdf_goes_to_ocr_and_failures_are_not_retried(self):
        empty = StudioError("DOC_EMPTY")
        with patch("services.brand_knowledge.extract_text", side_effect=empty), \
                patch("services.brand_ocr.ocr_pdf", AsyncMock(return_value={"text": "[Página 1] plano"})) as ocr:
            self.assertIn("plano", await lk._text("roove", "plano.pdf", b"%PDF"))
        ocr.assert_awaited_once()
        todo = [item("Quebrado.pdf")]
        with patch.object(lk, "pending", AsyncMock(return_value=todo)), patch.object(lk, "sb_select", AsyncMock(return_value=[])), \
                patch.object(lk, "_download", AsyncMock(side_effect=StudioError("DOC_UNREADABLE"))) as download:
            first = await lk.sync("roove")
            second = await lk.sync("roove")
        self.assertEqual(first["skipped"][0]["reason"], "arquivo protegido ou corrompido")
        self.assertEqual((second["skipped"], download.await_count), ([], 1))

    async def test_reference_is_saved_directly_without_consolidation_or_retry(self):
        from services import brand_knowledge as bk
        with patch.object(lk, "sb_select", AsyncMock(return_value=[])), \
                patch.object(lk, "_download", AsyncMock(return_value=b"%PDF")), \
                patch.object(lk, "_text", AsyncMock(return_value="Material informativo da marca, ainda sem validação.")), \
                patch.object(bk, "sb_insert", AsyncMock(side_effect=lambda table,row: {**row,"id":"reference"})) as insert, \
                patch.object(bk, "sb_insert_many", AsyncMock()) as chunks, \
                patch.object(bk, "sb_rpc", AsyncMock()) as write_memory, \
                patch("services.studio_llm.llm_json", AsyncMock()) as llm:
            out = await lk.learn_one("roove", item("Manual.pdf"), user_id="u")
        self.assertEqual(out["status"],"referencia")
        self.assertEqual(insert.await_args.args[1]["status"],"referencia")
        self.assertEqual(insert.await_args.args[1]["client_id"],"roove")
        self.assertEqual(chunks.await_args.args[1][0]["client_id"],"roove")
        write_memory.assert_not_awaited()
        llm.assert_not_awaited()
        self.assertEqual(lk.pending_items([item("Manual.pdf")],{"Manual.pdf"}),[])
        with patch.object(bk,"sb_select",AsyncMock(return_value=[])) as select:
            await bk.retry_failed("roove")
        self.assertEqual(select.await_args.kwargs["filters"]["client_id"],"eq.roove")
        self.assertNotIn("referencia",select.await_args.kwargs["filters"]["or"])

    async def test_excluded_source_is_not_downloaded_or_learned(self):
        with patch.object(lk, "sb_select", AsyncMock(return_value=[{"id": "excluded"}])), patch.object(lk, "_download", AsyncMock()) as download:
            out = await lk.learn_one("roove", item("antigo.pdf"), user_id="u")
        self.assertEqual(out["reason"], "documento excluído")
        download.assert_not_awaited()

    async def test_never_downloads_outside_the_company_folder(self):
        with self.assertRaises(StudioError) as ctx:
            await lk._download("roove", "https://evil.example.com/x.pdf", 1000)
        self.assertEqual(ctx.exception.code, "LIBRARY_URL_INVALID")


if __name__ == "__main__":
    unittest.main()
