import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from routes import team
from services import member_departments as md

ACTOR="11111111-1111-1111-1111-111111111111"
LOCAL="22222222-2222-2222-2222-222222222222"
INTERNAL="33333333-3333-3333-3333-333333333333"

class TenantDepartmentRoutes(unittest.IsolatedAsyncioTestCase):
    async def save(self, target, *, global_actor=False, role="viewer", status="active", codes=("team.edit",), members=None):
        items = members if members is not None else [{"user_id":LOCAL,"is_global_role":False},{"user_id":INTERNAL,"is_global_role":True}]
        with patch.object(team,"_manager",AsyncMock(return_value=("a",{"user_id":ACTOR,"team":role=="account_manager"}))), \
             patch.object(md,"global_department_admin",AsyncMock(return_value=global_actor)), \
             patch.object(team.ta,"_member_access",AsyncMock(return_value={"status":status,"role":role,"codes":set(codes)})) as access, \
             patch.object(team.team_admin,"list_members",AsyncMock(return_value={"items":items})) as listing, \
             patch.object(md,"set_departments",AsyncMock(return_value=["Design"])) as write:
            result=await team.team_set_departments(target,team.Departments(departments=["Design"]),client_id="a",x_client_id=None,authorization="fixture")
            return result,access,listing,write

    async def test_local_admin_can_edit_local_member(self):
        result,access,listing,write=await self.save(LOCAL)
        self.assertEqual(result["departments"],["Design"])
        access.assert_awaited_once_with("a",ACTOR,fresh=True)
        listing.assert_awaited_once_with("a",include_internal=False)
        write.assert_awaited_once_with("a",LOCAL,["Design"],actor_id=ACTOR)

    async def test_scoped_manager_cannot_write_global_staff(self):
        with self.assertRaises(HTTPException) as error:
            await self.save(INTERNAL,role="account_manager")
        self.assertEqual(error.exception.status_code,403)

    async def test_inactive_or_missing_permission_denied(self):
        for kwargs in [{"status":"inactive"},{"codes":()}]:
            with self.assertRaises(HTTPException) as error:
                await self.save(LOCAL,**kwargs)
            self.assertEqual(error.exception.status_code,403)

    async def test_unknown_member_denied_and_global_admin_preserved(self):
        with self.assertRaises(HTTPException) as error:
            await self.save(LOCAL,members=[])
        self.assertEqual(error.exception.status_code,404)
        _,access,listing,write=await self.save(INTERNAL,global_actor=True)
        access.assert_not_awaited()
        listing.assert_awaited_once_with("a",include_internal=True)
        write.assert_awaited_once_with("a",INTERNAL,["Design"],actor_id=ACTOR)
