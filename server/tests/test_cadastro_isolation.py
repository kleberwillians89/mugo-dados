"""Cadastro boundaries: synthetic accounts, real route guards, no production writes."""
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from routes import client_access as legacy, team, platform_admin as platform
from services import clients, tenant, team_access as ta, team_admin, client_access

class CadastroIsolation(unittest.IsolatedAsyncioTestCase):
    async def test_company_list_respects_membership_even_if_query_overreturns(self):
        companies=[{"id":"roove","name":"Roove","status":"active"},{"id":"origami","name":"Origami","status":"active"}]
        for own in ("roove","origami"):
            with patch.object(clients,"sb_get_client_memberships",AsyncMock(return_value=[{"client_id":own,"role":"client_admin"}])),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(clients,"sb_select",AsyncMock(return_value=companies)):
                result=await clients.list_clients_for_user("user")
                self.assertEqual([r["client_id"] for r in result["clients"]],[own])

    async def test_global_cadastro_denies_client_admin_before_read(self):
        with patch("services.platform_admin.require_user_id",AsyncMock(return_value="client")),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)),patch.object(platform,"list_platform_companies",AsyncMock()) as read:
            with self.assertRaises(HTTPException) as exc:
                await platform.platform_companies("Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            read.assert_not_awaited()

    async def test_cross_tenant_cadastro_read_never_reaches_data(self):
        for own,other in (("roove","origami"),("origami","roove")):
            async def scoped(user_id, requested_client_id=None):
                if requested_client_id!=own:
                    raise PermissionError("denied")
                return own
            with patch.object(tenant,"require_user_id",AsyncMock(return_value="client")),patch("services.platform_admin.is_platform_admin",AsyncMock(return_value=False)),patch.object(tenant,"_has_agency_admin_membership",AsyncMock(return_value=False)),patch.object(tenant,"sb_get_client_id_for_user",side_effect=scoped),patch.object(team_admin,"list_members",AsyncMock()) as read,patch.object(legacy,"list_client_access",AsyncMock()) as old_read:
                for handler in (team.team_members,legacy.access_list):
                    with self.assertRaises(HTTPException) as exc:
                        await handler(client_id=other,x_client_id=own,authorization="Bearer fixture")
                    self.assertEqual(exc.exception.status_code,403)
                read.assert_not_awaited()
                old_read.assert_not_awaited()

    async def test_legacy_read_hides_internal_accounts(self):
        rows=[{"client_id":"roove","user_id":"local","role":"client_admin"},{"client_id":"roove","user_id":"support","role":"viewer"},{"client_id":"origami","user_id":"foreign","role":"client_admin"}]
        with patch.object(client_access,"sb_select",AsyncMock(return_value=rows)),patch.object(team_admin,"_internal_team_user_ids",AsyncMock(return_value={"support"})),patch.object(client_access,"_admin_request",AsyncMock(return_value={"users":[]})):
            result=await client_access.list_client_access("roove",include_internal=False)
            self.assertEqual([r["user_id"] for r in result["items"]],["local"])

    async def test_legacy_write_cannot_bypass_delegation(self):
        with patch.object(legacy,"require_client_role",AsyncMock(return_value="roove")),patch.object(legacy,"require_user_id",AsyncMock(return_value="manager")),patch.object(legacy,"is_agency_user",AsyncMock(return_value=False)),patch.object(team_admin,"actor_scope",AsyncMock(return_value={"team":False,"access_total":False,"codes":{"team.edit"}})),patch.object(legacy,"create_client_access",AsyncMock()) as create:
            with self.assertRaises(HTTPException) as exc:
                await legacy.access_create({"role":"client_admin"},client_id="roove",x_client_id=None,authorization="Bearer fixture")
            self.assertEqual(exc.exception.status_code,403)
            create.assert_not_awaited()
