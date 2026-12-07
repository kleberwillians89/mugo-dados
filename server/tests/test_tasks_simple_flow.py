"""Spec do Danilo (PR 1): áreas de cada pessoa e o motivo do ajuste no card."""
import os
import sys
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import member_departments as md  # noqa: E402
from services import studio_tasks as st  # noqa: E402

U1, U2 = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


class DepartmentTests(unittest.IsolatedAsyncioTestCase):
    def test_only_catalog_areas_without_repeating(self):
        self.assertEqual(md.clean_departments(["design", "Design", "Social Media", "Marketing de guerrilha", None]), ["Design", "Social Media"])
        self.assertEqual(md.clean_departments("Design"), [])

    async def test_set_is_atomic_and_tenant_scoped(self):
        rpc = AsyncMock(return_value={"scope":"tenant","departments":["Design","Redação"]})
        with patch.object(md, "sb_rpc", rpc):
            out = await md.set_departments("a", U1, ["Design", "Redação"], actor_id=U2)
        self.assertEqual(out, ["Design", "Redação"])
        rpc.assert_awaited_once_with("save_scoped_member_departments", {
            "p_client_id":"a", "p_user_id":U1, "p_departments":["Design","Redação"], "p_actor_id":U2})
        with self.assertRaises(ValueError):
            await md.set_departments("a", "nao-e-uuid", ["Design"], actor_id=U2)

    async def test_read_splits_local_and_shared_agency_without_fallback(self):
        select = AsyncMock(side_effect=[
            [{"client_id":"a","user_id":U1,"department":"Design"}],
            [{"user_id":U2,"department":"Social Media"}],
        ])
        members = [{"user_id":U1,"is_global_role":False},{"user_id":U2,"is_global_role":True},{"user_id":"lixo"}]
        with patch.object(md, "sb_select", select):
            self.assertEqual(await md.departments_of("a", members), {U1:["Design"],U2:["Social Media"]})
        self.assertEqual(select.await_args_list[0].args[0],md.SCOPED_TABLE)
        self.assertEqual(select.await_args_list[0].kwargs["filters"],{"client_id":"eq.a","user_id":f"in.({U1})"})
        self.assertEqual(select.await_args_list[1].args[0],md.TABLE)
        self.assertEqual(select.await_args_list[1].kwargs["filters"],{"user_id":f"in.({U2})"})
        with patch.object(md,"sb_select",AsyncMock(side_effect=RuntimeError("unavailable"))) as failed:
            with self.assertRaises(md.AccessError):
                await md.departments_of("a",[members[0]])
            self.assertEqual(failed.await_count,1)
        with patch.object(md,"sb_select",AsyncMock(return_value=[{"client_id":"b","user_id":U1,"department":"Design"}])):
            with self.assertRaises(md.AccessError):
                await md.departments_of("a",[members[0]])

    async def test_reject_unconfirmed_save(self):
        with patch.object(md,"sb_rpc",AsyncMock(return_value={"scope":"tenant"})):
            with self.assertRaises(md.AccessError):
                await md.set_departments("a",U1,[],actor_id=U2)


class ChangeNoteTests(unittest.IsolatedAsyncioTestCase):
    async def test_latest_adjustment_per_task_and_client_sees_only_public(self):
        rows = [{"task_id": "t1", "comment": "Trocar a capa", "created_at": "2026-11-25T10:00:00Z"},
                {"task_id": "t1", "comment": "Pedido antigo", "created_at": "2026-11-20T10:00:00Z"},
                {"task_id": "t2", "comment": "  ", "created_at": "2026-11-25T09:00:00Z"}]
        select = AsyncMock(return_value=rows)
        with patch.object(st, "sb_select", select):
            out = await st.change_notes("roove", ["t1", "t2"], client_view=True)
        self.assertEqual(out, {"t1": "Trocar a capa"})
        self.assertEqual(select.await_args.kwargs["filters"]["internal"], "is.false")
        self.assertEqual(await st.change_notes("roove", [], client_view=False), {})


if __name__ == "__main__":
    unittest.main()
