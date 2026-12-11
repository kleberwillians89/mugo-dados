"""Monthly, declarative agency-cost calculation (no persistence or authorization).

Only call with a server-authorized financial snapshot for one organization.
Money is integer BRL cents; allocation is basis points (10000 = 100%).
Never use access rights or task counts as a proxy for allocation.
"""
from __future__ import annotations

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MAX_MONEY = 10**12
BPS = 10_000


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Allocation(StrictModel):
    client_id: str = Field(min_length=1, max_length=160)
    basis_points: int = Field(gt=0, le=BPS)


class WorkerCost(StrictModel):
    user_id: UUID
    kind: Literal["employee", "contractor", "partner", "other"]
    department: str | None = Field(default=None, min_length=1, max_length=60)
    remuneration_cents: int | None = Field(default=None, ge=0, le=MAX_MONEY)
    total_cost_cents: int | None = Field(default=None, ge=0, le=MAX_MONEY)
    allocations: list[Allocation] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def valid_cost_and_allocations(self):
        if self.department is not None:
            self.department = self.department.strip()
            if not self.department:
                raise ValueError("department cannot be blank")
        if (self.remuneration_cents is not None and self.total_cost_cents is not None
                and self.total_cost_cents < self.remuneration_cents):
            raise ValueError("total cost cannot be below remuneration")
        ids = [a.client_id for a in self.allocations]
        if len(set(ids)) != len(ids) or sum(a.basis_points for a in self.allocations) > BPS:
            raise ValueError("duplicate company or allocation over 100%")
        return self


class DirectCostItem(StrictModel):
    category: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=160)
    amount_cents: int = Field(ge=0, le=MAX_MONEY)

    @model_validator(mode="after")
    def nonblank(self):
        self.category = self.category.strip()
        self.description = self.description.strip()
        if not self.category or not self.description:
            raise ValueError("expense category and description required")
        return self


class ClientCost(StrictModel):
    client_id: str = Field(min_length=1, max_length=160)
    kind: Literal["external", "internal"] = "external"
    fee_cents: int | None = Field(default=None, ge=0, le=MAX_MONEY)
    other_direct_cost_cents: int | None = Field(default=None, ge=0, le=MAX_MONEY)
    other_direct_cost_items: list[DirectCostItem] | None = Field(default=None, max_length=100)
    target_margin_bps: int | None = Field(default=None, ge=0, le=BPS)
    contracted_work_count: int | None = Field(default=None, ge=0, le=1000000)
    planned_work_count: int | None = Field(default=None, ge=0, le=1000000)
    media_spend_cents: int | None = Field(default=None, ge=0, le=MAX_MONEY)
    media_remuneration: Literal["none", "included", "percentage"] | None = None
    media_rate_bps: int | None = Field(default=None, ge=0, le=BPS)
    media_base_cents: int | None = Field(default=None, ge=0, le=MAX_MONEY)

    @model_validator(mode="after")
    def no_internal_fee(self):
        if self.other_direct_cost_items is not None:
            total = sum(i.amount_cents for i in self.other_direct_cost_items)
            if total > MAX_MONEY or self.other_direct_cost_cents != total:
                raise ValueError("expense breakdown must reconcile with declared total")
        if self.kind == "internal" and self.contracted_work_count is not None:
            raise ValueError("internal cost center does not have a contracted work limit")
        if self.kind == "internal" and self.fee_cents is not None:
            raise ValueError("internal cost center does not have an external fee")
        if self.kind == "internal" and any(v is not None for v in
                (self.media_remuneration, self.media_rate_bps, self.media_base_cents, self.target_margin_bps)):
            raise ValueError("internal center cannot earn agency remuneration")
        if self.media_remuneration != "percentage" and (self.media_rate_bps is not None or self.media_base_cents is not None):
            raise ValueError("percentage terms require percentage mode")
        return self


class MonthlyFinance(StrictModel):
    month: date
    roster_reviewed: bool = False
    management_model: Literal["agency", "network"] | None = None
    workers: list[WorkerCost] = Field(default_factory=list, max_length=1000)
    companies: list[ClientCost] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def valid_month(self):
        if self.month.day != 1 or not 2000 <= self.month.year <= 2100:
            raise ValueError("month must be the first day of a valid month")
        if len({w.user_id for w in self.workers}) != len(self.workers):
            raise ValueError("duplicate worker")
        if len({c.client_id for c in self.companies}) != len(self.companies):
            raise ValueError("duplicate company")
        if self.management_model == "network" and any(c.kind != "internal" for c in self.companies):
            raise ValueError("network units must be internal centers")
        return self


def allocate_cents(cost: int, allocations: list[Allocation]) -> dict[str | None, int]:
    """Largest-remainder rounding, including unallocated capacity, preserves cents."""
    weights = [(a.client_id, a.basis_points) for a in allocations]
    weights.append((None, BPS - sum(a.basis_points for a in allocations)))
    parts = {key: cost * weight // BPS for key, weight in weights}
    remainders = sorted(weights, key=lambda pair: (-(cost * pair[1] % BPS), pair[0] is None, pair[0] or ""))
    for key, _ in remainders[:cost - sum(parts.values())]:
        parts[key] += 1
    return parts


def ratio_bps(numerator: int, denominator: int) -> int | None:
    if denominator <= 0:
        return None
    return (1 if numerator >= 0 else -1) * ((abs(numerator)*BPS*2 + denominator)//(2*denominator))


def calculate_month(snapshot: MonthlyFinance, *, company_ids: set[str], worker_ids: set[UUID]) -> dict:
    """Calculate from a historical scope, already verified by the server.

    Missing monetary values are UNKNOWN, never zero. A deliberately informed
    zero is valid. Until roster coverage is reviewed no definitive team cost or
    contribution margin is shown. Internal centers have costs but no fee/margin.
    """
    if {c.client_id for c in snapshot.companies} - company_ids:
        raise ValueError("company outside authorized snapshot")
    if {w.user_id for w in snapshot.workers} - worker_ids:
        raise ValueError("worker outside authorized snapshot")
    if any(a.client_id not in company_ids for w in snapshot.workers for a in w.allocations):
        raise ValueError("allocation outside authorized snapshot")
    configured = {c.client_id:c for c in snapshot.companies}
    rows = {cid: {"client_id":cid,"team_size":0,"fte_bps":0,"known_team_cost_cents":0,
                  "unknown_cost_workers":0,"team":[],"departments":{}} for cid in sorted(company_ids)}
    unallocated_known = 0
    unallocated_unknown = 0
    unallocated_bps = 0
    for w in snapshot.workers:
        cost = w.total_cost_cents
        allocated = allocate_cents(cost,w.allocations) if cost is not None else {}
        remaining = BPS - sum(a.basis_points for a in w.allocations)
        unallocated_bps += remaining
        if remaining:
            if cost is None:
                unallocated_unknown += 1
            else:
                unallocated_known += allocated[None]
        for a in w.allocations:
            row = rows[a.client_id]
            row["team_size"] += 1
            row["fte_bps"] += a.basis_points
            if cost is None:
                row["unknown_cost_workers"] += 1
            else:
                row["known_team_cost_cents"] += allocated[a.client_id]
            department = w.department or "Não classificado"
            sector = row["departments"].setdefault(department, {"name":department,"fte_bps":0,"known_cost_cents":0,"unknown_workers":0})
            sector["fte_bps"] += a.basis_points
            if cost is None:
                sector["unknown_workers"] += 1
            else:
                sector["known_cost_cents"] += allocated[a.client_id]
            row["team"].append({"user_id":str(w.user_id),"kind":w.kind,"department":department,"allocation_bps":a.basis_points,
                                "allocated_cost_cents":allocated.get(a.client_id)})
    for cid,row in rows.items():
        c = configured.get(cid)
        kind = c.kind if c else "unclassified"
        fee = c.fee_cents if c else None
        other = c.other_direct_cost_cents if c else None
        team_cost = row["known_team_cost_cents"] if snapshot.roster_reviewed and not row["unknown_cost_workers"] else None
        direct = team_cost + other if team_cost is not None and other is not None else None
        # Verba do anunciante is never itself revenue. Only an explicitly
        # configured contractual remuneration is counted, once. A declared
        # base may differ from the advertising platform spend.
        mode = c.media_remuneration if c else None
        commission = None
        if kind == "external":
            if mode in ("none", "included") or (mode is None and snapshot.management_model is None):
                commission = 0
            elif mode == "percentage" and c.media_rate_bps is not None and c.media_base_cents is not None:
                commission = (c.media_base_cents * c.media_rate_bps + BPS // 2) // BPS
        own_revenue = fee + commission if fee is not None and commission is not None else None
        contribution = own_revenue - direct if own_revenue is not None and direct is not None else None
        margin = ratio_bps(contribution,own_revenue) if contribution is not None else None
        target = c.target_margin_bps if c else None
        row["departments"] = [
            {**d, "allocated_cost_cents": d["known_cost_cents"] if snapshot.roster_reviewed and not d["unknown_workers"] else None}
            for _,d in sorted(row["departments"].items())
        ]
        row.update(kind=kind,fee_cents=fee,
                   other_direct_cost_items=[i.model_dump() for i in c.other_direct_cost_items] if c and c.other_direct_cost_items is not None else None,media_spend_cents=c.media_spend_cents if c else None,
                   media_remuneration=mode,media_rate_bps=c.media_rate_bps if c else None,
                   media_base_cents=c.media_base_cents if c else None,media_revenue_cents=commission,
                   own_revenue_cents=own_revenue,planned_work_count=c.planned_work_count if c else None,other_direct_cost_cents=other,team_cost_cents=team_cost,
                   direct_cost_cents=direct,contribution_cents=contribution,margin_bps=margin,
                   contracted_work_count=c.contracted_work_count if c else None,
                   target_margin_bps=target,below_target=margin<target if margin is not None and target is not None else None)
    external = [r for r in rows.values() if r["kind"]=="external"]
    internal = [r for r in rows.values() if r["kind"]=="internal"]
    unclassified = [r for r in rows.values() if r["kind"]=="unclassified"]
    external_complete = bool(external) and not unclassified and all(r["contribution_cents"] is not None for r in external)
    revenue = sum(r["own_revenue_cents"] for r in external) if external_complete else None
    costs = sum(r["direct_cost_cents"] for r in external) if external_complete else None
    result = revenue-costs if external_complete else None
    internal_cost = sum(r["direct_cost_cents"] for r in internal) if all(r["direct_cost_cents"] is not None for r in internal) else None
    def complete_sum(items, key):
        return sum(r[key] for r in items) if items and all(r[key] is not None for r in items) else None
    return {"month":snapshot.month.isoformat(),"roster_reviewed":snapshot.roster_reviewed,
            "management_model":snapshot.management_model,
            "portfolio_direct_cost_cents":complete_sum(list(rows.values()),"direct_cost_cents"),
            "portfolio_media_spend_cents":complete_sum(list(rows.values()),"media_spend_cents"),
            "external_media_revenue_cents":complete_sum(external,"media_revenue_cents") if not unclassified else None,
            "companies":list(rows.values()),"external_revenue_cents":revenue,"external_direct_cost_cents":costs,
            "external_contribution_cents":result,"external_margin_bps":ratio_bps(result,revenue) if result is not None else None,
            "internal_direct_cost_cents":internal_cost,"unclassified_company_count":len(unclassified),
            "unique_allocated_workers":sum(bool(w.allocations) for w in snapshot.workers),
            "unallocated_fte_bps":unallocated_bps,"unallocated_known_cost_cents":unallocated_known,
            "unallocated_unknown_cost_workers":unallocated_unknown,
            "unallocated_cost_cents":unallocated_known if snapshot.roster_reviewed and not unallocated_unknown else None}


def calculate_commercial_month(snapshot: MonthlyFinance, *, company_ids: set[str]) -> dict:
    """Conservative aggregate projection: no payroll-derived values or counts."""
    if snapshot.workers or snapshot.roster_reviewed or any(c.other_direct_cost_items is not None for c in snapshot.companies):
        raise ValueError("individual data in commercial projection")
    result = calculate_month(snapshot, company_ids=company_ids, worker_ids=set())
    row_keys = ("client_id", "kind", "fee_cents", "other_direct_cost_cents",
                "media_spend_cents", "media_remuneration", "media_rate_bps", "media_base_cents",
                "media_revenue_cents", "own_revenue_cents", "planned_work_count",
                "contracted_work_count", "target_margin_bps")
    rows = [{k: r[k] for k in row_keys} for r in result["companies"]]
    external = [r for r in rows if r["kind"] == "external"]
    complete = bool(external) and all(r["kind"] != "unclassified" for r in rows) and all(r["own_revenue_cents"] is not None for r in external)
    for row in rows:
        row.update(team_size=None, fte_bps=None, unknown_cost_workers=None, team=[],
                   team_cost_cents=None, direct_cost_cents=None, contribution_cents=None,
                   margin_bps=None, other_direct_cost_items=None)
    return {
        "month": result["month"], "management_model": result["management_model"],
        "roster_reviewed": False, "companies": rows,
        "portfolio_direct_cost_cents": None,
        "portfolio_media_spend_cents": result["portfolio_media_spend_cents"],
        "external_media_revenue_cents": result["external_media_revenue_cents"],
        "external_revenue_cents": sum(r["own_revenue_cents"] for r in external) if complete else None,
        "external_direct_cost_cents": None, "external_contribution_cents": None,
        "external_margin_bps": None, "internal_direct_cost_cents": None,
        "unallocated_cost_cents": None, "unique_allocated_workers": None,
    }
