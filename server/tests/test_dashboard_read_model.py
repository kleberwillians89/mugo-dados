"""Read bridge: no service bearer, no arbitrary tables or tenant leakage."""
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from routes import dashboard_read_model as route
from services import commercial_access as commercial

URL="/api/clients/a/dashboard/read-model/"
DATES="?start=2026-11-01&end=2026-11-30"

class DashboardReadModelTests(unittest.TestCase):
    def setUp(self):
        app=FastAPI()
        app.include_router(route.router)
        self.client=TestClient(app)
        self.auth={"Authorization":"Bearer fixture"}
        self.patches=[
            patch.object(route.auth,"_decode_jwt_claims_no_verify",return_value={"role":"authenticated"}),
            patch.object(route,"require_client_read",AsyncMock(return_value="a")),
            patch.object(route.ig_supabase,"_env",return_value="fixture-public-key"),
            patch.object(route.ig_supabase,"_request",AsyncMock(return_value=[])),
        ]
        self.decode,self.guard,self.env,self.request=[p.start() for p in self.patches]
        for p in self.patches:self.addCleanup(p.stop)
        self.addCleanup(self.client.close)

    def get(self,resource="daily",query=DATES,headers=None):
        return self.client.get(URL+resource+query,headers=self.auth if headers is None else headers)

    def test_fixed_projections_period_order_and_pagination(self):
        for resource,(table,columns,order) in route.RESOURCES.items():
            with self.subTest(resource=resource):
                self.request.return_value=[{"client_id":"a","unexpected_secret":"not projected"}]
                result=self.get(resource,DATES+"&offset=1000&limit=500")
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.json(),{"rows":[{"client_id":"a"}]})
                self.assertEqual(result.headers["Cache-Control"],"private, no-store")
                args,kw=self.request.call_args
                self.assertEqual(args,("GET","/"+table))
                self.assertEqual(kw["headers"],{"Authorization":"Bearer fixture","apikey":"fixture-public-key"})
                self.assertEqual(kw["params"]["select"],columns)
                self.assertEqual(kw["params"]["client_id"],"eq.a")
                self.assertEqual(kw["params"]["order"],order)
                self.assertEqual(kw["params"]["offset"],"1000")
                self.assertEqual(kw["params"]["limit"],"500")
                if resource=="sources":self.assertNotIn("and",kw["params"])
                else:self.assertEqual(kw["params"]["and"],"(metric_date.gte.2026-11-01,metric_date.lte.2026-11-30)")
        self.assertTrue(route.RESOURCES["products"][2].endswith("variant.asc"))

    def test_no_token_or_privileged_role(self):
        self.assertEqual(self.get(headers={}).status_code,401)
        self.decode.return_value={"role":"service_role"}
        self.assertEqual(self.get().status_code,401)
        self.guard.assert_not_awaited()
        self.request.assert_not_awaited()

    def test_denied_tenant_and_canonical_mismatch(self):
        self.guard.side_effect=HTTPException(403,"denied")
        self.assertEqual(self.get().status_code,403)
        self.guard.side_effect=None
        self.guard.return_value="b"
        self.assertEqual(self.get().status_code,403)
        self.request.assert_not_awaited()

    def test_missing_public_key_no_privileged_fallback(self):
        self.env.return_value=""
        self.assertEqual(self.get().status_code,503)
        self.request.assert_not_awaited()

    def test_invalid_resource_date_and_bounds(self):
        self.assertEqual(self.get("client_memberships").status_code,404)
        self.assertEqual(self.get(query="?start=2026-11-30&end=2026-11-01").status_code,400)
        self.assertEqual(self.get(query=DATES+"&limit=1001").status_code,422)
        self.assertEqual(self.get(query=DATES+"&offset=-1").status_code,422)
        self.request.assert_not_awaited()

    def test_foreign_or_malformed_response_fails_closed(self):
        for rows in ([{"client_id":"b"}],None,{},[{"client_id":"a"}]*1001):
            self.request.return_value=rows
            self.assertEqual(self.get().status_code,502)
        self.request.return_value=[]
        self.assertEqual(self.get().json(),{"rows":[]})

    def test_route_is_not_allowed_for_independent_pilot(self):
        self.assertFalse(any(key[1]=="/api/clients/{client_id}/dashboard/read-model/{resource}" for key in commercial.REVIEWED_ROUTES))
        from app import app
        self.assertIn("/api/clients/{client_id}/dashboard/read-model/{resource}",app.openapi()["paths"])
