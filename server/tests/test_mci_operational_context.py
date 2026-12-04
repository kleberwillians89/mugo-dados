import unittest
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone

from services.mci_operational_context import (
    ChannelContext, KnowledgeRecord, OperationalContext, Provenance, TechnicalCheck,
    channel_for, knowledge_for_specialist, technical_state,
)

NOW = datetime(2026, 12, 4, 15, tzinfo=timezone.utc)


def inventory():
    return {"client_id": "a", "contract_version": 1, "sources": [
        {"source": key, "permissions": {"view": True}, "commercial": {"state": commercial},
         "capabilities": {"consult": {"state": "available"}}} for key, commercial in (
            ("brand_context", "not_catalogued"), ("paid_media", "available"),
            ("ecommerce", "available"), ("whatsapp", "available"), ("planning_goals", "available"))]}


def provenance(source="brand_context", authority="human_validated"):
    return Provenance(source, "ref", "v1", NOW-timedelta(hours=1), NOW+timedelta(hours=1), authority)


def channel():
    return ChannelContext("meta_ads", "campaign-a", provenance(), date(2026, 10, 1),
                          "established", target_outcome="conversation", destination_channel="whatsapp")


def get_channel(context, inv=None, **kwargs):
    return channel_for(context, **{"client_id": "a", "user_id": "u", "inventory": inventory() if inv is None else inv,
        "provider": "meta_ads", "resource": "campaign-a", "now": NOW, **kwargs})


def get_check(context, **kwargs):
    return technical_state(context, **{"client_id": "a", "user_id": "u", "inventory": inventory(),
        "provider": "meta_ads", "resource": "account-a", "check": "pixel_installation", "now": NOW, **kwargs})


class OperationalContextTests(unittest.TestCase):
    def test_channel_strategy_is_explicit_scoped_and_validated(self):
        c = channel()
        context = OperationalContext("a", "u", (c,))
        self.assertEqual(get_channel(context), c)
        self.assertIsNone(get_channel(context, user_id="v"))
        self.assertIsNone(get_channel(context, resource="campaign-b"))
        self.assertIsNone(get_channel(replace(context, client_id="b")))
        self.assertIsNone(get_channel(replace(context, channels=(c, replace(c, target_outcome="purchase")))))
        self.assertIsNone(get_channel(replace(context, channels=(replace(c, provenance=provenance(authority="hypothesis")),))))
        self.assertIsNone(get_channel(replace(context, channels=(replace(c, launched_on=date(2026, 12, 5)),))))
        self.assertIsNone(get_channel(replace(context, channels=(replace(c, comparison_days=999),))))

    def test_destination_scope_cannot_be_inferred_from_media_access(self):
        context = OperationalContext("a", "u", (channel(),))
        inv = inventory()
        inv["sources"] = [s for s in inv["sources"] if s["source"] != "whatsapp"]
        self.assertIsNone(get_channel(context, inv))

    def test_technical_installation_and_event_are_independent(self):
        check = TechnicalCheck("meta_ads", "account-a", "pixel_installation", "verified_ok", provenance("paid_media", "technical_test"))
        context = OperationalContext("a", "u", checks=(check,))
        self.assertEqual(get_check(context), "verified_ok")
        self.assertEqual(get_check(context, check="purchase_event"), "unknown")
        self.assertEqual(get_check(context, resource="account-b"), "unknown")
        self.assertEqual(get_check(context, user_id="v"), "unknown")
        self.assertEqual(get_check(replace(context, checks=(replace(check, state="verified_failure"),))), "verified_failure")
        self.assertEqual(get_check(replace(context, checks=(replace(check, provenance=provenance("paid_media", "observed")),))), "unknown")

    def test_stale_or_conflicting_check_is_unknown(self):
        check = TechnicalCheck("meta_ads", "account-a", "pixel_installation", "verified_ok", provenance("paid_media", "technical_test"))
        context = OperationalContext("a", "u", checks=(check,))
        stale = replace(check, provenance=replace(check.provenance, expires_at=None, observed_at=NOW-timedelta(days=2)))
        self.assertEqual(get_check(replace(context, checks=(stale,))), "unknown")
        self.assertEqual(get_check(replace(context, checks=(check, replace(check, state="verified_failure")))), "unknown")
        self.assertEqual(get_check(context, now=NOW+timedelta(hours=1)), "unknown")

    def test_hypothesis_cannot_be_promoted_to_fact_and_results_are_separate(self):
        fact = KnowledgeRecord("business_fact", provenance(), "WhatsApp é canal comercial validado.", ("brand_context", "whatsapp"))
        hypothesis = KnowledgeRecord("hypothesis", provenance("paid_media", "hypothesis"), "A oferta pode precisar de revisão.", ("paid_media",))
        observation = KnowledgeRecord("observation", provenance("paid_media", "observed"), "Zero conversões reportadas.", ("paid_media",))
        result = KnowledgeRecord("experiment_result", provenance("paid_media", "experiment"), "Após a mudança, o CTR observado subiu.", ("paid_media",))
        forged = replace(hypothesis, kind="business_fact")
        technical_text = replace(observation, kind="technical_fact")
        context = OperationalContext("a", "u", knowledge=(fact, hypothesis, observation, result, forged, technical_text))
        args = dict(client_id="a", user_id="u", inventory=inventory(), now=NOW)
        self.assertEqual(knowledge_for_specialist(context, **args), (fact, hypothesis, observation, result))
        args["inventory"]["sources"] = [s for s in args["inventory"]["sources"] if s["source"] != "whatsapp"]
        self.assertEqual(knowledge_for_specialist(context, **args), (hypothesis, observation, result))
        self.assertEqual(knowledge_for_specialist(replace(context, user_id="other"), **args), ())
