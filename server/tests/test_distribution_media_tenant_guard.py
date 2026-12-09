"""Managed media ownership is checked before external distribution."""
import unittest
from unittest.mock import AsyncMock, patch

from services import email_marketing as em, meta_ad_publisher as meta
from services import whatsapp_campaign_drafts as drafts, whatsapp_campaign_send as bulk, whatsapp_native as native
from services.studio_calendar import StudioError

BASE = "https://fixture.supabase.co"
CID = "fictional-a"
OWN = BASE + "/storage/v1/object/public/ig-media/studio-library/" + CID + "/image.png"
FOREIGN = OWN.replace(CID, "fictional-b")
SIGNED = OWN.replace("/object/public/ig-media/", "/object/sign/studio-assets/") + "?token=fixture"
EXT = "https://external.invalid/image.png"
ENV = {"SUPABASE_URL": BASE, "IG_MEDIA_BUCKET": "ig-media", "TOKEN_ENCRYPTION_KEY": "fixture", "API_PUBLIC_URL": "https://api.example.com"}
AD = {"name": "Campaign", "objective": "trafego", "daily_budget": 50, "start_date": "2027-02-01", "end_date": "2027-02-10",
      "ad": {"primary_text": "Texto", "headline": "Título", "cta": "SHOP_NOW", "link": "https://loja.example.com", "image_url": OWN}}
ROW = {"id": "fixture", "client_id": CID, "status": "rascunho", "payload": AD, "meta_ids": {}}


@patch.dict("os.environ", ENV)
class DistributionTests(unittest.IsolatedAsyncioTestCase):
    def test_meta_single_video_carousel_and_extra_ads(self):
        for ad in (
            {"image_url": FOREIGN},
            {"media_type": "video", "video_url": FOREIGN},
            {"format": "carousel", "cards": [{"image_url": OWN}, {"image_url": FOREIGN}]},
            {"format": "multi", "cards": [{"image_url": OWN}, {"image_url": FOREIGN}]},
            {"image_url": OWN, "extra_ads": [{"format": "single", "image_url": SIGNED}]},
        ):
            with self.assertRaises(StudioError):
                meta._require_owned_media(CID, ad)
        meta._require_owned_media(CID, {"format": "carousel", "cards": [{"image_url": OWN}, {"image_url": EXT}]})

    async def test_meta_save_and_publish_deny_before_provider_or_update(self):
        data = {**AD, "ad": {**AD["ad"], "image_url": FOREIGN}}
        with patch.object(meta, "_draft", AsyncMock(return_value={**ROW, "payload": data})), patch.object(meta, "_context", AsyncMock()) as ctx, patch.object(meta, "sb_update", AsyncMock()) as update:
            with self.assertRaises(StudioError):
                await meta.save_draft(CID, "fixture", data)
            with self.assertRaises(StudioError):
                await meta.publish(CID, "fixture")
            ctx.assert_not_awaited()
            update.assert_not_awaited()

    async def test_meta_calendar_inherited_art_is_checked(self):
        data = {**AD, "ad": {**AD["ad"], "image_url": "", "calendar_item_id": "fixture"}}
        with patch.object(meta, "_draft", AsyncMock(return_value=ROW)), patch.object(meta, "_calendar_art", AsyncMock(return_value=FOREIGN)), patch.object(meta, "sb_update", AsyncMock()) as update:
            with self.assertRaises(StudioError):
                await meta.save_draft(CID, "fixture", data)
            update.assert_not_awaited()

    async def test_whatsapp_draft_test_queue_and_native_guard(self):
        data = {"name": "Campaign", "template_name": "fixture_template", "header_media_url": FOREIGN}
        with patch.object(drafts, "audience_preview", AsyncMock()) as audience, patch.object(drafts, "sb_insert", AsyncMock()) as insert:
            with self.assertRaises(ValueError):
                await drafts.save_draft(CID, data, approved=True)
            audience.assert_not_awaited()
            insert.assert_not_awaited()
        with patch.object(bulk, "opted_out", AsyncMock()) as opt, patch.object(bulk, "_draft", AsyncMock(return_value=data)), patch.object(native, "_active_number", AsyncMock()) as number, patch.object(native, "_graph", AsyncMock()) as graph:
            with self.assertRaises(bulk.BulkSendError):
                await bulk.send_test(CID, phone="5511999999999", template_name="fixture_template", language="pt_BR", header_media_url=FOREIGN)
            with self.assertRaises(bulk.BulkSendError):
                await bulk.start(CID, "fixture")
            with self.assertRaises(native.WhatsAppNativeError):
                await native.send_template(CID, number_id=None, to="5511999999999", template="fixture_template", language="pt_BR", params=[], header_media={"type": "image", "link": SIGNED})
            opt.assert_not_awaited(); number.assert_not_awaited(); graph.assert_not_awaited()

    async def test_whatsapp_queued_worker_and_run_deny_before_sending(self):
        row = {"id":"fixture","client_id":CID,"status":"queued","header_media_url":FOREIGN,"template_name":"fixture_template","language":"pt_BR"}
        with patch.object(bulk,"sb_select",AsyncMock(side_effect=[[row],[]])), patch.object(bulk,"sb_update",AsyncMock(return_value=[row])) as update, patch.object(bulk,"_template",AsyncMock()) as template, patch.object(bulk,"run",AsyncMock()) as run:
            result=await bulk.process_due()
            self.assertEqual(result["results"][0]["error"],"BulkSendError")
            self.assertEqual(update.await_args.kwargs["patch"]["status"],"draft")
            template.assert_not_awaited();run.assert_not_awaited()
        with patch.object(bulk,"_pages",AsyncMock()) as pages:
            with self.assertRaises(bulk.BulkSendError):
                await bulk.run(CID,row,[],0,{"type":"image","link":FOREIGN})
            pages.assert_not_awaited()
        for url in (OWN,EXT,None):
            bulk._check_media(CID,url)

    async def test_email_save_and_settings_deny_foreign_media(self):
        for body in (
            {"design":{"blocks":[{"type":"imagem","url":FOREIGN}]}},
            {"custom_html":f'<img src="{FOREIGN}">'},
            {"custom_html":f'<style>.x{{background-image:url({SIGNED})}}</style>'},
            {"custom_html":f'<img src="{FOREIGN.replace("https:", "")}">'},
        ):
            with patch.object(em,"sb_insert",AsyncMock()) as insert:
                with self.assertRaises(em.EmailError):
                    await em.save_campaign(CID,body,user_id="fixture")
                insert.assert_not_awaited()
        with patch.object(em,"sb_upsert",AsyncMock()) as upsert:
            with self.assertRaises(em.EmailError):
                await em.save_settings(CID,{"logo_url":FOREIGN},user_id="fixture")
            upsert.assert_not_awaited()

    def test_email_rendered_media_and_legitimate_public_urls(self):
        for url in (FOREIGN,SIGNED):
            with self.assertRaises(em.EmailError):
                em.render_campaign({"custom_html":f'<img src="{url}">'},{},em.SAMPLE,CID)
        html=em.render_campaign({"design":{"blocks":[{"type":"imagem","url":OWN},{"type":"imagem","url":EXT}]}},{},em.SAMPLE,CID)[1]
        self.assertIn(OWN,html)
        self.assertIn(EXT,html)

    async def test_email_existing_queued_campaign_denied_before_contacts(self):
        campaign={"id":"fixture","status":"agendada","custom_html":f'<img src="{FOREIGN}">'}
        with patch.object(em,"get_settings",AsyncMock(return_value={})),patch.object(em,"load_contacts",AsyncMock()) as contacts,patch.object(em.email_resend,"send_batch",AsyncMock()) as send:
            with self.assertRaises(em.EmailError):
                await em._process_campaign(campaign,CID)
            contacts.assert_not_awaited();send.assert_not_awaited()
