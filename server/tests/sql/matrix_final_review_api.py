"""Manual integration: actual service methods and PostgREST over the disposable fixture.

Run from server/tests/sql fixture on a throwaway Postgres + PostgREST.
Requires a loopback HTTP endpoint with test-only service_role access.
Never point this test at production; it creates approval events.
"""
import asyncio
import sys
from urllib.parse import urlparse
from unittest.mock import patch

from services import ig_supabase as ig, social_work_stage as stage, studio_matrix as matrix

MID = "10000000-0000-4000-8000-000000000004"
TID = "50000000-0000-4000-8000-000000000001"
ACTOR = "40000000-0000-4000-8000-000000000001"

async def main(url):
    parsed = urlparse(url)
    assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and parsed.port
    with patch.object(ig,"_base_url",return_value=url.rstrip("/")), patch.object(ig,"_headers",return_value={"Content-Type":"application/json"}), patch.object(ig,"_assert_env",return_value=None):
        async def expect_status(value):
            out = await stage.scoped_stages("a")
            assert out[TID]["status"] == value, out
        await expect_status("in_progress")
        pending = await matrix.submit_approval("a",MID,actor_id=ACTOR,actor_name="Ana")
        assert pending["approval_status"] == "em_revisao"
        await expect_status("internal_review")
        approved = await matrix.decide_approval("a",MID,decision="aprovar",comment=None,actor_id=ACTOR,actor_name="Ana",expected_version=1)
        assert approved["approval_status"] == "em_aprovacao_final"
        assert approved["approval_version"] == 1
        await expect_status("client_review")
        assert MID in {row["id"] for row in await matrix.final_queue("a","2026-12")}
        assert MID not in {row["id"] for row in await matrix.final_queue("b","2026-12")}
        preview = await matrix.final_preview("a",MID)
        assert "Interno" not in str(preview)
        assert preview["approval_events"][0]["snapshot"]["opportunities"][0]["title"] == "Tema da campanha"
        await matrix.decide_approval("a",MID,decision="aprovar",comment=None,actor_id=ACTOR,actor_name="Ana",expected_version=1,final=True)
        assert MID not in {row["id"] for row in await matrix.final_queue("a","2026-12")}
        await expect_status("in_progress")
        post = await ig.sb_select("studio_calendar_items",select="status,art_url",filters={"client_id":"eq.a"})
        assert post == [{"status":"rascunho","art_url":None}]
        print("matrix_final_review_api_ok")

if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
