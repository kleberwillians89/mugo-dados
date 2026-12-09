"""Internal file identity and existing external link behavior, no network."""
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
from services import storage_identity as si, studio_library as lib, studio_references as refs, library_knowledge as lk
from services.studio_calendar import StudioError

BASE = "https://fixture.supabase.co"
PATH = "/storage/v1/object/public/ig-media/studio-library/tenant-a/"
URL = BASE + PATH + "a.pdf"
ENV = {"SUPABASE_URL": BASE, "IG_MEDIA_BUCKET": "ig-media", "SUPABASE_SERVICE_ROLE_KEY": "fixture-not-a-key", "PRIVATE_LIBRARY_PDF_TENANTS": ""}


@patch.dict("os.environ", ENV)
class IdentityTests(unittest.IsolatedAsyncioTestCase):
    def test_exact_origin_and_path(self):
        self.assertEqual(si.own_object_url(URL, "tenant-a", prefix="studio-library"), URL)
        for url in (
            "https://other.supabase.co"+PATH+"a.pdf",
            "https://fixture.supabase.co.evil.invalid"+PATH+"a.pdf",
            "https://fixture.supabase.co@other.invalid"+PATH+"a.pdf",
            BASE+"/anything?x="+PATH+"a.pdf",
            BASE+PATH+"../tenant-b/a.pdf",
            BASE+PATH+"%2e%2e/tenant-b/a.pdf",
            BASE+PATH+"a.pdf?x=1",
            BASE+PATH+"a.pdf#x",
            BASE+PATH+"a.pdf?",
            BASE+PATH+"a.pdf#",
            BASE+PATH+"a.pdf\n",
            URL.replace("/tenant-a/","/tenant-b/"),
            URL.replace("/ig-media/","/other/"),
            URL.replace("/studio-library/","/studio-refs/"),
        ):
            self.assertIsNone(si.own_object_url(url, "tenant-a", prefix="studio-library"), url)
        self.assertIsNone(si.own_object_url(URL, "tenant/a", prefix="studio-library"))
        self.assertIsNone(si.own_object_url(URL, "tenant-a", prefix="unknown"))

    def test_missing_configuration_fails_closed(self):
        with patch.dict("os.environ", {"SUPABASE_URL": ""}):
            self.assertFalse(lib._own_file(URL, "tenant-a"))

    async def test_invalid_file_rejected_before_persistence_or_network(self):
        fake = "https://other.invalid"+PATH+"a.pdf"
        with patch.object(lib,"sb_insert",AsyncMock()) as insert, patch.object(refs,"sb_insert",AsyncMock()) as ref_insert, patch.object(lk.httpx,"AsyncClient") as http:
            with self.assertRaises(StudioError):
                await lib.add_item("tenant-a",{"kind":"arquivo","url":fake},user_id="u",author="A",side="cliente")
            with self.assertRaises(StudioError):
                await refs.add_reference("tenant-a",url=fake.replace("studio-library","studio-refs"),note=None,kind="arte",agency=True,user_id="u")
            with self.assertRaises(StudioError):
                await lk._download("tenant-a",fake,100)
            insert.assert_not_awaited()
            ref_insert.assert_not_awaited()
            http.assert_not_called()

    async def test_valid_files_and_external_links_unchanged(self):
        with patch.object(lib,"sb_insert",AsyncMock(side_effect=lambda table,row:row)), patch.object(refs,"sb_insert",AsyncMock(side_effect=lambda table,row:row)):
            for kind,url in (("arquivo",URL),("link","https://drive.google.com/fixture")):
                row=await lib.add_item("tenant-a",{"kind":kind,"url":url},user_id="u",author="A",side="cliente")
                self.assertEqual(row["url"],url)
            for kind,url in (("arte",URL.replace("studio-library","studio-refs")),("link","https://example.com/reference")):
                row=await refs.add_reference("tenant-a",url=url,note=None,kind=kind,agency=True,user_id="u")
                self.assertEqual(row["url"],url)

    async def test_invalid_tenant_cannot_receive_upload_target(self):
        with patch.object(lk.httpx,"AsyncClient") as http:
            with self.assertRaises(StudioError):
                await lib.upload_target("tenant/a","application/pdf")
            with self.assertRaises(StudioError):
                await refs.upload_target("tenant/a","image/jpeg")
            http.assert_not_called()

    async def test_learning_download_uses_exact_origin_and_does_not_follow_redirects(self):
        response=MagicMock(status_code=200)
        async def chunks(size):
            yield b"file"
        response.aiter_bytes=chunks
        stream=MagicMock()
        stream.__aenter__=AsyncMock(return_value=response)
        stream.__aexit__=AsyncMock(return_value=False)
        client=MagicMock()
        client.stream.return_value=stream
        context=MagicMock()
        context.__aenter__=AsyncMock(return_value=client)
        context.__aexit__=AsyncMock(return_value=False)
        with patch.object(lk.httpx,"AsyncClient",return_value=context) as http:
            self.assertEqual(await lk._download("tenant-a",URL,100),b"file")
            self.assertFalse(http.call_args.kwargs["follow_redirects"])
            client.stream.assert_called_once_with("GET",URL)
            response.status_code=302
            with self.assertRaises(StudioError):
                await lk._download("tenant-a",URL,100)
            response.status_code=200
            with self.assertRaises(StudioError):
                await lk._download("tenant-a",URL,2)
