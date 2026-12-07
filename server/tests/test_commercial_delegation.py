"""Pure contract grant planning: no database, route activation or provider."""
import unittest

from services import commercial_delegation as cd, team_access as ta
from services.commercial_modules import COMMERCIAL_MODULES

ADMIN = {"team.view", "team.edit"}
REPORT = {"social_report.view", "social_report.edit", ta.REPORT_GENERATE}
SOCIAL = {"social_media.view", "social_media.edit", "calendar.view",
          "calendar.edit", "final_approval.view", "final_approval.edit", "tasks.approve"}


def plan(*, modules=(), actor=ADMIN, full=True, current=(), wanted=(), **kwargs):
    return cd.plan_delegation(modules=modules, actor_codes=actor,
                             actor_full_admin=full, current_codes=current,
                             requested_codes=wanted, **kwargs)


class DelegationTests(unittest.TestCase):
    def test_catalog_is_exhaustively_classified(self):
        groups = {code.split(".", 1)[0] for code in ta.ALL_CODES}
        self.assertEqual(groups, cd.MODULE_PREREQUISITES.keys() | cd.UNREVIEWED_GROUPS)
        self.assertFalse(cd.MODULE_PREREQUISITES.keys() & cd.UNREVIEWED_GROUPS)
        for modules in [*cd.MODULE_PREREQUISITES.values(), *cd.CODE_PREREQUISITES.values()]:
            self.assertTrue(modules <= COMMERCIAL_MODULES.keys())
        self.assertTrue(cd.CODE_PREREQUISITES.keys() <= ta.ALL_CODES)

    def test_basic_contract(self):
        self.assertEqual(cd.eligible_codes([]), ADMIN | {"tasks.view","tasks.edit","tasks.all"})
        self.assertFalse(cd.eligible_codes(COMMERCIAL_MODULES) & {"central.view","integrations.view","brand_ai.view"})

    def test_shared_codes_do_not_imply_other_contracts(self):
        self.assertIn("origins.view", cd.eligible_codes(["whatsapp"]))
        self.assertNotIn("customers.view", cd.eligible_codes(["whatsapp"]))
        self.assertIn("customers.view", cd.eligible_codes(["email_marketing"]))
        self.assertNotIn("origins.view", cd.eligible_codes(["email_marketing"]))
        self.assertIn("clipping.edit", cd.eligible_codes(["benchmark"]))
        self.assertNotIn("meta.view", cd.eligible_codes(["benchmark"]))

    def test_admin_can_explicitly_delegate_contracted_optins(self):
        self.assertEqual(plan(modules=["social_media"], wanted=SOCIAL | {"tasks.view"}).grants,
                         SOCIAL | {"tasks.view"})
        with self.assertRaises(PermissionError):
            plan(wanted=SOCIAL | {"tasks.view"})

    def test_report_paid_is_explicit_and_admin_only(self):
        self.assertEqual(plan(modules=["reports"], wanted=REPORT).grants, REPORT)
        self.assertEqual(plan(modules=["reports"], wanted={"social_report.view"}).grants, {"social_report.view"})
        for old,new in [(REPORT - {ta.REPORT_GENERATE},REPORT),(REPORT,REPORT - {ta.REPORT_GENERATE})]:
            with self.assertRaises(PermissionError):
                plan(modules=["reports"], actor=ADMIN | REPORT, full=False, current=old, wanted=new)
        with self.assertRaises(PermissionError):
            plan(modules=["reports"], wanted={ta.REPORT_GENERATE})

    def test_delegated_manager_cannot_modify_higher_permissions(self):
        actor = ADMIN | {"google.view"}
        self.assertEqual(plan(modules=["google"], actor=actor, full=False, wanted={"google.view"}).grants, {"google.view"})
        with self.assertRaises(PermissionError):
            plan(modules=["meta"], actor=actor, full=False, wanted={"meta.view"})
        with self.assertRaises(PermissionError):
            plan(modules=["meta"], actor=actor, full=False, current={"meta.view"})
        self.assertEqual(plan(modules=["meta"], actor=actor, full=False, current={"meta.view"},wanted={"meta.view"}).grants,set())

    def test_contract_downgrade_does_not_regrant_stale_codes(self):
        self.assertEqual(plan(current=REPORT).revocations, REPORT)
        with self.assertRaises(PermissionError):
            plan(wanted=REPORT)
        self.assertEqual(plan(current=REPORT, wanted=REPORT).grants,set())

    def test_protected_targets_and_management_requirement(self):
        for kwargs in ({"self_edit":True},{"target_internal":True},{"full":False,"target_full_admin":True},{"actor":{"team.view"}}):
            with self.assertRaises(PermissionError):
                plan(**kwargs)

    def test_dependencies_require_explicit_choices(self):
        for wanted in ({"tasks.edit"},{"tasks.all"},{"calendar.view"},{"final_approval.edit"}):
            with self.assertRaises(PermissionError):
                plan(modules=["social_media"],wanted=wanted)
        with self.assertRaises(PermissionError):
            plan(modules=["social_media"],current=SOCIAL,wanted=SOCIAL-{"final_approval.edit"})

    def test_unknown_codes_and_contract_fail_closed(self):
        for kwargs in ({"modules":["unknown"]},{"wanted":{"fake.view"}},{"actor":ADMIN|{"fake.view"}},{"current":{"fake.view"}}):
            with self.assertRaises(ValueError):
                plan(**kwargs)
