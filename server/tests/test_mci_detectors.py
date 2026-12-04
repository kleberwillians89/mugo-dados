import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from services.mci_core import AuthorizedSnapshot, preview
from services.mci_detectors import Observation, evaluate
from services.mci_operational_context import ChannelContext, OperationalContext, Provenance, TechnicalCheck

NOW = datetime(2026, 12, 4, 15, tzinfo=timezone.utc)
END = date(2026, 12, 3)


def source(key, providers=()):
    return {"source": key, "commercial": {"state": "available"}, "permissions": {"view": True},
            "capabilities": {"consult": {"state": "available"}},
            "data": {"datasets": [{"provider": p, "configuration": "configured", "freshness": "synced",
                                  "period_coverage_verified": True, "coverage_end": END.isoformat(),
                                  "last_successful_sync_at": NOW.isoformat()} for p in providers]}}


def inventory():
    return {"client_id": "a", "contract_version": 1,
            "period": {"start": (END-timedelta(days=179)).isoformat(), "end": END.isoformat()},
            "sources": [source("ecommerce", ["shopify", "fbits"]), source("crm"),
                        source("paid_media", ["meta_ads", "google_ads"]),
                        {**source("brand_context"), "commercial": {"state": "not_catalogued"}}, source("whatsapp")]}


def obs(detector="sales", provider="shopify", prior=4, current=2):
    length, definition = {"sales": (28, "recognized_orders_v1"),
                          "media": (14, "conversion_count_brl_v1"),
                          "recompra": (180, "recognized_customer_orders_v1")}[detector]
    start = END-timedelta(days=length-1)
    rows = []
    if detector == "recompra":
        for i in range(6):
            for j in range(2):
                rows.append({"customer_key": f"opaque-{i}", "order_key": f"order-{i}-{j}",
                             "date": (start+timedelta(days=j)).isoformat()})
        rows.append({"customer_key": "recent", "order_key": "recent-order", "date": END.isoformat()})
    else:
        for i in range(length):
            row = {"date": (start+timedelta(days=i)).isoformat()}
            if detector == "sales":
                row["orders"] = prior if i < 14 else current
            else:
                row.update(spend=100, results=prior if i < 7 else current, currency="BRL",
                           metric="conversions", objective="sales", conversion_definition="purchase-v1", status="ACTIVE", outcome="purchase")
            rows.append(row)
    return Observation("a", "u", detector, provider, "resource", definition, start, END, NOW, True,
                       tuple({**row, "client_id": "a", "resource": "resource"} for row in rows))


def operational(o, **changes):
    channel = ChannelContext(o.provider, o.resource, Provenance("brand_context", "fixture", "v1",
        NOW-timedelta(days=1), None, "human_validated"), launched_on=END-timedelta(days=200),
        maturity="established", target_outcome="purchase", repurchase_days=60, repurchase_lookback_days=180)
    return OperationalContext("a", "u", (replace(channel, **changes),))


def run(o, inv=None, routes=None, now=NOW, context="fixture"):
    return evaluate(o, client_id="a", user_id="u", inventory=inventory() if inv is None else inv,
                    routes={"ecommerce", "customers", "media"} if routes is None else routes, now=now, operational_context=operational(o) if context == "fixture" else context)


class DetectorTests(unittest.TestCase):
    def test_sales_decline_growth_and_small_baseline(self):
        for p in ("shopify", "fbits"):
            status, item = run(obs(provider=p))
            self.assertEqual(status, "candidate")
            self.assertEqual(item["kind"], "queda_pedidos")
            self.assertEqual(item["facts"], {"previous_orders": 56, "current_orders": 28})
            self.assertEqual(run(obs(provider=p, prior=2, current=4))[1]["kind"], "alta_pedidos")
        self.assertEqual(run(obs(prior=1, current=0)), ("no_signal", None))
        self.assertEqual(run(obs(prior=4, current=4)), ("no_signal", None))

    def test_explicit_zero_is_not_missing(self):
        o = obs(current=0)
        self.assertEqual(run(o)[1]["facts"]["current_orders"], 0)
        self.assertEqual(run(replace(o, rows=o.rows[:-1])), ("invalid_data", None))
        self.assertEqual(run(replace(o, rows=o.rows[:-1]+(o.rows[0],))), ("invalid_data", None))
        self.assertEqual(run(replace(o, rows=tuple({**r, "orders": None} for r in o.rows))), ("invalid_data", None))

    def test_incomplete_coverage_or_stale_sync_never_yields_signal(self):
        for change in ({"freshness": "stale"}, {"period_coverage_verified": False},
                       {"reason": "INCOMPLETE_COLLECTION"}, {"last_successful_sync_at": "2026-12-03T00:00:00Z"},
                       {"coverage_end": "2026-12-02"}, {"configuration": "unknown"}):
            inv = inventory()
            inv["sources"][0]["data"]["datasets"][0].update(change)
            self.assertEqual(run(obs(), inv), ("unverified_coverage", None))
        self.assertEqual(run(replace(obs(), complete=False)), ("incomplete_input", None))

    def test_independent_provider_and_scope(self):
        inv = inventory()
        inv["sources"] = [inv["sources"][0]]
        inv["sources"][0]["data"]["datasets"] = [inv["sources"][0]["data"]["datasets"][1]]
        self.assertEqual(run(obs(provider="fbits"), inv)[0], "candidate")
        self.assertEqual(run(obs(), inv), ("unverified_coverage", None))
        self.assertEqual(run(obs(), routes=set()), ("scope_denied", None))
        inv["sources"][0]["commercial"]["state"] = "not_in_plan"
        self.assertEqual(run(obs(provider="fbits"), inv), ("scope_denied", None))

    def test_cross_tenant_principal_and_resource_rejected(self):
        o = obs()
        for bad in (replace(o, client_id="b"), replace(o, user_id="v"),
                    replace(o, rows=({**o.rows[0], "client_id": "b"},)+o.rows[1:]),
                    replace(o, rows=({**o.rows[0], "resource": "other"},)+o.rows[1:])):
            self.assertEqual(run(bad), ("scope_denied", None))

    def test_media_cost_and_no_conversion_without_division(self):
        for p in ("meta_ads", "google_ads"):
            o = obs("media", p, prior=4, current=2)
            self.assertEqual(run(o)[1]["kind"], "custo_conversao_alto")
            self.assertEqual(run(obs("media", p, prior=4, current=0))[1]["kind"], "sem_conversao")
            self.assertEqual(run(obs("media", p, prior=1, current=0)), ("no_signal", None))

    def test_media_comparison_requires_same_event_currency_and_active_status(self):
        o = obs("media", "meta_ads")
        for patch in ({"currency": "USD"}, {"objective": "traffic"}, {"conversion_definition": "different"},
                      {"status": "PAUSED"}, {"results": "NaN"}, {"spend": -1}, {"metric": "clicks"}):
            self.assertEqual(run(replace(o, rows=o.rows[:-1]+({**o.rows[-1], **patch},))), ("invalid_data", None))

    def test_recompra_verified_cohort_requires_both_sources_no_contacts(self):
        o = obs("recompra", "fbits")
        status, item = run(o)
        self.assertEqual(status, "candidate")
        self.assertEqual(item["facts"]["customer_count"], 6)
        self.assertNotIn("opaque-", str(item))
        inv = inventory()
        inv["sources"] = [inv["sources"][0]]
        self.assertEqual(run(o, inv), ("scope_denied", None))
        self.assertEqual(run(replace(o, rows=o.rows+(o.rows[0],))), ("invalid_data", None))
        self.assertEqual(run(replace(o, rows=o.rows+({**o.rows[0], "order_key": "unknown", "customer_key": ""},))), ("invalid_data", None))
        self.assertEqual(run(replace(o, rows=o.rows[:6])), ("no_signal", None))

    def test_new_purchase_removes_customer_from_cohort(self):
        o = obs("recompra")
        recent = tuple({**o.rows[0], "customer_key": f"opaque-{i}", "order_key": f"new-{i}", "date": END.isoformat()} for i in range(2))
        self.assertEqual(run(replace(o, rows=o.rows+recent)), ("no_signal", None))

    def test_current_partial_day_and_expired_snapshot_rejected(self):
        o = obs()
        self.assertEqual(run(replace(o, end=END+timedelta(days=1))), ("invalid_window", None))
        self.assertEqual(run(replace(o, checked_at=NOW-timedelta(hours=3))), ("stale_input", None))
        self.assertEqual(run(replace(o, checked_at=NOW+timedelta(seconds=1))), ("stale_input", None))

    def test_core_integration_no_automatic_execution_dedup_and_dismissal(self):
        o = obs()
        ctx = AuthorizedSnapshot("a", "u", inventory(), (), frozenset({"ecommerce"}), NOW, observations=(o, o))
        result = preview(ctx, now=NOW)
        self.assertEqual(result["total"], 1)
        item = result["items"][0]
        self.assertEqual(item["evidence"][0]["quality"], "verified_window")
        self.assertEqual(item["execution"], "not_authorized")
        self.assertIsNone(item["proposal"])
        self.assertNotIn("previous_orders", str(item))
        new = replace(ctx, observations=(replace(o, checked_at=NOW+timedelta(minutes=1)),))
        self.assertEqual(preview(new, now=NOW+timedelta(minutes=1))["items"][0]["version"], item["version"])
        dismissed = replace(ctx, dismissals=({"client_id": "a", "user_id": "u", "notice_key": item["id"], "level": 2},))
        self.assertEqual(preview(dismissed, now=NOW)["total"], 0)

    def test_core_reports_unverified_without_disclosing_denied_scope(self):
        o = obs()
        ctx = AuthorizedSnapshot("a", "u", inventory(), (), frozenset({"ecommerce"}), NOW,
                                 observations=(replace(o, complete=False), replace(o, user_id="v")))
        result = preview(ctx, now=NOW)
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["detector_status"], [{"detector": "sales", "status": "incomplete_input"}])

    def test_conflicting_same_resource_suppressed_and_latest_incomplete_not_ignored(self):
        decline, growth = obs(), obs(prior=2, current=4)
        ctx = AuthorizedSnapshot("a", "u", inventory(), (), frozenset({"ecommerce"}), NOW,
                                 observations=(decline, growth))
        result = preview(ctx, now=NOW)
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["detector_status"][0]["status"], "conflicting_input")
        earlier = replace(decline, checked_at=NOW-timedelta(minutes=5))
        latest = replace(growth, complete=False)
        result = preview(replace(ctx, observations=(earlier, latest)), now=NOW)
        self.assertEqual(result["total"], 0)
        self.assertEqual(result["detector_status"][0]["status"], "incomplete_input")

    def test_scope_on_inventory_is_not_inferred(self):
        inv = inventory()
        inv["client_id"] = "b"
        self.assertEqual(run(obs(), inv), ("scope_denied", None))

    def test_ruah_style_new_channel_is_not_a_failure(self):
        o = obs()
        context = operational(o, launched_on=END-timedelta(days=3), maturity="launch", commercial_role="secondary")
        self.assertEqual(run(o, context=context), ("channel_in_learning", None))

    def test_roove_style_zero_reported_with_valid_tracking_is_not_diagnosis(self):
        o = obs("media", "meta_ads", prior=4, current=0)
        context = operational(o)
        p = Provenance("paid_media", "test-event", "t1", NOW-timedelta(hours=1), NOW+timedelta(hours=1), "technical_test")
        context = replace(context, checks=(TechnicalCheck("meta_ads", "resource", "pixel_installation", "verified_ok", p),))
        status, candidate = run(o, context=context)
        self.assertEqual(status, "candidate")
        self.assertEqual(candidate["facts"]["measurement_checks"]["pixel_installation"], "verified_ok")
        self.assertEqual(candidate["facts"]["measurement_checks"]["purchase_event"], "unknown")
        ctx = AuthorizedSnapshot("a", "u", inventory(), (), frozenset({"media"}), NOW,
            observations=(o,), operational_context=context)
        item = preview(ctx, now=NOW)["items"][0]
        self.assertIn("não prova ausência de vendas nem falha técnica", item["explanation"])
        self.assertEqual(item["execution"], "not_authorized")

    def test_whatsapp_outcome_never_evaluated_as_shopify_purchase(self):
        o = obs("media", "meta_ads", prior=4, current=0)
        context = operational(o, target_outcome="conversation", destination_channel="whatsapp")
        self.assertEqual(run(o, context=context), ("invalid_data", None))
        rows = tuple({**row, "outcome": "conversation", "conversion_definition": "conversation-v1"} for row in o.rows)
        status, item = run(replace(o, rows=rows), context=context)
        self.assertEqual(status, "candidate")
        self.assertEqual(item["facts"]["outcome"], "conversation")
        self.assertIn("whatsapp", item["sources"])

    def test_no_validated_cycle_no_repurchase_and_traffic_no_purchase_judgment(self):
        o = obs("recompra")
        self.assertEqual(run(o, context=None), ("context_required", None))
        o = obs("media", "google_ads")
        self.assertEqual(run(o, context=operational(o, target_outcome="traffic")), ("context_required", None))

    def test_validated_comparison_window_and_cycle_are_adaptable(self):
        o = obs()
        start = END-timedelta(days=13)
        rows = tuple({**r, "date": (start+timedelta(days=i)).isoformat(), "orders": 4 if i<7 else 2}
                     for i,r in enumerate(o.rows[:14]))
        short = replace(o, start=start, rows=rows)
        self.assertEqual(run(short, context=operational(short, comparison_days=7))[0], "candidate")
        self.assertEqual(run(short)[0], "invalid_window")
        o = obs("recompra")
        self.assertEqual(run(o, context=operational(o, repurchase_days=179))[0], "no_signal")
