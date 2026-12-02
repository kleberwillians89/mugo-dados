"""Usuários e permissões por módulo (modelo CRM): cálculo, rota → módulo, guarda de tenant e regras de concessão."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from services import team_access as ta
from routes import team as team_routes
from services import team_admin, tenant
from services.client_access import AccessError


class ResolveTests(unittest.TestCase):
    def test_order_inactive_total_viewall_overrides(self):
        self.assertEqual(ta.resolve_codes(status="inactive", preset="administrador", view_all=True, access_total=True), set())
        # Acesso total = tudo menos os módulos liberados pela Mugô (Social Media).
        self.assertEqual(ta.resolve_codes(status="active", preset="personalizado", view_all=False, access_total=True), ta.TOTAL_CODES)
        seen = ta.resolve_codes(status="active", preset="personalizado", view_all=True, access_total=False)
        self.assertIn("creators.view", seen)
        self.assertNotIn("team.view", seen)
        self.assertNotIn("creators.edit", seen)
        custom = ta.resolve_codes(status="active", preset="comercial", view_all=False, access_total=False,
                                  overrides=[("creators.view", True), ("tasks.edit", False)])
        self.assertIn("creators.view", custom)
        self.assertNotIn("tasks.edit", custom)

    def test_overrides_are_diff_from_preset(self):
        wanted = ta.base_codes("comercial") | {"creators.view"}
        wanted.discard("tasks.edit")
        self.assertEqual(ta.overrides_for("comercial", False, wanted), [("creators.view", True), ("tasks.edit", False)])

    def test_legacy_roles(self):
        self.assertTrue(ta.legacy_flags("client_admin")["access_total"])
        self.assertEqual(ta.legacy_flags("viewer"), {"preset": "visualizacao", "view_all": True, "access_total": False})
        self.assertEqual(ta.role_for(True), "client_admin")
        self.assertEqual(ta.role_for(False), "viewer")


class RouteModuleTests(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(ta.route_module("GET", "/api/clients/roove/creators"), ("creators", "creators.view"))
        self.assertEqual(ta.route_module("DELETE", "/api/clients/roove/creators/abc"), ("creators", "creators.edit"))
        self.assertEqual(ta.route_module("POST", "/api/clients/roove/studio/engagement/rules"), ("engagement", "engagement.edit"))
        self.assertEqual(ta.route_module("GET", "/api/team/members"), ("team", "team.view"))
        self.assertIsNone(ta.route_module("GET", "/api/team/me"))
        self.assertIsNone(ta.route_module("GET", "/api/clients/roove/studio/brand-profile"))  # leitura compartilhada
        self.assertEqual(ta.route_module("PUT", "/api/clients/roove/studio/brand-profile"), ("brand_ai", "brand_ai.edit"))
        self.assertIsNone(ta.route_module("GET", "/api/dashboard/summary"))

    def test_social_media_and_calendar_keep_independent_permissions(self):
        self.assertEqual(
            ta.route_module("GET", "/api/clients/roove/studio/matrix"),
            ("social_media", "social_media.view"),
        )
        self.assertEqual(
            ta.route_module("POST", "/api/clients/roove/studio/matrix"),
            ("social_media", "social_media.edit"),
        )
        self.assertEqual(
            ta.route_module("GET", "/api/clients/roove/studio/calendar"),
            ("calendar", "calendar.view"),
        )
        self.assertEqual(
            ta.route_module("POST", "/api/clients/roove/studio/calendar"),
            ("calendar", "calendar.edit"),
        )
        self.assertEqual(
            ta.route_module("DELETE", "/api/clients/roove/studio/calendar/items/item-1/approval-content"),
            ("calendar", "calendar.edit"),
        )


def access(codes, *, status="active", total=False, role="viewer"):
    return {"role": role, "status": status, "preset": "personalizado", "view_all": False, "access_total": total,
            "overrides": [], "codes": set(codes)}


class TenantGuardTests(unittest.IsolatedAsyncioTestCase):
    def guards(self, member, role="viewer"):
        return [patch.object(tenant, "require_user_id", AsyncMock(return_value="u1")),
                patch.object(tenant, "resolve_client_id", AsyncMock(return_value="roove")),
                patch("services.platform_admin.is_platform_admin", AsyncMock(return_value=False)),
                patch.object(tenant, "_has_agency_admin_membership", AsyncMock(return_value=False)),
                patch.object(tenant, "_client_role", AsyncMock(return_value=role)),
                patch.object(ta, "_member_access", AsyncMock(return_value=member))]

    async def call(self, fn, member, route, role="viewer", **kw):
        from contextlib import ExitStack
        token = ta.REQUEST_ROUTE.set(route)
        try:
            with ExitStack() as stack:
                for p in self.guards(member, role):
                    stack.enter_context(p)
                return await fn("roove", "Bearer x", **kw)
        finally:
            ta.REQUEST_ROUTE.reset(token)

    async def test_viewer_with_module_edit_can_write_that_module(self):
        out = await self.call(tenant.require_client_role, access({"creators.view", "creators.edit"}),
                              ("DELETE", "/api/clients/roove/creators/x"), allowed_roles=("agency_admin", "client_admin"))
        self.assertEqual(out, "roove")

    async def test_module_edit_does_not_open_other_writes(self):
        with self.assertRaises(HTTPException) as raised:
            await self.call(tenant.require_client_role, access({"creators.edit"}),
                            ("POST", "/api/clients/roove/studio/engagement/rules"), allowed_roles=("agency_admin", "client_admin"))
        self.assertEqual(raised.exception.status_code, 403)
        with self.assertRaises(HTTPException):  # rota fora de módulo: vale o papel
            await self.call(tenant.require_client_role, access(ta.ALL_CODES), ("POST", "/api/ads/sync"),
                            allowed_roles=("agency_admin", "client_admin"))

    async def test_agency_only_route_stays_agency_only(self):
        with self.assertRaises(HTTPException):
            await self.call(tenant.require_client_role, access({"creators.edit"}), ("POST", "/api/clients/roove/creators/search"),
                            allowed_roles=("agency_admin",))

    async def test_read_requires_module_view(self):
        with self.assertRaises(HTTPException) as raised:
            await self.call(tenant.require_client_read, access({"meta.view"}), ("GET", "/api/clients/roove/creators"))
        self.assertIn("Criadores", raised.exception.detail)
        self.assertEqual(await self.call(tenant.require_client_read, access({"creators.view"}), ("GET", "/api/clients/roove/creators")), "roove")

    async def test_read_fails_closed_when_module_authorization_cannot_be_verified(self):
        with patch.object(tenant, "_module_check", AsyncMock(side_effect=RuntimeError("permissions unavailable"))):
            with self.assertRaises(HTTPException) as raised:
                await self.call(tenant.require_client_read, access({"creators.view"}),
                                ("GET", "/api/clients/roove/creators"))
        self.assertEqual(raised.exception.status_code, 503)
        self.assertIn("verificar sua permissão", raised.exception.detail)

    async def test_inactive_is_blocked_everywhere(self):
        with self.assertRaises(HTTPException) as raised:
            await self.call(tenant.require_client_read, access(ta.ALL_CODES, status="inactive"), ("GET", "/api/dashboard/summary"))
        self.assertIn("desativado", raised.exception.detail)

    async def test_legacy_admin_keeps_access(self):
        out = await self.call(tenant.require_client_role, access(ta.ALL_CODES, total=True, role="client_admin"),
                              ("POST", "/api/ads/sync"), role="client_admin", allowed_roles=("agency_admin", "client_admin"))
        self.assertEqual(out, "roove")


class GrantRuleTests(unittest.IsolatedAsyncioTestCase):
    ACTOR = {"user_id": "boss", "team": False, "access_total": False, "codes": {"creators.view", "creators.edit", "team.view", "team.edit"}}

    def test_password_is_preserved_in_create_and_reset_inputs(self):
        from routes.team import NewMember, PasswordInput

        password = " fictitious password "
        self.assertEqual(NewMember(login="user@example.com", preset="visualizacao", password=password, account_kind="real").password, password)
        self.assertEqual(PasswordInput(password=password).password, password)

    def test_username_becomes_internal_login(self):
        self.assertEqual(team_admin.login_email("Joao.Vendas"), ("joao.vendas@acesso.mugo.ag", "joao.vendas"))
        self.assertEqual(team_admin.display_login("joao.vendas@acesso.mugo.ag", None), "joao.vendas")
        with self.assertRaises(AccessError):
            team_admin.login_email("a b")

    async def test_demo_creation_rejected_before_provisioning(self):
        from routes import team as team_routes
        from fastapi import HTTPException
        actor = {"user_id": "admin", "team": True, "access_total": True, "codes": set()}
        from pydantic import ValidationError
        with self.assertRaises(ValidationError):
            team_routes.NewMember(login="demo", preset="visualizacao")
        body = team_routes.NewMember(login="demo", preset="visualizacao", account_kind="demo")
        with patch.object(team_routes, "_manager", AsyncMock(return_value=("demo", actor))), \
             patch.object(team_routes.team_admin, "create_member", AsyncMock()) as create:
            with self.assertRaises(HTTPException) as raised:
                await team_routes.team_create(body, client_id="demo", authorization="Bearer token")
        self.assertEqual(raised.exception.status_code, 403)
        create.assert_not_awaited()

    async def test_cannot_grant_what_actor_lacks(self):
        with self.assertRaises(AccessError) as raised:
            await team_admin.create_member(client_id="roove", actor=self.ACTOR, name="Ana", login="ana.roove",
                                           password="12345678", preset="personalizado", view_all=False,
                                           access_total=False, codes=["meta.view"])
        self.assertEqual(raised.exception.code, "TEAM_GRANT_NOT_ALLOWED")
        with self.assertRaises(AccessError):
            await team_admin.create_member(client_id="roove", actor=self.ACTOR, name="Ana", login="ana.roove",
                                           password="12345678", preset="administrador", view_all=True,
                                           access_total=True, codes=None)

    async def test_create_with_username_saves_membership_and_overrides(self):
        insert, upsert = AsyncMock(), AsyncMock()
        activate = AsyncMock(return_value=[{"status": "active"}])
        with patch.object(team_admin, "find_auth_user_by_email", AsyncMock(return_value=None)), \
             patch.object(team_admin, "_create_auth_user", AsyncMock(return_value={"id": "new"})) as create, \
             patch.object(team_admin, "sb_insert", insert), patch.object(team_admin, "sb_upsert", upsert), \
             patch.object(team_admin, "sb_delete", AsyncMock()), patch.object(team_admin, "sb_update", activate), redirect_stdout(io.StringIO()):
            out = await team_admin.create_member(client_id="roove", actor=self.ACTOR, name="Ana", login="ana.roove",
                                                 password="12345678", preset="personalizado", view_all=False,
                                                 access_total=False, codes=["creators.view", "creators.edit"])
        self.assertEqual(out["login"], "ana.roove")
        self.assertEqual(create.await_args.kwargs["email"], "ana.roove@acesso.mugo.ag")
        row = insert.await_args.args[1]
        self.assertEqual((row["role"], row["permission_preset"], row["username"], row["status"]), ("viewer", "personalizado", "ana.roove", "inactive"))
        self.assertEqual(activate.await_args.kwargs["patch"], {"status": "active"})
        self.assertEqual({r["permission_code"] for r in upsert.await_args.args[1]}, {"creators.view", "creators.edit"})

    async def test_admin_provisions_confirmed_username_with_exact_password_and_active_tenant(self):
        auth = AsyncMock(return_value={"id": "new-user"})
        with patch.object(team_admin, "find_auth_user_by_email", AsyncMock(return_value=None)), \
             patch("services.client_access._admin_request", auth), \
             patch.object(team_admin, "sb_insert", AsyncMock()) as membership, \
             patch.object(team_admin, "_save_overrides", AsyncMock()), \
             patch.object(team_admin, "sb_update", AsyncMock(return_value=[{"status": "active"}])) as activate, \
             redirect_stdout(io.StringIO()):
            result = await team_admin.create_member(client_id="roove", actor=self.ACTOR, name="Conta fictícia", login="demo.roove",
                password=" senha-ficticia ", preset="visualizacao", view_all=False, access_total=False, codes=[])
        payload = auth.await_args.kwargs["json"]
        self.assertEqual(payload["email"], "demo.roove@acesso.mugo.ag")
        self.assertEqual(payload["password"], " senha-ficticia ")
        self.assertIs(payload["email_confirm"], True)
        self.assertEqual(membership.await_args.args[1]["client_id"], "roove")
        self.assertEqual(activate.await_args.kwargs["patch"], {"status": "active"})
        self.assertTrue(result["password_applied"])
        self.assertNotIn(" senha-ficticia ", str(result))

    async def test_partial_enrollment_never_activates_membership(self):
        with patch.object(team_admin, "find_auth_user_by_email", AsyncMock(return_value=None)), \
             patch.object(team_admin, "_create_auth_user", AsyncMock(return_value={"id": "fictitious"})), \
             patch.object(team_admin, "sb_insert", AsyncMock()) as insert, \
             patch.object(team_admin, "_save_overrides", AsyncMock(side_effect=RuntimeError)), \
             patch.object(team_admin, "sb_update", AsyncMock()) as activate, \
             patch.object(team_admin, "_admin_request", AsyncMock()) as auth:
            with self.assertRaises(AccessError) as raised:
                await team_admin.create_member(
                    client_id="roove", actor=self.ACTOR, name="Conta de teste", login="teste@example.com",
                    password=" synthetic-password ", preset="visualizacao", view_all=False, access_total=False,
                    codes=[],
                )
        self.assertEqual(raised.exception.code, "ACCESS_MEMBERSHIP_FAILED")
        self.assertEqual(insert.await_args.args[1]["status"], "inactive")
        activate.assert_not_awaited()
        auth.assert_not_awaited()

    async def test_taken_username_is_rejected(self):
        with patch.object(team_admin, "find_auth_user_by_email", AsyncMock(return_value={"id": "x"})):
            with self.assertRaises(AccessError) as raised:
                await team_admin.create_member(client_id="roove", actor={**self.ACTOR, "team": True}, name="", login="ana.roove",
                                               password="12345678", preset="visualizacao", view_all=True, access_total=False, codes=None)
        self.assertEqual(raised.exception.code, "TEAM_USERNAME_TAKEN")

    async def test_cannot_edit_self_or_mugo_team(self):
        with self.assertRaises(AccessError) as raised:
            await team_admin.set_status(client_id="roove", actor=self.ACTOR, user_id="boss", status="inactive")
        self.assertEqual(raised.exception.code, "TEAM_SELF_EDIT")
        with patch.object(team_admin, "_members", AsyncMock(return_value=[{"user_id": "mugo", "role": "agency_admin"}])), \
             patch.object(team_admin, "_internal_team_user_ids", AsyncMock(return_value={"mugo"})):
            with self.assertRaises(AccessError) as raised:
                await team_admin.set_status(client_id="roove", actor=self.ACTOR, user_id="mugo", status="inactive")
        self.assertEqual(raised.exception.code, "ACCESS_ROLE_NOT_ALLOWED")


class TeamVisibilityTests(unittest.IsolatedAsyncioTestCase):
    ROWS = [
        {"user_id": "client-admin", "client_id": "roove", "role": "client_admin", "status": "active"},
        {"user_id": "owner", "client_id": "roove", "role": "owner", "status": "active"},
        {"user_id": "agency", "client_id": "roove", "role": "agency_admin", "status": "active"},
        {"user_id": "platform", "client_id": "roove", "role": "viewer", "status": "active"},
        {"user_id": "other", "client_id": "other-tenant", "role": "viewer", "status": "active"},
    ]

    async def _list(self, *, include_internal: bool):
        auth_users = {
            "users": [
                {"id": row["user_id"], "email": f"{row['user_id']}@example.test"}
                for row in self.ROWS
            ]
        }
        with patch.object(team_admin, "_members", AsyncMock(return_value=self.ROWS)), \
             patch.object(team_admin, "_internal_team_user_ids", AsyncMock(return_value={"agency", "platform"})), \
             patch.object(team_admin, "_overrides", AsyncMock(return_value={})), \
             patch.object(team_admin, "_admin_request", AsyncMock(return_value=auth_users)):
            return await team_admin.list_members("roove", include_internal=include_internal)

    async def test_client_admin_sees_only_own_tenant_without_mugo_team(self):
        result = await self._list(include_internal=False)
        self.assertEqual([item["user_id"] for item in result["items"]], ["client-admin", "owner"])
        self.assertTrue(all(not item["is_global_role"] for item in result["items"]))

    async def test_internal_classification_uses_global_roles_not_client_owner(self):
        async def select(table, **_kwargs):
            if table == "platform_admins":
                return [{"user_id": "platform", "role": "platform_admin"}]
            return [
                {"user_id": "agency", "role": "agency_admin"},
                {"user_id": "unrelated-agency", "role": "agency_admin"},
            ]

        with patch.object(team_admin, "sb_select", side_effect=select):
            internal = await team_admin._internal_team_user_ids(self.ROWS)
        self.assertEqual(internal, {"agency", "platform"})
        self.assertNotIn("owner", internal)

    async def test_mugo_team_sees_tenant_users_and_internal_team(self):
        result = await self._list(include_internal=True)
        by_id = {item["user_id"]: item for item in result["items"]}
        self.assertEqual(set(by_id), {"client-admin", "owner", "agency", "platform"})
        self.assertTrue(by_id["agency"]["is_global_role"])
        self.assertTrue(by_id["platform"]["is_global_role"])
        self.assertFalse(by_id["owner"]["is_global_role"])

    async def test_route_selects_visibility_from_authenticated_actor(self):
        profiles = {
            "common_user": False,
            "client_admin": False,
            "owner": False,
            "agency_admin": True,
            "platform_admin": True,
        }
        for profile, actor_is_team in profiles.items():
            listed = AsyncMock(return_value={"ok": True, "items": []})
            with self.subTest(profile=profile):
                with patch.object(team_routes, "require_client_read", AsyncMock(return_value="roove")), \
                     patch.object(team_routes, "is_agency_user", AsyncMock(return_value=actor_is_team)), \
                     patch.object(team_routes.team_admin, "list_members", listed):
                    await team_routes.team_members(client_id="roove", authorization="Bearer token")
                listed.assert_awaited_once_with("roove", include_internal=actor_is_team)

    async def test_common_user_cannot_use_tenant_management_routes(self):
        denied = HTTPException(status_code=403, detail="Perfil sem permissão")
        with patch.object(team_routes, "require_client_role", AsyncMock(side_effect=denied)), \
             patch.object(team_routes.team_admin, "create_member", AsyncMock()) as create:
            with self.assertRaises(HTTPException) as raised:
                await team_routes._manager("roove", "Bearer common")
        self.assertEqual(raised.exception.status_code, 403)
        create.assert_not_awaited()

    async def test_visibility_failure_is_fail_closed(self):
        with patch.object(team_admin, "_members", AsyncMock(return_value=self.ROWS)), \
             patch.object(team_admin, "sb_select", AsyncMock(side_effect=RuntimeError("database unavailable"))):
            with self.assertRaises(AccessError) as raised:
                await team_admin.list_members("roove", include_internal=False)
        self.assertEqual(raised.exception.code, "TEAM_VISIBILITY_UNAVAILABLE")
        self.assertEqual(raised.exception.status_code, 503)

    async def test_internal_accounts_cannot_be_mutated_but_owner_can(self):
        actor = {"user_id": "client-admin", "team": False, "access_total": True, "codes": set()}
        with patch.object(team_admin, "_members", AsyncMock(return_value=[self.ROWS[2]])), \
             patch.object(team_admin, "_internal_team_user_ids", AsyncMock(return_value={"agency"})):
            with self.assertRaises(AccessError) as raised:
                await team_admin._target("roove", actor, "agency")
        self.assertEqual(raised.exception.code, "ACCESS_ROLE_NOT_ALLOWED")

        with patch.object(team_admin, "_members", AsyncMock(return_value=[self.ROWS[1]])), \
             patch.object(team_admin, "_internal_team_user_ids", AsyncMock(return_value=set())):
            target = await team_admin._target("roove", actor, "owner")
        self.assertEqual(target["user_id"], "owner")


if __name__ == "__main__":
    unittest.main()
