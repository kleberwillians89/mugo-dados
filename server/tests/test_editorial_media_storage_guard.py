"""Tenant-owned storage references remain bound to their company in editorial flows."""
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from services import storage_identity as si, studio_art as art, studio_calendar as cal
from services import studio_import as imp, studio_library as lib, studio_references as refs
from services import studio_approvals as approvals, ig_reels as reels, ig_publish as publisher
from services.studio_calendar import StudioError

BASE = "https://fixture.supabase.co"
CID = "fictional-a"
OTHER = "fictional-b"
ID = "11111111-1111-4111-8111-111111111111"
URL = BASE + "/storage/v1/object/public/ig-media/studio-art/" + CID + "/nova/fixture.jpg"
FOREIGN = URL.replace(CID, OTHER)
EXTERNAL = "https://drive.google.com/file/d/example/view"
ENV = {"SUPABASE_URL": BASE, "IG_MEDIA_BUCKET": "ig-media", "PRIVATE_LIBRARY_PDF_TENANTS": ""}
DATA = {"scheduled_at": "2027-02-01T10:00:00-03:00", "title": "Pauta", "format": "imagem", "channel": "instagram"}


@patch.dict("os.environ", ENV)
class StorageReferenceTests(unittest.IsolatedAsyncioTestCase):
    def test_owned_external_shared_and_other_company(self):
        for url in (
            URL, URL.replace("/object/public/", "/render/image/public/") + "?width=120",
            BASE + "/storage/v1/object/public/ig-media/studio-library/" + CID + "/a.png",
            BASE + "/storage/v1/object/public/ig-media/creators/instagram/creator.jpg",
            BASE + "/storage/v1/object/public/email-marketing-images/email-marketing/" + CID.encode().hex() + "/a.png",
            EXTERNAL, "https://www.canva.com/design/example/view", "https://outside.invalid/a.png",
        ):
            self.assertTrue(si.media_reference_allowed(url, CID), url)
        for family in ("studio-art", "studio-library", "studio-refs", "clients", "ig-publish", "creator-kits"):
            self.assertFalse(si.media_reference_allowed(FOREIGN.replace("studio-art", family), CID))
        self.assertFalse(si.media_reference_allowed(BASE + "/storage/v1/object/public/email-marketing-images/email-marketing/" + OTHER.encode().hex() + "/a.png", CID))

    def test_ambiguous_paths_and_private_capabilities_denied(self):
        for url in (
            FOREIGN.replace("/object/public/", "/render/image/public/"),
            URL.replace("/storage/", "/storage%2f"),
            URL.replace("/storage/", "/x/../storage/"),
            URL.replace("/storage/", "/%2e/storage/"),
            URL.replace("/storage/", "//storage/"),
            URL.replace("/studio-art/", "/studio-art%2f"),
            URL.replace("/nova/", "/../" + OTHER + "/"),
            URL.replace("/nova/", "/%2e%2e/" + OTHER + "/"),
            URL.replace(BASE, BASE + "."),
            URL.replace(BASE, BASE + ":444"),
            URL.replace("https://", "https://user@"),
            URL.replace("/object/public/ig-media/", "/object/sign/studio-assets/") + "?token=fixture",
            URL.replace("/object/public/ig-media/", "/object/authenticated/studio-assets/"),
        ):
            self.assertFalse(si.media_reference_allowed(url, CID), url)

    async def test_art_upload_target_rejects_ambiguous_ids(self):
        with patch.object(art, "signed_upload_target", AsyncMock(return_value={"ok":True})) as sign:
            for cid, item in (("fictional/a",""), (CID,"not-a-uuid"), (CID,"../"+ID)):
                with self.assertRaises(StudioError):
                    await art.upload_target(cid,item,"image/jpeg")
            sign.assert_not_awaited()
            await art.upload_target(CID,"","image/jpeg")
            self.assertTrue(sign.await_args.args[1].startswith("studio-art/"+CID+"/nova/"))
            await art.upload_target(CID,ID,"image/jpeg")
            self.assertTrue(sign.await_args.args[1].startswith("studio-art/"+CID+"/"+ID+"/"))

    async def test_creation_update_and_import_deny_before_write(self):
        with patch.object(cal,"sb_insert_many",AsyncMock()) as create, patch.object(cal,"sb_update",AsyncMock()) as update, patch.object(imp,"sb_select",AsyncMock()) as read, patch.object(imp,"sb_insert_many",AsyncMock()) as insert:
            for patch_data in ({"art_url":URL+"\n"+FOREIGN},{"reels_options":{"cover_url":FOREIGN}}):
                with self.assertRaises(StudioError):
                    await cal.create_item(CID,{**DATA,**patch_data},user_id="u")
                with self.assertRaises(StudioError):
                    await cal.update_item(CID,ID,patch_data,user_id="u")
            with self.assertRaises(StudioError):
                await imp.commit_import(CID,[{"title":"Pauta","date":"2027-02-01","format":"imagem","art_url":FOREIGN}],approved=False,user_id="u")
            create.assert_not_awaited();update.assert_not_awaited();read.assert_not_awaited();insert.assert_not_awaited()

    def test_existing_art_carousel_order_cover_and_external_links_preserved(self):
        links=URL+"\n"+EXTERNAL
        self.assertEqual(cal.clean_art_url(links,client_id=CID),links)
        self.assertEqual(cal._item_row(CID,{**DATA,"art_url":links},user_id="u")["art_url"],links)
        self.assertEqual(reels.clean_reels_options({"cover_url":URL,"cover_mode":"image"},client_id=CID),
                         {"cover_url":URL,"cover_mode":"image"})

    async def test_reference_and_library_links_cannot_launder_other_company_assets(self):
        with patch.object(lib,"sb_insert",AsyncMock(side_effect=lambda table,row:row)) as put, patch.object(refs,"sb_insert",AsyncMock(side_effect=lambda table,row:row)) as ref:
            for url in (FOREIGN,FOREIGN.replace("/object/public/","/render/image/public/")):
                with self.assertRaises(StudioError):
                    await lib.add_item(CID,{"kind":"link","url":url},user_id="u",author="U",side="cliente")
                with self.assertRaises(StudioError):
                    await refs.add_reference(CID,url=url,note=None,kind="link",agency=True,user_id="u")
            put.assert_not_awaited();ref.assert_not_awaited()
            self.assertEqual((await lib.add_item(CID,{"kind":"link","url":EXTERNAL},user_id="u",author="U",side="cliente"))["url"],EXTERNAL)
            self.assertEqual((await refs.add_reference(CID,url=EXTERNAL,note=None,kind="link",agency=True,user_id="u"))["url"],EXTERNAL)

    async def test_public_approval_preserves_valid_data_and_hides_foreign_art_without_db_change(self):
        request={"id":"req","client_id":CID,"month":"2027-02-01","status":"aberto","item_ids":[ID],
                 "expires_at":(datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()}
        for url in (URL+"\n"+EXTERNAL,FOREIGN):
            item={"id":ID,"title":"Pauta","art_url":url}
            event={"item_id":ID,"action":"aprovado","comment":"OK"}
            with patch.object(approvals,"sb_select",AsyncMock(side_effect=[[request],[item],[event],[{"name":"Fixture"}]])), patch.object(approvals,"sb_update",AsyncMock()) as update:
                result=await approvals.public_view("x"*43)
                self.assertEqual(result["items"][0]["art_url"],url if url != FOREIGN else None)
                self.assertEqual(result["items"][0]["decision"],"aprovado")
                self.assertEqual(result["items"][0]["comment"],"OK")
                self.assertEqual(item["art_url"],url)
                update.assert_not_awaited()

    async def test_publication_rechecks_historical_media_before_provider(self):
        for channel in ("instagram", "tiktok"):
            for patch_data in ({"art_url":FOREIGN},{"art_url":URL,"reels_options":{"cover_url":FOREIGN}}):
                item={"id":ID,"client_id":CID,"channel":channel,**patch_data}
                with patch.object(publisher,"_set",AsyncMock(return_value=True)) as update, patch.object(publisher,"publish",AsyncMock()) as publish, patch.object(publisher,"media_for") as plan, patch("services.tiktok_publish.post",AsyncMock()) as tiktok:
                    result=await publisher.publish_item(item,creds_cache={})
                    self.assertEqual(result,"falhou")
                    self.assertEqual(update.await_args.args[1]["publish_status"],"falhou")
                    publish.assert_not_awaited();tiktok.assert_not_awaited();plan.assert_not_called()
