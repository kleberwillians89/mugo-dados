from datetime import date
import unittest
from uuid import UUID
from pydantic import ValidationError
from services.organization_finance import Allocation, WorkerCost, ClientCost, MonthlyFinance, allocate_cents, calculate_month

A=UUID("10000000-0000-4000-8000-000000000001")
B=UUID("10000000-0000-4000-8000-000000000002")
def a(cid,bps):return Allocation(client_id=cid,basis_points=bps)
def w(uid=A,cost=750000,alloc=(),**kw):
    return WorkerCost(user_id=uid,kind="employee",total_cost_cents=cost,allocations=list(alloc),**kw)
def c(cid,fee=500000,other=0,**kw):
    return ClientCost(client_id=cid,fee_cents=fee,other_direct_cost_cents=other,**kw)
def calc(workers,companies,reviewed=True,ids=None):
    return calculate_month(MonthlyFinance(month=date(2026,12,1),roster_reviewed=reviewed,workers=workers,companies=companies),
                           company_ids=set(ids if ids is not None else [x.client_id for x in companies]),worker_ids={A,B})

class FinanceTests(unittest.TestCase):
    def test_shared_employee_and_unallocated_cost(self):
        r=calc([w(alloc=[a("roove",5000),a("ruah",3000),a("mugo",1000)])],
               [c("roove"),c("ruah"),c("mugo",None,kind="internal")])
        rows={x["client_id"]:x for x in r["companies"]}
        self.assertEqual(rows["roove"]["team_cost_cents"],375000)
        self.assertEqual(rows["ruah"]["team_cost_cents"],225000)
        self.assertEqual(rows["mugo"]["team_cost_cents"],75000)
        self.assertEqual(r["unallocated_cost_cents"],75000)
        self.assertEqual(r["unique_allocated_workers"],1)
        self.assertEqual(rows["roove"]["margin_bps"],2500)
        self.assertEqual(r["external_contribution_cents"],400000)
        self.assertEqual(r["internal_direct_cost_cents"],75000)
        self.assertIsNone(rows["mugo"]["margin_bps"])
    def test_rounding_preserves_every_cent(self):
        for cost in range(1,100):
            r=allocate_cents(cost,[a("a",3333),a("b",3333),a("c",3333)])
            self.assertEqual(sum(r.values()),cost)
            self.assertGreaterEqual(r[None],0)
        self.assertEqual(allocate_cents(1,[a("a",5000),a("b",5000)])["a"],1)
    def test_missing_cost_is_not_zero(self):
        r=calc([w(cost=None,alloc=[a("x",10000)])],[c("x")])
        self.assertIsNone(r["companies"][0]["team_cost_cents"])
        self.assertIsNone(r["external_contribution_cents"])
        self.assertEqual(r["companies"][0]["unknown_cost_workers"],1)
    def test_roster_review_required(self):
        r=calc([], [c("x")],reviewed=False)
        self.assertIsNone(r["companies"][0]["margin_bps"])
    def test_explicit_zero_not_missing(self):
        r=calc([w(cost=0,alloc=[a("x",10000)])],[c("x",0)])
        self.assertEqual(r["companies"][0]["contribution_cents"],0)
        self.assertIsNone(r["companies"][0]["margin_bps"])
    def test_other_cost_unknown_and_missing_fee(self):
        for company in [c("x",None),c("x",other=None)]:
            self.assertIsNone(calc([], [company])["external_margin_bps"])
    def test_deficit_and_target(self):
        r=calc([w(cost=2200000,alloc=[a("x",10000)])],[c("x",1500000,target_margin_bps=2500)])
        self.assertEqual(r["external_contribution_cents"],-700000)
        self.assertEqual(r["external_margin_bps"],-4667)
        self.assertTrue(r["companies"][0]["below_target"])
    def test_unclassified_portfolio_prevents_total(self):
        r=calc([], [c("x")],ids={"x","y"})
        self.assertEqual(r["unclassified_company_count"],1)
        self.assertIsNone(r["external_revenue_cents"])
    def test_overallocated_duplicate_and_invalid_money(self):
        for alloc in [[a("x",6000),a("y",5000)],[a("x",10),a("x",20)]]:
            with self.assertRaises(ValidationError):w(alloc=alloc)
        with self.assertRaises(ValidationError):w(cost=-1)
        with self.assertRaises(ValidationError):w(cost=1,remuneration_cents=2)
        with self.assertRaises(ValidationError):a("x",10001)
        with self.assertRaises(ValidationError):c("x",kind="internal")
    def test_foreign_scope_rejected(self):
        with self.assertRaises(ValueError):calc([w(alloc=[a("foreign",1000)])],[c("x")])
        with self.assertRaises(ValueError):calc([], [c("foreign")],ids={"x"})
        with self.assertRaises(ValueError):calc([w(uid=UUID(int=9))],[c("x")])
    def test_historical_snapshots_do_not_infer_current_cost(self):
        dec=MonthlyFinance(month=date(2026,12,1),roster_reviewed=True,workers=[w(cost=750000,alloc=[a("x",10000)])],companies=[c("x",1000000)])
        jan=MonthlyFinance(month=date(2027,1,1),roster_reviewed=True,workers=[w(cost=800000,alloc=[a("x",10000)])],companies=[c("x",1000000)])
        self.assertEqual(calculate_month(dec,company_ids={"x"},worker_ids={A})["external_contribution_cents"],250000)
        self.assertEqual(calculate_month(jan,company_ids={"x"},worker_ids={A})["external_contribution_cents"],200000)
    def test_deduplicated_team_size_and_fte(self):
        r=calc([w(alloc=[a("x",5000),a("y",5000)]),w(uid=B,alloc=[a("x",2500)])],[c("x"),c("y")])
        self.assertEqual(r["unique_allocated_workers"],2)
        self.assertEqual(r["companies"][0]["team_size"],2)
        self.assertEqual(r["companies"][0]["fte_bps"],7500)

    def test_contract_scope_is_optional_and_monthly(self):
        self.assertIsNone(calc([], [c("x")])["companies"][0]["contracted_work_count"])
        self.assertEqual(calc([], [c("x",contracted_work_count=0)])["companies"][0]["contracted_work_count"],0)
        self.assertEqual(calc([], [c("x",contracted_work_count=45)])["companies"][0]["contracted_work_count"],45)
        for v in (-1,1.5,True,1000001):
            with self.assertRaises(ValidationError):c("x",contracted_work_count=v)
        with self.assertRaises(ValidationError):c("x",None,kind="internal",contracted_work_count=5)


    def test_agency_commission_uses_explicit_base_not_media_spend(self):
        snap=MonthlyFinance(month=date(2026,12,1),management_model="agency",roster_reviewed=True,
          workers=[w(cost=2100000,alloc=[a("x",10000)])],
          companies=[c("x",2000000,media_spend_cents=6000000,media_remuneration="percentage",media_rate_bps=1500,media_base_cents=5000000)])
        r=calculate_month(snap,company_ids={"x"},worker_ids={A})
        self.assertEqual(r["external_revenue_cents"],2750000)
        self.assertEqual(r["external_media_revenue_cents"],750000)
        self.assertEqual(r["external_contribution_cents"],650000)
        self.assertEqual(r["external_margin_bps"],2364)
        self.assertEqual(r["portfolio_media_spend_cents"],6000000)

    def test_agency_missing_terms_vs_included(self):
        for mode,expected in [(None,None),("included",500000),("none",500000),("percentage",None)]:
            snap=MonthlyFinance(month=date(2026,12,1),management_model="agency",roster_reviewed=True,companies=[c("x",media_remuneration=mode)])
            r=calculate_month(snap,company_ids={"x"},worker_ids=set())
            self.assertEqual(r["external_revenue_cents"],expected)

    def test_network_never_has_fake_fee_or_commission(self):
        with self.assertRaises(ValidationError):
            MonthlyFinance(month=date(2026,12,1),management_model="network",companies=[c("x")])
        for kw in ({"media_remuneration":"included"},{"media_rate_bps":1000},{"target_margin_bps":1000}):
            with self.assertRaises(ValidationError):c("x",None,kind="internal",**kw)
        snap=MonthlyFinance(month=date(2026,12,1),management_model="network",roster_reviewed=True,companies=[c("x",None,other=100000,kind="internal",media_spend_cents=300000,planned_work_count=50)])
        r=calculate_month(snap,company_ids={"x"},worker_ids=set())
        self.assertIsNone(r["external_revenue_cents"])
        self.assertIsNone(r["external_margin_bps"])
        self.assertEqual(r["portfolio_direct_cost_cents"],100000)
        self.assertEqual(r["portfolio_media_spend_cents"],300000)

    def test_sector_breakdown_reconciles_allocations(self):
        r=calc([w(alloc=[a("x",3333),a("y",6667)],department="Criação"),w(uid=B,cost=None,alloc=[a("x",5000)],department="Criação")],[c("x"),c("y")])
        x,y=r["companies"]
        self.assertIsNone(x["departments"][0]["allocated_cost_cents"])
        self.assertEqual(y["departments"][0]["allocated_cost_cents"],500025)
        self.assertEqual(x["departments"][0]["fte_bps"],8333)
        self.assertIsNone(calc([w(alloc=[a("x",10000)],department="Criação")],[c("x")],reviewed=False)["companies"][0]["departments"][0]["allocated_cost_cents"])

    def test_expense_detail_is_not_double_counted(self):
        from services.organization_finance import DirectCostItem
        item=DirectCostItem(category="Produção",description="Fornecedor",amount_cents=120000)
        row=calc([], [c("x",other=120000,other_direct_cost_items=[item])])["companies"][0]
        self.assertEqual(row["direct_cost_cents"],120000)
        self.assertEqual(row["other_direct_cost_items"][0]["amount_cents"],120000)
        self.assertIsNone(calc([], [c("x",other=None)])["companies"][0]["other_direct_cost_items"])
        self.assertEqual(calc([], [c("x",other=0,other_direct_cost_items=[])])["companies"][0]["other_direct_cost_items"],[])
        with self.assertRaises(ValidationError):c("x",other=1,other_direct_cost_items=[item])
