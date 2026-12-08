"""Commercial authorization of existing order and customer read routes."""
import unittest
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import app as backend
from routes import customers, fbits, shopify, sales_origin
from services import tenant, team_access as ta
from services import fbits_reporting, fbits_official_kpis

CID = "fictional-a"
UID = "fixture-user"
STATE = {"client_id": CID, "configured": True, "membership_guard_enabled": True,
         "operation_mode": "independent", "module_keys": ["ecommerce", "crm"]}
MEMBER = {"role": "viewer", "status": "active",
          "codes": {"ecommerce.view", "customers.view"}}
ECOM = {
    "/api/fbits/dashboard": "build_fbits_summary",
    "/api/fbits/orders/summary": "build_fbits_summary",
    "/api/fbits/orders": "build_fbits_orders_report",
    "/api/shopify/customers": "build_shopify_customers_report",
}
CRM = {"/api/customers": "list_customers", "/api/customers/opaque-fixture": "get_customer"}
ROUTES = {**ECOM, **CRM}


class CommerceCRMAccess(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.dict("os.environ", {"COMMERCIAL_ENFORCEMENT_TENANTS": CID}))
        self.stack.enter_context(patch.object(tenant, "get_user_id_from_bearer", AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("api_support.get_user_id_from_bearer", AsyncMock(return_value=UID)))
        self.stack.enter_context(patch("services.platform_admin.is_platform_admin", AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant, "_has_agency_admin_membership", AsyncMock(return_value=False)))
        self.stack.enter_context(patch.object(tenant, "sb_get_client_memberships", AsyncMock(return_value=[{"client_id": CID, "role": "viewer"}])))

        async def resolve(uid, requested_client_id=None):
            if requested_client_id != CID:
                raise PermissionError("other tenant")
            return CID

        self.stack.enter_context(patch.object(tenant, "sb_get_client_id_for_user", AsyncMock(side_effect=resolve)))
        self.member = self.stack.enter_context(patch.object(ta, "_member_access", AsyncMock(return_value=MEMBER)))
        self.contract = self.stack.enter_context(patch("services.tenant_commercial_config.get_configuration", AsyncMock(return_value=STATE)))
        self.connection = self.stack.enter_context(patch.object(shopify, "resolve_shopify_connection_context",
            AsyncMock(return_value=SimpleNamespace(shop_domain="fixture.invalid", connection_id="fixture-connection"))))
        self.loaders = {}
        for module, names in (
            (fbits, {"build_fbits_summary", "build_fbits_orders_report"}),
            (shopify, {"build_shopify_customers_report", "build_shopify_report"}),
            (customers, {"list_customers", "get_customer"}),
            (sales_origin, {"build_sales_by_origin"}),
        ):
            for name in names:
                self.loaders[name] = self.stack.enter_context(patch.object(module, name, AsyncMock(return_value={"ok": True, "client_id": CID})))
        self.sync = self.stack.enter_context(patch.object(fbits, "sync_fbits_connection", AsyncMock()))
        self.client = self.stack.enter_context(TestClient(backend.app))

    def get(self, path, cid=CID, **params):
        return self.client.get(path.replace(CID, cid), params={"client_id": cid, **params},
                               headers={"Authorization": "Bearer fixture"})

    def assert_no_reads(self):
        self.connection.assert_not_awaited()
        for loader in self.loaders.values():
            loader.assert_not_awaited()
        self.sync.assert_not_awaited()

    def test_six_exact_routes_preserve_payload_and_canonical_tenant(self):
        for path, loader in ROUTES.items():
            with self.subTest(path=path):
                result = self.get(path)
                self.assertEqual(result.status_code, 200, result.text)
                self.assertEqual(result.json(), {"ok": True, "client_id": CID})
                self.assertEqual(self.loaders[loader].await_args.kwargs["client_id"], CID)
        self.assertEqual(self.connection.await_args.args[0], CID)
        self.assertEqual(self.connection.await_args.kwargs["required_scopes"], ("read_orders", "read_customers"))
        self.assertEqual(self.loaders["build_shopify_customers_report"].await_args.kwargs["shop_domain"], "fixture.invalid")
        self.assertEqual(self.loaders["get_customer"].await_args.kwargs["customer_id"], "opaque-fixture")
        self.sync.assert_not_awaited()

    def test_ecommerce_contract_does_not_grant_crm(self):
        self.contract.return_value = {**STATE, "module_keys": ["ecommerce"]}
        for path in ECOM:
            self.assertEqual(self.get(path).status_code, 200, path)
        for path in CRM:
            self.assertEqual(self.get(path).status_code, 403, path)
        for name in CRM.values():
            self.loaders[name].assert_not_awaited()

    def test_crm_contract_does_not_grant_ecommerce_screen(self):
        self.contract.return_value = {**STATE, "module_keys": ["crm"]}
        for path in CRM:
            self.assertEqual(self.get(path).status_code, 200, path)
        for path in ECOM:
            self.assertEqual(self.get(path).status_code, 403, path)
        self.connection.assert_not_awaited()
        for name in ECOM.values():
            self.loaders[name].assert_not_awaited()

    def test_email_marketing_shared_permission_does_not_grant_crm(self):
        self.contract.return_value = {**STATE, "module_keys": ["email_marketing"]}
        self.member.return_value = {**MEMBER, "codes": {"customers.view", "customers.edit"}}
        for path in ROUTES:
            self.assertEqual(self.get(path).status_code, 403, path)
        self.assert_no_reads()

    def test_separate_individual_rights(self):
        for code, allowed in (("ecommerce.view", ECOM), ("customers.view", CRM)):
            self.member.return_value = {**MEMBER, "codes": {code}}
            for path in ROUTES:
                self.assertEqual(self.get(path).status_code, 200 if path in allowed else 403, path)

    def test_denials_precede_sources(self):
        for member in (None, {**MEMBER, "status": "inactive"}, {**MEMBER, "codes": set()}):
            self.member.return_value = member
            for path in ROUTES:
                self.assertEqual(self.get(path).status_code, 403, path)
        self.member.return_value = MEMBER
        for path in ROUTES:
            self.assertEqual(self.get(path, "fictional-b").status_code, 403, path)
        self.contract.side_effect = RuntimeError("unavailable")
        for path in ROUTES:
            self.assertEqual(self.get(path).status_code, 503, path)
        self.assert_no_reads()

    def test_foreign_connection_refused_by_existing_resolver(self):
        from services.integration_errors import IntegrationError
        self.connection.side_effect = IntegrationError("Connection not found", status_code=404,
                                                       code="SHOPIFY_CONNECTION_NOT_FOUND", provider="shopify")
        response = self.get("/api/shopify/customers", connection_id="foreign-connection")
        self.assertEqual(response.status_code, 404, response.text)
        self.connection.assert_awaited_once_with(CID, connection_id="foreign-connection", required_scopes=("read_orders", "read_customers"))
        self.loaders["build_shopify_customers_report"].assert_not_awaited()

    def test_unreviewed_report_cross_sources_diagnostics_and_sync_stay_denied(self):
        for path in ("/api/shopify/report", "/api/shopify/debug/recent-orders",
                     f"/api/clients/{CID}/sales-by-origin"):
            self.assertEqual(self.get(path).status_code, 403, path)
        self.assertEqual(self.get("/api/fbits/debug/orders").status_code, 410)
        response = self.client.post("/api/fbits/sync", params={"client_id": CID},
                                    headers={"Authorization": "Bearer fixture"})
        self.assertEqual(response.status_code, 403, response.text)
        self.assert_no_reads()

    def test_legacy_unchanged(self):
        with patch.dict("os.environ", {"COMMERCIAL_ENFORCEMENT_TENANTS": ""}):
            for path in ROUTES:
                self.assertEqual(self.get(path).status_code, 200, path)
        self.contract.assert_not_awaited()


class FbitsReadBoundary(unittest.TestCase):
    def test_read_uses_persisted_official_data_not_provider_refresh(self):
        # The imported alias is deliberate: never replace it by the live loader.
        self.assertIs(fbits_reporting.fetch_official_kpis, fbits_official_kpis.read_persisted_official_kpis)
