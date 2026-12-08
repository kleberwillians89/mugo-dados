import unittest
from unittest.mock import AsyncMock,patch
from fastapi import HTTPException
from services import legacy_admin_guard as guard
from routes import team,client_access,invitations,platform_admin

class LegacyFenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_fail_closed_for_unavailable_invalid_or_wrong_tenant(self):
        for state in [{"client_id":"b","membership_guard_enabled":False},{"client_id":"a"},{"client_id":"a","membership_guard_enabled":"false"}]:
            with patch.object(guard,"get_configuration",AsyncMock(return_value=state)):
                with self.assertRaises(HTTPException) as exc:await guard.require_legacy_admin_write("a")
                self.assertEqual(exc.exception.status_code,503)
        with patch.object(guard,"get_configuration",AsyncMock(side_effect=RuntimeError)):
            with self.assertRaises(HTTPException) as exc:await guard.require_legacy_admin_write("a")
            self.assertEqual(exc.exception.status_code,503)

    async def test_unfenced_legacy_allowed(self):
        with patch.object(guard,"get_configuration",AsyncMock(return_value={"client_id":"a","membership_guard_enabled":False})):
            await guard.require_legacy_admin_write("a")

    async def test_team_global_admin_cannot_use_legacy_membership_writes(self):
        with patch.object(guard,"get_configuration",AsyncMock(return_value={"client_id":"a","membership_guard_enabled":True})),patch.object(team,"require_client_role",AsyncMock(return_value="a")),patch.object(team,"require_user_id",AsyncMock(return_value="global")),patch.object(team,"is_agency_user",AsyncMock(return_value=True)),patch.object(team.team_admin,"actor_scope",AsyncMock()) as scope:
            for handler,args in [
                (team.team_create,(team.NewMember(login="fixture",preset="personalizado"),)),
                (team.team_update,("target",team.Permissions(preset="personalizado"))),
                (team.team_link,(team.LinkMember(user_id="22222222-2222-2222-2222-222222222222"),)),
                (team.team_status,("target",team.StatusInput(status="inactive"))),
                (team.team_password,("target",team.PasswordInput(password="fixture-password"))),
                (team.team_remove,("target",))]:
                with self.assertRaises(HTTPException) as exc:await handler(*args,client_id="a",x_client_id=None,authorization="Bearer fixture")
                self.assertEqual(exc.exception.status_code,409)
            scope.assert_not_awaited()

    async def test_old_access_invites_and_platform_paths_block_before_side_effect(self):
        with patch.object(guard,"get_configuration",AsyncMock(return_value={"client_id":"a","membership_guard_enabled":True})),patch.object(client_access,"require_client_role",AsyncMock(return_value="a")),patch.object(client_access,"require_user_id",AsyncMock(return_value="global")),patch.object(client_access,"is_agency_user",AsyncMock(return_value=True)),patch.object(client_access.team_admin,"actor_scope",AsyncMock(return_value={"team":True,"access_total":True})),patch.object(client_access,"create_client_access",AsyncMock()) as create,patch.object(invitations,"require_client_role",AsyncMock(return_value="a")),patch.object(invitations,"create_invitation",AsyncMock()) as invite,patch.object(platform_admin,"require_platform_admin",AsyncMock(return_value="global")),patch.object(platform_admin,"create_company_activation_link",AsyncMock()) as link,patch.object(platform_admin,"delete_platform_company",AsyncMock()) as delete:
            for action in [
                lambda:client_access.access_create({},client_id="a",x_client_id=None,authorization="Bearer fixture"),
                lambda:invitations.invite({"client_id":"a"},authorization="Bearer fixture"),
                lambda:platform_admin.platform_company_activation_link("a","Bearer fixture"),
                lambda:platform_admin.platform_delete_company("a",{"confirmation_name":"A"},"Bearer fixture","b")]:
                with self.assertRaises(HTTPException) as exc:await action()
                self.assertEqual(exc.exception.status_code,409)
            for call in [create,invite,link,delete]:call.assert_not_awaited()
