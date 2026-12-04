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
                      "permissions": {"view": True}}]}
CAMPAIGN = {"name": "Teste", "daily_budget": 50, "start_date": "2099-01-01", "end_date": "2099-01-07",
            "audience": {"regions": ["São Paulo"]}}
META_PAYLOAD = {**CAMPAIGN, "objective": "trafego", "ad": {
    "image_url": "https://example.test/imagem.png", "link": "https://example.test", "primary_text": "Anúncio",
}}


async def approved(row, payload, account=ACCOUNT):
    candidate = service.review(row, payload, account, "meta", service.ProposalContext(), SCOPE)
    update = AsyncMock(return_value=[row])
    with patch.object(service, "sb_update", update):
        await service.approve(row, candidate, candidate["version"], "approver")
    return {**row, **update.await_args.kwargs["patch"]}, candidate["version"]


class MediaProposalTests(unittest.IsolatedAsyncioTestCase):
    async def test_links_version_to_budget_account_audience_and_revision(self):
        row, version = await approved(ROW, CAMPAIGN)
        self.assertEqual(row["proposal_reviews"][0]["approved_by"], "approver")
        self.assertEqual(row["proposal_reviews"][0]["snapshot"]["budget"]["planned_total"], 350)
        service.verify(row, CAMPAIGN, ACCOUNT, "meta", version)
        for changed_row, changed_payload, changed_account in [
            (row, {**CAMPAIGN, "daily_budget": 100}, ACCOUNT),
            (row, {**CAMPAIGN, "audience": {}}, ACCOUNT),
            (row, CAMPAIGN, {**ACCOUNT, "act": "act_other"}),
            ({**row, "updated_at": "2027-12-01T10:00:00Z"}, CAMPAIGN, ACCOUNT),
            ({**row, "client_id": "tenant-b"}, CAMPAIGN, ACCOUNT),
        ]:
            with self.subTest(row=changed_row["client_id"], budget=changed_payload["daily_budget"]):
                with self.assertRaisesRegex(StudioError, "PROPOSAL_CHANGED"):
                    service.verify(changed_row, changed_payload, changed_account, "meta", version)

    async def test_review_can_exist_without_account_and_needs_no_other_module(self):
        candidate = service.review(ROW, CAMPAIGN, None, "meta", service.ProposalContext(), SCOPE)
        self.assertFalse(candidate["can_approve"])
        self.assertEqual(candidate["snapshot"]["campaign"], CAMPAIGN)

    async def test_manual_works_for_legacy_draft_but_enrolled_draft_requires_approval(self):
        service.verify({**ROW, "proposal_reviews": None}, CAMPAIGN, ACCOUNT, "meta", None)
        with self.assertRaisesRegex(StudioError, "PROPOSAL_APPROVAL_REQUIRED"):
            service.verify(ROW, CAMPAIGN, ACCOUNT, "meta", None)

    async def test_approval_cas_rejects_losing_concurrent_request(self):
        candidate = service.review(ROW, CAMPAIGN, ACCOUNT, "meta", service.ProposalContext(), SCOPE)
        with patch.object(service, "sb_update", AsyncMock(side_effect=[[ROW], []])) as update:
            results = await asyncio.gather(*(service.approve(ROW, candidate, candidate["version"], user)
                                             for user in ("first", "second")), return_exceptions=True)
        self.assertEqual(sum(isinstance(item, StudioError) for item in results), 1)
        self.assertEqual(update.await_args.kwargs["filters"]["updated_at"], "eq." + ROW["updated_at"])

    async def test_source_permissions_rechecked_before_execution(self):
        context = service.ProposalContext(sources=["crm"])
        scope = {"sources": [*SCOPE["sources"], {"source": "crm"}]}
        candidate = service.review(ROW, CAMPAIGN, ACCOUNT, "meta", context, scope)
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
            candidate = service.review(ROW, CAMPAIGN, account, "meta", service.ProposalContext(), SCOPE)
            self.assertFalse(candidate["can_approve"])
        row, version = await approved(ROW, CAMPAIGN)
        with self.assertRaisesRegex(StudioError, "PROPOSAL_CURRENCY_UNSUPPORTED"):
            service.verify(row, CAMPAIGN, {**ACCOUNT, "currency": "USD"}, "meta", version)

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
