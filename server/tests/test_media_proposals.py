import asyncio
import copy
import unittest
from unittest.mock import AsyncMock, patch
from uuid import UUID

import httpx
from fastapi import HTTPException

from routes import meta_ads_publish as routes
from services import media_proposals as service
from services import meta_ad_publisher as meta
from services.studio_calendar import StudioError

ROW = {"id": "11111111-1111-4111-8111-111111111111", "client_id": "tenant-a",
       "updated_at": "2026-12-01T10:00:00+00:00", "status": "rascunho", "proposal_reviews": []}
ACCOUNT = {"act": "act_42", "page_id": "page", "ig_id": "ig", "connection_id": "connection", "currency": "BRL"}
SCOPE = {"sources": [{"source": "paid_media", "commercial": {"state": "available"},
                      "permissions": {"view": True, "module_edit": True}}]}
REFS = {"targeting": {}, "pixel_id": "", "audience_definitions": []}
CAMPAIGN = {"name": "Teste", "daily_budget": 50, "start_date": "2099-01-01", "end_date": "2099-01-07",
            "audience": {"regions": ["São Paulo"]}}
META_PAYLOAD = {**CAMPAIGN, "objective": "trafego", "ad": {
    "image_url": "https://example.test/imagem.png", "link": "https://example.test", "primary_text": "Anúncio",
}}


async def approved(row, payload, account=ACCOUNT):
    candidate = service.review(row, payload, account, "meta", service.ProposalContext(), SCOPE, REFS)
    update = AsyncMock(return_value=[row])
    with patch.object(service, "sb_update", update):
        await service.approve(row, candidate, candidate["version"], "approver")
    return {**row, **update.await_args.kwargs["patch"]}, candidate["version"]


class MediaProposalTests(unittest.IsolatedAsyncioTestCase):
    async def test_links_version_to_budget_account_audience_and_revision(self):
        row, version = await approved(ROW, CAMPAIGN)
        self.assertEqual(row["proposal_reviews"][0]["approved_by"], "approver")
        self.assertEqual(row["proposal_reviews"][0]["snapshot"]["budget"]["planned_total"], 350)
        service.verify(row, CAMPAIGN, ACCOUNT, "meta", version, REFS)
        for changed_row, changed_payload, changed_account in [
            (row, {**CAMPAIGN, "daily_budget": 100}, ACCOUNT),
            (row, {**CAMPAIGN, "audience": {}}, ACCOUNT),
            (row, CAMPAIGN, {**ACCOUNT, "act": "act_other"}),
            ({**row, "updated_at": "2027-12-01T10:00:00Z"}, CAMPAIGN, ACCOUNT),
            ({**row, "client_id": "tenant-b"}, CAMPAIGN, ACCOUNT),
        ]:
            with self.subTest(row=changed_row["client_id"], budget=changed_payload["daily_budget"]):
                with self.assertRaisesRegex(StudioError, "PROPOSAL_CHANGED"):
                    service.verify(changed_row, changed_payload, changed_account, "meta", version, REFS)

    async def test_review_can_exist_without_account_and_needs_no_other_module(self):
        candidate = service.review(ROW, CAMPAIGN, None, "meta", service.ProposalContext(), SCOPE, REFS)
        self.assertFalse(candidate["can_approve"])
        self.assertEqual(candidate["snapshot"]["campaign"], CAMPAIGN)

    async def test_manual_works_for_legacy_draft_but_enrolled_draft_requires_approval(self):
        service.verify({**ROW, "proposal_reviews": None}, CAMPAIGN, ACCOUNT, "meta", None)
        with self.assertRaisesRegex(StudioError, "PROPOSAL_APPROVAL_REQUIRED"):
            service.verify(ROW, CAMPAIGN, ACCOUNT, "meta", None)

    async def test_approval_cas_rejects_losing_concurrent_request(self):
        candidate = service.review(ROW, CAMPAIGN, ACCOUNT, "meta", service.ProposalContext(), SCOPE, REFS)
        with patch.object(service, "sb_update", AsyncMock(side_effect=[[ROW], []])) as update:
            results = await asyncio.gather(*(service.approve(ROW, candidate, candidate["version"], user)
                                             for user in ("first", "second")), return_exceptions=True)
        self.assertEqual(sum(isinstance(item, StudioError) for item in results), 1)
        self.assertEqual(update.await_args.kwargs["filters"]["updated_at"], "eq." + ROW["updated_at"])

    async def test_source_permissions_rechecked_before_execution(self):
        context = service.ProposalContext(sources=["crm"])
        scope = {"sources": [*SCOPE["sources"], {"source": "crm"}]}
        candidate = service.review(ROW, CAMPAIGN, ACCOUNT, "meta", context, scope, REFS)
        with patch.object(service, "sb_update", AsyncMock(return_value=[ROW])) as update:
            await service.approve(ROW, candidate, candidate["version"], "approver")
        row = {**ROW, **update.await_args.kwargs["patch"]}
        with patch.object(service, "evidence", AsyncMock(return_value=SCOPE)):
            with self.assertRaisesRegex(StudioError, "PROPOSAL_NOT_READY"):
                await service.require_execution_scope(row, candidate["version"], "Bearer fixture")

    async def test_wrong_tenant_stops_before_proposal_loader(self):
        with (patch.object(routes, "require_client_role", AsyncMock(side_effect=HTTPException(403))),
              patch.object(service, "current_review", AsyncMock()) as read):
            with self.assertRaises(HTTPException):
                await routes.review_proposal("tenant-b", UUID(ROW["id"]), service.ProposalContext(), "Bearer fixture")
        read.assert_not_awaited()

    async def test_meta_timeout_keeps_claim_and_does_not_create_twice(self):
        payload = meta.clean_payload(META_PAYLOAD)
        row, version = await approved({**ROW, "payload": META_PAYLOAD}, payload)
        current = copy.deepcopy(row)

        async def update(_table, *, filters, patch):
            if "status" in filters and filters["status"] != "eq." + current["status"]:
                return []
            current.update(patch)
            return [dict(current)]

        with (patch.object(meta, "_draft", AsyncMock(side_effect=lambda *_: dict(current))),
              patch.object(meta, "_context", AsyncMock(return_value={**ACCOUNT, "token": "fixture"})),
              patch.object(meta, "proposal_account_currency", AsyncMock(return_value="BRL")),
              patch.object(meta, "proposal_reference_snapshot", AsyncMock(return_value=REFS)),
              patch.object(meta, "sb_update", AsyncMock(side_effect=update)),
              patch.object(meta, "_graph", AsyncMock(side_effect=httpx.ReadTimeout("timeout"))) as graph):
            with self.assertRaisesRegex(StudioError, "AD_PUBLICATION_UNCERTAIN"):
                await meta.publish("tenant-a", ROW["id"], proposal_version=version)
            with self.assertRaisesRegex(StudioError, "AD_PUBLICATION_IN_PROGRESS"):
                await meta.publish("tenant-a", ROW["id"], proposal_version=version)
        self.assertEqual(current["status"], "publicando")
        graph.assert_awaited_once()

    async def test_completed_version_replay_does_not_contact_provider(self):
        row, version = await approved({**ROW, "payload": META_PAYLOAD}, meta.clean_payload(META_PAYLOAD))
        with (patch.object(meta, "_draft", AsyncMock(return_value={**row, "status": "publicada", "meta_ids": {"campaign_id": "confirmed"}})),
              patch.object(meta, "_context", AsyncMock()) as account):
            result = await meta.publish("tenant-a", ROW["id"], proposal_version=version)
        self.assertEqual(result["status"], "publicada")
        account.assert_not_awaited()

    async def test_meta_concurrent_claim_has_one_winner(self):
        payload = meta.clean_payload(META_PAYLOAD)
        row, version = await approved({**ROW, "payload": META_PAYLOAD}, payload)
        claimed = False

        async def update(_table, *, filters, patch):
            nonlocal claimed
            if filters.get("status") == "eq.rascunho":
                if claimed:
                    return []
                claimed = True
            return [row]

        with (patch.object(meta, "_draft", AsyncMock(return_value=row)),
              patch.object(meta, "_context", AsyncMock(return_value={**ACCOUNT, "token": "fixture"})),
              patch.object(meta, "proposal_account_currency", AsyncMock(return_value="BRL")),
              patch.object(meta, "proposal_reference_snapshot", AsyncMock(return_value=REFS)),
              patch.object(meta, "sb_update", AsyncMock(side_effect=update)),
              patch.object(meta, "_graph", AsyncMock(side_effect=httpx.ReadTimeout("timeout"))) as graph):
            outcomes = await asyncio.gather(*(meta.publish("tenant-a", ROW["id"], proposal_version=version)
                                              for _ in range(2)), return_exceptions=True)
        self.assertCountEqual([outcome.code for outcome in outcomes],
                              ["AD_PUBLICATION_UNCERTAIN", "AD_PUBLICATION_IN_PROGRESS"])
        graph.assert_awaited_once()

    async def test_versioned_currency_must_be_verified_and_stay_brl(self):
        for currency in (None, "USD"):
            account = {**ACCOUNT, "currency": currency}
            candidate = service.review(ROW, CAMPAIGN, account, "meta", service.ProposalContext(), SCOPE, REFS)
            self.assertFalse(candidate["can_approve"])
        row, version = await approved(ROW, CAMPAIGN)
        with self.assertRaisesRegex(StudioError, "PROPOSAL_CURRENCY_UNSUPPORTED"):
            service.verify(row, CAMPAIGN, {**ACCOUNT, "currency": "USD"}, "meta", version, REFS)

    async def test_final_success_requires_matching_persisted_ids(self):
        ids = {"campaign_id": "123", "adset_id": "456"}
        published = {**ROW, "status": "publicada", "meta_ids": ids}
        self.assertEqual(service.confirm_publication([published], ROW, ids), published)
        for rows in ([], [ROW], [{**published, "client_id": "other"}],
                     [{**published, "meta_ids": {"campaign_id": "999"}}]):
            with self.subTest(rows=rows):
                with self.assertRaisesRegex(StudioError, "AD_PUBLICATION_UNCERTAIN"):
                    service.confirm_publication(rows, ROW, ids)

    async def test_replay_without_persisted_campaign_id_is_uncertain(self):
        row, version = await approved(ROW, CAMPAIGN)
        with self.assertRaisesRegex(StudioError, "AD_PUBLICATION_UNCERTAIN"):
            service.completed({**row, "status": "publicada"}, version)

    async def test_edit_scope_and_unknown_commercial_state_fail_closed(self):
        for scope in (
            {"sources": [{"source": "paid_media", "commercial": {"state": "unknown"}, "permissions": {"module_edit": True}}]},
            {"sources": [{"source": "paid_media", "commercial": {"state": "available"}, "permissions": {"module_edit": False}}]},
        ):
            candidate = service.review(ROW, CAMPAIGN, ACCOUNT, "meta", service.ProposalContext(), scope, REFS)
            self.assertFalse(candidate["can_approve"])
            row, version = await approved(ROW, CAMPAIGN)
            with patch.object(service, "evidence", AsyncMock(return_value=scope)):
                with self.assertRaisesRegex(StudioError, "PROPOSAL_NOT_READY"):
                    await service.require_execution_scope(row, version, "Bearer fixture")

    async def test_recover_only_durable_receipt_audits_actor_and_never_calls_provider(self):
        payload = meta.clean_payload(META_PAYLOAD)
        row, version = await approved({**ROW, "payload": META_PAYLOAD}, payload)
        claim = service.execution_claim(version)
        row = {**row, "status": "publicando", "proposal_execution": claim}
        ids = {"campaign_id": "campaign", "ad_account_id": "act_42", "adset_id": "set",
               "ad_ids": ["ad"], "creative_ids": ["creative"]}
        async def update(_table, *, filters, patch):
            return [{**row, **patch}]
        with patch.object(meta, "_graph", AsyncMock()) as graph:
            receipt = await service.persist_receipt(AsyncMock(side_effect=update), row, claim, ids)
            self.assertTrue(service.recovery_available(receipt))
            with patch.object(service, "evidence", AsyncMock(return_value=SCOPE)), patch.object(
                service, "sb_update", AsyncMock(side_effect=lambda _table, *, filters, patch: [{**receipt, **patch}])
            ) as save:
                result = await service.reconcile(receipt, "Bearer fixture", "operator")
                self.assertEqual(result["status"], "publicada")
                self.assertEqual(result["proposal_execution"]["reconciled_by"], "operator")
                self.assertEqual(save.await_args.kwargs["filters"]["proposal_execution->>token"], f"eq.{claim['token']}")
            graph.assert_not_awaited()
        for blocked in (row, {**receipt, "meta_ids": {}}, {**receipt, "proposal_execution": {**receipt["proposal_execution"], "version": "stale"}}):
            with patch.object(service, "sb_update", AsyncMock()) as save:
                with self.assertRaisesRegex(StudioError, "PROPOSAL_RECOVERY_UNAVAILABLE"):
                    await service.reconcile(blocked, "Bearer fixture", "operator")
                save.assert_not_awaited()

    async def test_reconcile_denied_before_draft_read(self):
        with patch.object(routes, "require_client_role", AsyncMock(side_effect=HTTPException(403))), patch.object(
            meta, "_draft", AsyncMock()
        ) as read:
            with self.assertRaises(HTTPException):
                await routes.reconcile_proposal("tenant-b", UUID(ROW["id"]), "Bearer fixture")
            read.assert_not_awaited()

    async def test_meta_claim_includes_new_token_and_version(self):
        payload = meta.clean_payload(META_PAYLOAD)
        row, version = await approved({**ROW, "payload": META_PAYLOAD}, payload)
        with (patch.object(meta, "_draft", AsyncMock(return_value=row)), patch.object(
            meta, "_context", AsyncMock(return_value={**ACCOUNT, "token": "fixture"})
        ), patch.object(meta, "proposal_account_currency", AsyncMock(return_value="BRL")),
              patch.object(meta, "proposal_reference_snapshot", AsyncMock(return_value=REFS)), patch.object(
            meta, "sb_update", AsyncMock(return_value=[])
        ) as update, patch.object(meta, "_graph", AsyncMock()) as graph):
            with self.assertRaisesRegex(StudioError, "AD_PUBLICATION_IN_PROGRESS"):
                await meta.publish("tenant-a", ROW["id"], proposal_version=version)
            claim = update.await_args.kwargs["patch"]["proposal_execution"]
            self.assertEqual(claim["version"], version)
            self.assertEqual(claim["state"], "running")
            self.assertTrue(claim["token"])
            graph.assert_not_awaited()

    async def test_reference_changes_invalidate_approval(self):
        row, version = await approved(ROW, CAMPAIGN)
        with self.assertRaisesRegex(StudioError, "PROPOSAL_CHANGED"):
            service.verify(row, CAMPAIGN, ACCOUNT, "meta", version, {**REFS, "pixel_id": "changed"})

    async def test_asset_hash_uses_only_own_storage_and_rejects_redirects(self):
        import hashlib
        from unittest.mock import MagicMock
        base = "https://storage.example.test"
        url = base + "/storage/v1/object/public/ig-media/studio-art/tenant-a/nova/a.jpg"
        payload = meta.clean_payload({**META_PAYLOAD, "ad": {**META_PAYLOAD["ad"], "image_url": url}})
        def client_for(content, status=200):
            response = MagicMock(status_code=status, headers={"content-type": "image/jpeg"})
            async def chunks(**kwargs):
                yield content
            response.aiter_bytes = chunks
            stream = AsyncMock()
            stream.__aenter__.return_value = response
            http = MagicMock()
            http.stream.return_value = stream
            context = AsyncMock()
            context.__aenter__.return_value = http
            return context, http
        with patch.dict("os.environ", {"SUPABASE_URL": base, "IG_MEDIA_BUCKET": "ig-media"}):
            retained = {}
            context, http = client_for(b"approved-image")
            with patch.object(meta.httpx, "AsyncClient", return_value=context) as factory:
                refs = await meta._proposal_assets(payload, "tenant-a", retained)
                self.assertEqual(refs[url]["sha256"], hashlib.sha256(b"approved-image").hexdigest())
                self.assertEqual(retained[url][0], b"approved-image")
                self.assertFalse(factory.call_args.kwargs["follow_redirects"])
                http.stream.assert_called_once_with("GET", url)
            context, _ = client_for(b"changed-image")
            with patch.object(meta.httpx, "AsyncClient", return_value=context):
                changed = await meta._proposal_assets(payload, "tenant-a")
            self.assertNotEqual(changed, refs)
            for bad in (url.replace("/tenant-a/", "/tenant-b/"), url.replace("storage.example.test", "localhost"),
                        url.replace("/nova/", "/../"), url + "?token=x"):
                candidate = meta.clean_payload({**META_PAYLOAD, "ad": {**META_PAYLOAD["ad"], "image_url": bad}})
                context, http = client_for(b"no")
                with patch.object(meta.httpx, "AsyncClient", return_value=context):
                    with self.assertRaisesRegex(StudioError, "PROPOSAL_ASSET_UNVERIFIED"):
                        await meta._proposal_assets(candidate, "tenant-a")
                    http.stream.assert_not_called()
            context, _ = client_for(b"redirect", status=302)
            with patch.object(meta.httpx, "AsyncClient", return_value=context):
                with self.assertRaisesRegex(StudioError, "PROPOSAL_ASSET_UNVERIFIED"):
                    await meta._proposal_assets(payload, "tenant-a")

    async def test_meta_versioned_uses_verified_bytes_and_durable_receipt(self):
        payload = meta.clean_payload(META_PAYLOAD)
        row, version = await approved({**ROW, "payload": META_PAYLOAD}, payload)
        current = copy.deepcopy(row)
        async def references(*args, retain=None, **kwargs):
            retain[META_PAYLOAD["ad"]["image_url"]] = (b"approved", "image/jpeg")
            return REFS
        async def update(_table, *, filters, patch):
            current.update(copy.deepcopy(patch))
            return [copy.deepcopy(current)]
        async def graph(method, path, **kwargs):
            return {"id": path.split("/")[-1]}
        image = AsyncMock(return_value="image-hash")
        with (patch.object(meta, "_draft", AsyncMock(return_value=row)),
              patch.object(meta, "_context", AsyncMock(return_value={**ACCOUNT, "token": "fixture"})),
              patch.object(meta, "proposal_account_currency", AsyncMock(return_value="BRL")),
              patch.object(meta, "proposal_reference_snapshot", AsyncMock(side_effect=references)),
              patch.object(meta, "sb_update", AsyncMock(side_effect=update)),
              patch.object(meta, "_graph", AsyncMock(side_effect=graph)),
              patch.object(meta, "_image_hash", image)):
            result = await meta.publish("tenant-a", ROW["id"], proposal_version=version)
        self.assertEqual(result["status"], "publicada")
        self.assertEqual(current["proposal_execution"]["state"], "confirmed")
        image.assert_awaited_once_with("act_42", META_PAYLOAD["ad"]["image_url"], "fixture", verified=b"approved")

    async def test_failed_reference_check_does_not_enroll_legacy(self):
        row = {**ROW, "payload": META_PAYLOAD, "proposal_reviews": None, "proposal_execution": None}
        with (patch.object(meta, "_draft", AsyncMock(return_value=row)),
              patch.object(meta, "_context", AsyncMock(return_value={**ACCOUNT, "token": "fixture"})),
              patch.object(meta, "proposal_account_currency", AsyncMock(return_value="BRL")),
              patch.object(meta, "proposal_reference_snapshot", AsyncMock(side_effect=StudioError("PROPOSAL_ASSET_UNVERIFIED"))),
              patch.object(service, "evidence", AsyncMock(return_value=SCOPE)),
              patch.object(service, "sb_update", AsyncMock()) as update):
            _, candidate = await service.current_review("tenant-a", ROW["id"], "meta", "Bearer fixture",
                                                         service.ProposalContext(), enroll=True)
        self.assertFalse(candidate["can_approve"])
        self.assertFalse(candidate["enrolled"])
        update.assert_not_awaited()
