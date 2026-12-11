from datetime import date
from unittest import TestCase
from copy import deepcopy
from services.rede_shopping_executive import scenario, ORGANIZATION_ID, SHOP1, SHOP2

MONTH=date(2026,12,1)
BASE={"organization_id":ORGANIZATION_ID,"month":"2026-12","clients":[
    {"client_id":SHOP1,"name":"Shopping 1","status":"active","metrics":{}},
    {"client_id":SHOP2,"name":"Shopping 2","status":"active","metrics":{}},
]}

class DemoExecutiveTests(TestCase):
    def test_demo_reconciles_using_real_calculator(self):
        original=deepcopy(BASE)
        result=scenario(original,MONTH)
        self.assertEqual(original,BASE)
        finance=result["demo_finance"]
        self.assertEqual(finance["management_model"],"network")
        self.assertIsNone(finance["external_revenue_cents"])
        self.assertEqual(finance["portfolio_direct_cost_cents"],3100000)
        self.assertIsNone(finance["external_contribution_cents"])
        self.assertIsNone(finance["external_margin_bps"])
        self.assertEqual(finance["unique_allocated_workers"],8)
        a,b=finance["companies"]
        self.assertEqual((a["team_size"],a["fte_bps"],a["margin_bps"]),(5,25000,None))
        self.assertEqual((b["team_size"],b["fte_bps"],b["margin_bps"]),(8,55000,None))
        self.assertEqual([a["planned_work_count"],b["planned_work_count"]],[50,45])
        self.assertEqual([len(a["team"]),len(b["team"])],[5,8])
        self.assertEqual(sum(d["allocated_cost_cents"] for d in a["departments"]),1000000)
        self.assertEqual(sum(d["allocated_cost_cents"] for d in b["departments"]),2000000)
        self.assertEqual(sum(i["amount_cents"] for i in b["other_direct_cost_items"]),100000)
        self.assertEqual(a["team"][0]["name"],"Mariana")
        self.assertEqual(sum(c["metrics"]["media_spend_cents"] for c in result["clients"]),9000000)
        self.assertEqual(sum(c["metrics"]["registered_deliveries"] for c in result["clients"]),115)
        self.assertEqual(sum(c["metrics"]["registered_client_requests"] for c in result["clients"]),25)
        self.assertTrue(all(c["metrics"]["coverage"]=="demo" for c in result["clients"]))

    def test_exact_org_and_scope_only(self):
        variants=[{**BASE,"organization_id":"other"},{**BASE,"month":"2026-11"},
                  {**BASE,"clients":BASE["clients"][:1]},
                  {**BASE,"clients":[BASE["clients"][0],BASE["clients"][0]]},
                  {**BASE,"clients":[BASE["clients"][0],{**BASE["clients"][1],"status":"inactive"}]},
                  {**BASE,"clients":[BASE["clients"][0],{**BASE["clients"][1],"client_id":"real"}]},
                  {**BASE,"clients":[*BASE["clients"],{"client_id":"real","status":"active"}]}]
        for result in variants:
            self.assertIs(scenario(result,MONTH),result)
            self.assertNotIn("demo_finance",result)

    def test_demo_months_are_deterministic_and_reconcile(self):
        nov = date(2026,11,1)
        base={**BASE,"month":"2026-11"}
        r=scenario(base,nov)
        self.assertEqual(r,scenario(base,nov))
        self.assertNotEqual(r["demo_finance"]["portfolio_direct_cost_cents"],scenario(BASE,MONTH)["demo_finance"]["portfolio_direct_cost_cents"])
        self.assertEqual(sum(x["metrics"]["media_spend_cents"] for x in r["clients"]),r["demo_finance"]["portfolio_media_spend_cents"])
        for row in r["demo_finance"]["companies"]:
            self.assertEqual(sum(d["allocated_cost_cents"] for d in row["departments"]),row["team_cost_cents"])
