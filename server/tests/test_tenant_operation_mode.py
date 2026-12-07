"""Stage A: declared mode, no enforcement; existing API remains compatible."""
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from services import tenant_commercial_config as cfg
from routes import saas

class OperationModeTests(unittest.IsolatedAsyncioTestCase):
    def test_absent_defaults_to_managed_without_creating_config(self):
        state=cfg.as_state("a",None)
        self.assertEqual(state["operation_mode"],"agency_managed")
        self.assertIsNone(state["module_keys"])
        self.assertFalse(state["configured"])
        self.assertFalse(state["enforcement_enabled"])

    async def test_save_atomic_mode_and_modules(self):
        row={"client_id":"a","module_keys":["meta"],"version":2,"operation_mode":"independent"}
        with patch.object(cfg,"sb_rpc",AsyncMock(return_value=row)) as rpc:
            result=await cfg.save_configuration("a",["meta"],expected_version=1,actor_user_id="admin",operation_mode="independent")
        self.assertEqual(result["operation_mode"],"independent")
        self.assertFalse(result["enforcement_enabled"])
        rpc.assert_awaited_once_with("save_tenant_operation_config",{"p_client_id":"a","p_module_keys":["meta"],"p_expected_version":1,"p_actor_user_id":"admin","p_operation_mode":"independent"})

    async def test_invalid_mode_and_unconfirmed_write(self):
        with patch.object(cfg,"sb_rpc",AsyncMock()) as rpc:
            for invalid in ("global","",[],True):
                with self.assertRaises(cfg.CommercialConfigError):
                    await cfg.save_configuration("a",[],expected_version=None,actor_user_id="admin",operation_mode=invalid)
            rpc.assert_not_awaited()
        with patch.object(cfg,"sb_rpc",AsyncMock(return_value={"client_id":"a","module_keys":[],"version":1,"operation_mode":"agency_managed"})):
            with self.assertRaises(RuntimeError):
                await cfg.save_configuration("a",[],expected_version=None,actor_user_id="admin",operation_mode="independent")

    async def test_tenant_isolation(self):
        async def read(table,**kwargs):
            cid=kwargs["filters"]["client_id"][3:]
            return [{"client_id":cid,"module_keys":["meta"],"version":1,"operation_mode":"independent"}] if cid=="a" else []
        with patch.object(cfg,"sb_select",side_effect=read):
            self.assertEqual((await cfg.get_configuration("a"))["operation_mode"],"independent")
            self.assertEqual((await cfg.get_configuration("b"))["operation_mode"],"agency_managed")

    async def test_client_cannot_set_or_read_operation_configuration(self):
        with patch.object(saas,"require_user_id",AsyncMock(return_value="client")),patch.object(saas,"is_platform_admin",AsyncMock(return_value=False)),patch.object(saas,"sb_get_client_membership_roles",AsyncMock(return_value=[{"role":"client_admin"}])),patch.object(cfg,"save_configuration",AsyncMock()) as save,patch.object(cfg,"get_configuration",AsyncMock()) as read:
            for call in (lambda:saas.commercial_save("a",{"module_keys":[],"expected_version":None,"operation_mode":"independent"},authorization="token"),lambda:saas.commercial_get("a",authorization="token")):
                with self.assertRaises(HTTPException) as exc:
                    await call()
                self.assertEqual(exc.exception.status_code,403)
            save.assert_not_awaited()
            read.assert_not_awaited()

    async def test_explicit_null_invalid(self):
        with patch.object(saas,"_commercial_admin",AsyncMock(return_value="admin")),patch.object(cfg,"save_configuration",AsyncMock()) as save:
            with self.assertRaises(HTTPException) as exc:
                await saas.commercial_save("a",{"module_keys":[],"expected_version":None,"operation_mode":None},authorization="token")
            self.assertEqual(exc.exception.status_code,400)
            save.assert_not_awaited()
