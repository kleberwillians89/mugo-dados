"""Private PDFs use the existing library flow and tenant-scoped Storage."""
import unittest
import os
from contextlib import ExitStack
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import _RouteContextMiddleware
from routes import studio
from services import tenant, team_access as ta, studio_library as lib, library_knowledge as lk, private_library as pl
from services.studio_calendar import StudioError

BASE = "https://fixture.supabase.co"
CID = "fictional-a"
UID = "fixture-user"
PATH = f"studio-library/{CID}/fixture.pdf"
REF = f"{BASE}/storage/v1/object/authenticated/studio-assets/{PATH}"
PUBLIC = f"{BASE}/storage/v1/object/public/ig-media/{PATH}"
SIGNED = f"{BASE}/storage/v1/object/sign/studio-assets/{PATH}?token=fixture-only"
ENV = {"SUPABASE_URL":BASE,"SUPABASE_SERVICE_ROLE_KEY":"fixture-not-a-secret","IG_MEDIA_BUCKET":"ig-media","PRIVATE_LIBRARY_PDF_TENANTS":""}
ROW = {"id":"11111111-1111-4111-8111-111111111111","client_id":CID,"kind":"arquivo","mime_type":"application/pdf","url":REF,"created_by":UID}


@patch.dict("os.environ", ENV)
class PrivateStorageTests(unittest.IsolatedAsyncioTestCase):
    def transport(self, handler):
        real = httpx.AsyncClient
        return patch.object(httpx,"AsyncClient",lambda **kw:real(transport=httpx.MockTransport(handler), **kw))

    async def test_upload_is_opt_in_and_only_pdf(self):
        calls=[]
        def handler(req):
            calls.append(req)
            path=req.url.path.split("/upload/sign/",1)[1]
            return httpx.Response(200,json={"url":f"/object/upload/sign/{path}?token=upload-fixture"})
        with self.transport(handler):
            normal=await lib.upload_target(CID,"application/pdf")
            self.assertIn("/object/public/ig-media/",normal["public_url"])
            with patch.dict("os.environ",{"PRIVATE_LIBRARY_PDF_TENANTS":CID}):
                private=await lib.upload_target(CID,"application/pdf")
                image=await lib.upload_target(CID,"image/jpeg")
                other=await lib.upload_target("fictional-b","application/pdf")
        self.assertIsNotNone(pl.private_path(private["public_url"],CID))
        self.assertIn("/object/upload/sign/studio-assets/",private["upload_url"])
        self.assertIn("/object/public/ig-media/",image["public_url"])
        self.assertIn("/object/public/ig-media/",other["public_url"])
        self.assertEqual(len(calls),4)

    async def test_default_private_pdf_for_each_valid_tenant_and_explicit_rollback(self):
        calls=[]
        def handler(req):
            calls.append(req)
            path=req.url.path.split("/upload/sign/",1)[1]
            return httpx.Response(200,json={"url":f"/object/upload/sign/{path}?token=upload-fixture"})
        with self.transport(handler), patch.dict(os.environ, {}):
            os.environ.pop("PRIVATE_LIBRARY_PDF_TENANTS", None)
            for cid in (CID, "fictional-b"):
                target=await lib.upload_target(cid,"application/pdf")
                self.assertIsNotNone(pl.private_path(target["public_url"],cid))
                self.assertIn("/object/upload/sign/studio-assets/",target["upload_url"])
            self.assertIn("/object/public/ig-media/",(await lib.upload_target(CID,"image/jpeg"))["public_url"])
            self.assertIn("/object/public/ig-media/",(await lib.upload_target(CID,"video/mp4"))["public_url"])
            self.assertIn("/object/public/ig-media/",(await lib.upload_target(CID,"application/zip"))["public_url"])
            with patch.dict(os.environ,{"PRIVATE_LIBRARY_PDF_TENANTS":""}):
                self.assertIn("/object/public/ig-media/",(await lib.upload_target(CID,"application/pdf"))["public_url"])
            with patch.dict(os.environ,{"PRIVATE_LIBRARY_PDF_TENANTS":"*"}):
                self.assertTrue(pl.upload_enabled("fictional-b","APPLICATION/PDF"))
                self.assertFalse(pl.upload_enabled("../other","application/pdf"))
            self.assertEqual(len(calls),6)

    async def test_default_public_pdf_registration_rejected_even_without_mime(self):
        with patch.dict(os.environ, {}), patch.object(lib,"sb_insert",AsyncMock()) as insert:
            os.environ.pop("PRIVATE_LIBRARY_PDF_TENANTS",None)
            for mime in ("application/pdf",None,"image/jpeg"):
                with self.assertRaises(StudioError):
                    await lib.add_item(CID,{"kind":"arquivo","url":PUBLIC,"mime_type":mime},user_id=UID,author="Fixture",side="cliente")
            insert.assert_not_awaited()

    async def test_private_upload_failure_never_falls_back_to_public(self):
        seen=[]
        def handler(req):
            seen.append(req.url.path)
            return httpx.Response(503)
        with self.transport(handler), patch.dict(os.environ, {}):
            os.environ.pop("PRIVATE_LIBRARY_PDF_TENANTS",None)
            with self.assertRaises(StudioError):
                await lib.upload_target(CID,"application/pdf")
        self.assertEqual(len(seen),1)
        self.assertIn("/object/upload/sign/studio-assets/",seen[0])

    async def test_signs_only_exact_owned_reference_and_never_follows_redirects(self):
        seen=[]
        def handler(req):
            seen.append(req)
            return httpx.Response(200,json={"signedURL":SIGNED.removeprefix(BASE+"/storage/v1")})
        with self.transport(handler):
            self.assertEqual(await pl.sign_read(CID,REF),SIGNED)
            for url in (PUBLIC,REF.replace(CID,"fictional-b"),REF+"?token=x",REF+"#x",
                        REF.replace(BASE,"https://other.invalid"),REF.replace("fixture.pdf","../fictional-b/a.pdf")):
                with self.assertRaises(StudioError):
                    await pl.sign_read(CID,url)
        self.assertEqual(len(seen),1)
        self.assertEqual(seen[0].url.path,f"/storage/v1/object/sign/studio-assets/{PATH}")
        self.assertEqual(seen[0].headers["Authorization"],"Bearer fixture-not-a-secret")

    async def test_wrong_signed_target_and_failure_fail_closed(self):
        for url in (SIGNED.replace(CID,"fictional-b"),SIGNED.replace(BASE,"https://other.invalid"),SIGNED+"#x",SIGNED+"&token=second"):
            with self.transport(lambda req:httpx.Response(200,json={"signedURL":url})):
                with self.assertRaises(StudioError):
                    await pl.sign_read(CID,REF)
        with self.transport(lambda req:httpx.Response(302,headers={"location":"https://other.invalid/"})):
            with self.assertRaises(StudioError):
                await pl.sign_read(CID,REF)

    async def test_response_only_signed_url_and_persistent_reference(self):
        with patch.object(pl,"sign_read",AsyncMock(return_value=SIGNED)) as sign, patch.object(lib,"sb_insert",AsyncMock(side_effect=lambda table,row:row)) as insert:
            r=await lib.add_item(CID,{"kind":"arquivo","mime_type":"application/pdf","url":REF},user_id=UID,author="Fixture",side="cliente")
            self.assertEqual(insert.await_args.args[1]["url"],REF)
            self.assertNotIn("private_file",insert.await_args.args[1])
            self.assertEqual(r["url"],SIGNED)
            self.assertTrue(r["private_file"])
            sign.assert_awaited_once_with(CID,REF)
            # Private reads do not depend on the upload switch.
            with patch.object(pl,"sign_many",AsyncMock(return_value={REF:SIGNED})):
                self.assertEqual((await pl.browser_item(CID,ROW))["url"],SIGNED)
                self.assertEqual(ROW["url"],REF)
                self.assertEqual(await pl.browser_item(CID,{**ROW,"url":PUBLIC}),{**ROW,"url":PUBLIC})

    async def test_bad_registration_does_not_insert(self):
        with patch.object(pl,"sign_read",AsyncMock(side_effect=StudioError("LIBRARY_READ_FAILED"))) as sign, patch.object(lib,"sb_insert",AsyncMock()) as insert:
            for row in ({**ROW,"url":REF.replace(CID,"fictional-b")},{**ROW,"mime_type":"image/png"},{**ROW,"kind":"link"},{**ROW,"kind":"link","url":SIGNED},ROW):
                with self.assertRaises(StudioError):
                    await lib.add_item(CID,row,user_id=UID,author="Fixture",side="cliente")
            with patch.dict("os.environ",{"PRIVATE_LIBRARY_PDF_TENANTS":CID}):
                with self.assertRaises(StudioError):
                    await lib.add_item(CID,{**ROW,"url":PUBLIC},user_id=UID,author="Fixture",side="cliente")
            insert.assert_not_awaited()
            sign.assert_awaited_once_with(CID,REF)

    async def test_private_learning_read_uses_server_credentials_only_on_exact_path(self):
        requests=[]
        def handler(req):
            requests.append(req)
            return httpx.Response(200,content=b"%PDF")
        with self.transport(handler):
            self.assertEqual(await lk._download(CID,REF,10),b"%PDF")
            self.assertEqual(await lk._download(CID,PUBLIC,10),b"%PDF")
            for url in (REF.replace(CID,"fictional-b"),REF.replace(BASE,"https://other.invalid"),SIGNED):
                with self.assertRaises(StudioError):
                    await lk._download(CID,url,10)
            with self.assertRaises(StudioError):
                await lk._download(CID,REF,1)
        self.assertEqual(len(requests),3)
        self.assertEqual(requests[0].headers["Authorization"],"Bearer fixture-not-a-secret")
        self.assertNotIn("Authorization",requests[1].headers)
        self.assertEqual(str(requests[0].url),REF)
        self.assertEqual(str(requests[1].url),PUBLIC)

    async def test_batch_signs_only_requested_paths_and_rejects_mismatch(self):
        import json
        other=REF.replace("fixture.pdf","second.pdf")
        other_path=PATH.replace("fixture.pdf","second.pdf")
        other_signed=SIGNED.replace("fixture.pdf","second.pdf")
        calls=[]
        def handler(req):
            calls.append(json.loads(req.content))
            return httpx.Response(200,json=[
                {"path":other_path,"signedURL":other_signed,"error":None},
                {"path":PATH,"signedURL":SIGNED,"error":None},
            ])
        with self.transport(handler):
            result=await pl.browser_items(CID,[ROW,{**ROW,"url":PUBLIC},{**ROW,"url":other}])
            self.assertEqual([r["url"] for r in result],[SIGNED,PUBLIC,other_signed])
            self.assertEqual(calls,[{"expiresIn":3600,"paths":[PATH,other_path]}])
        for payload in (
            [{"path":PATH,"signedURL":SIGNED,"error":"missing"}],
            [{"path":PATH,"signedURL":SIGNED},{"path":other_path,"signedURL":other_signed}],
            [],
        ):
            with self.transport(lambda req:httpx.Response(200,json=payload)):
                with self.assertRaises(StudioError):
                    await pl.sign_many(CID,[REF])

    async def test_private_response_refuses_inconsistent_row(self):
        with patch.object(pl,"sign_many",AsyncMock()) as sign:
            for row in ({**ROW,"client_id":"fictional-b"},{**ROW,"kind":"link"},{**ROW,"mime_type":"image/jpeg"}):
                with self.assertRaises(StudioError):
                    await pl.browser_item(CID,row)
            sign.assert_not_awaited()


@patch.dict("os.environ", {**ENV,"COMMERCIAL_ENFORCEMENT_TENANTS":""})
class PrivateLibraryHTTPTests(unittest.TestCase):
    def setUp(self):
        self.stack=ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(tenant,"get_user_id_from_bearer",AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant,"sb_get_client_memberships",AsyncMock(return_value=[{"client_id":CID,"role":"viewer"}])))
        async def resolve(uid,requested_client_id=None):
            if requested_client_id != CID:
                raise PermissionError("other tenant")
            return CID
        self.stack.enter_context(patch.object(tenant,"sb_get_client_id_for_user",AsyncMock(side_effect=resolve)))
        self.access=self.stack.enter_context(patch.object(ta,"_member_access",AsyncMock(return_value={"role":"viewer","status":"active","codes":{"calendar.view"}})))
        self.rows=self.stack.enter_context(patch.object(lib,"sb_select",AsyncMock(return_value=[ROW])))
        self.insert=self.stack.enter_context(patch.object(lib,"sb_insert",AsyncMock(side_effect=lambda table,row:{**row,"id":ROW["id"]})))
        self.sign=self.stack.enter_context(patch.object(pl,"sign_read",AsyncMock(return_value=SIGNED)))
        self.batch_sign=self.stack.enter_context(patch.object(pl,"sign_many",AsyncMock(return_value={REF:SIGNED})))
        self.schedule=self.stack.enter_context(patch.object(lk,"schedule"))
        app=FastAPI()
        app.include_router(studio.router)
        app.add_middleware(_RouteContextMiddleware)
        self.client=self.stack.enter_context(TestClient(app))

    def get(self,cid=CID):
        return self.client.get(f"/api/clients/{cid}/studio/library",headers={"Authorization":"Bearer fixture"})

    def test_authorized_list_and_add_keep_contract_and_learning(self):
        r=self.get()
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json()["items"][0]["url"],SIGNED)
        self.assertEqual(r.headers["Cache-Control"],"private, no-store")
        r=self.client.post(f"/api/clients/{CID}/studio/library",json={"kind":"arquivo","mime_type":"application/pdf","url":REF},headers={"Authorization":"Bearer fixture"})
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()["item"]["url"],SIGNED)
        self.assertEqual(self.insert.await_args.args[1]["url"],REF)
        self.schedule.assert_called_once_with(CID,user_id=UID)

    def test_no_membership_or_permission_denied_before_signing(self):
        self.assertEqual(self.get("fictional-b").status_code,403)
        self.access.return_value={"role":"viewer","status":"inactive","codes":{"calendar.view"}}
        self.assertEqual(self.get().status_code,403)
        self.access.return_value={"role":"viewer","status":"active","codes":set()}
        self.assertEqual(self.get().status_code,403)
        self.rows.assert_not_awaited()
        self.sign.assert_not_awaited()
        self.batch_sign.assert_not_awaited()
