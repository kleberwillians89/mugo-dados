import os
import sys
import unittest
from datetime import date
from unittest.mock import AsyncMock, patch
from uuid import UUID

from fastapi import HTTPException
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from routes import task_work
from services import social_task_routing as routing
from services.studio_calendar import StudioError

CTX = {'task': {'id': 'task-a', 'title': 'Campanha'}, 'brief_id': None,
       'context': {'summary': 'Briefing original', 'objective': 'Vender', 'avoid': []}}
PROFILE = {'pillars': [{'name': 'Marca'}], 'editorial_platforms': ['instagram'], 'posts_per_week': 1}
MATRIX = {'id': 'matrix-a', 'status': 'ativa', 'platforms': ['instagram'], 'pillars': [{'name': 'Marca'}], 'opportunities': []}


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_all_three_actions_keep_tenant_and_use_context_without_ai(self):
        for action in ('new_matrix', 'existing_matrix', 'calendar'):
            with self.subTest(action=action), \
                 patch.object(routing, 'task_context', AsyncMock(return_value=CTX)) as context, \
                 patch.object(routing, 'claim_work', AsyncMock(return_value={'acquired': True, 'link_id': 'l', 'claim_token': 't'})), \
                 patch.object(routing, 'load_profile', AsyncMock(return_value={'profile': PROFILE})), \
                 patch.object(routing, 'get_matrix', AsyncMock(return_value=MATRIX)), \
                 patch.object(routing, '_ensure', AsyncMock(return_value=({}, True))) as ensure, \
                 patch.object(routing, '_mark_changed', AsyncMock()), \
                 patch.object(routing, 'complete_work', AsyncMock()) as complete:
                result = await routing.route_task('tenant-a', 'task-a', {'team': True}, user_id='u', action=action,
                    operation_id='op', matrix_id='matrix-a', scheduled_date=date(2027, 1, 2))
                context.assert_awaited_once_with('tenant-a', 'task-a', {'team': True}, module='social_media')
                self.assertEqual(result['action'], action)
                self.assertTrue(any('Briefing original' in str(call) for call in ensure.await_args_list))
                complete.assert_awaited_once()

    async def test_retry_returns_same_link_without_recreating(self):
        with patch.object(routing, 'task_context', AsyncMock(return_value=CTX)), \
             patch.object(routing, 'claim_work', AsyncMock(return_value={'link_status': 'linked', 'record_id': 'm1'})), \
             patch.object(routing, '_ensure', AsyncMock()) as ensure:
            out = await routing.route_task('tenant-a', 'task-a', {}, user_id='u', action='new_matrix', operation_id='op')
        self.assertEqual(out['id'], 'm1')
        self.assertTrue(out['existing'])
        ensure.assert_not_awaited()

    async def test_partial_failure_releases_claim_for_retry(self):
        with patch.object(routing, 'task_context', AsyncMock(return_value=CTX)), \
             patch.object(routing, 'claim_work', AsyncMock(return_value={'acquired': True})), \
             patch.object(routing, 'load_profile', AsyncMock(side_effect=RuntimeError('falha'))), \
             patch.object(routing, 'fail_work', AsyncMock()) as fail:
            with self.assertRaises(RuntimeError):
                await routing.route_task('tenant-a', 'task-a', {}, user_id='u', action='new_matrix', operation_id='op')
        fail.assert_awaited_once()

    async def test_cross_tenant_task_is_rejected_before_claim(self):
        with patch.object(routing, 'task_context', AsyncMock(side_effect=StudioError('TASK_NOT_FOUND'))), \
             patch.object(routing, 'claim_work', AsyncMock()) as claim:
            with self.assertRaises(StudioError):
                await routing.route_task('tenant-b', 'task-a', {}, user_id='u', action='new_matrix', operation_id='op')
        claim.assert_not_awaited()

    async def test_concurrent_claim_does_not_create_duplicate(self):
        with patch.object(routing, 'task_context', AsyncMock(return_value=CTX)), \
             patch.object(routing, 'claim_work', AsyncMock(return_value={'link_status': 'pending', 'acquired': False})), \
             patch.object(routing, '_ensure', AsyncMock()) as ensure:
            with self.assertRaises(StudioError) as err:
                await routing.route_task('tenant-a', 'task-a', {}, user_id='u', action='new_matrix', operation_id='op')
        self.assertEqual(err.exception.code, 'WORK_IN_PROGRESS')
        ensure.assert_not_awaited()

    async def test_retry_after_insert_but_failed_link_reuses_opportunity(self):
        rows = {}
        async def select(table, **kwargs):
            key = kwargs['filters']['id'][3:]
            return [rows[key]] if key in rows else []
        async def insert(table, row):
            self.assertNotIn(row['id'], rows)
            rows[row['id']] = row
            return row
        with patch.object(routing, 'task_context', AsyncMock(return_value=CTX)), \
             patch.object(routing, 'claim_work', AsyncMock(return_value={'acquired': True})), \
             patch.object(routing, 'get_matrix', AsyncMock(return_value=MATRIX)), \
             patch.object(routing, 'sb_select', select), patch.object(routing, 'sb_insert', insert), \
             patch.object(routing, '_mark_changed', AsyncMock()), patch.object(routing, 'fail_work', AsyncMock()), \
             patch.object(routing, 'complete_work', AsyncMock(side_effect=[RuntimeError('link failed'), {}])):
            with self.assertRaises(RuntimeError):
                await routing.route_task('tenant-a', 'task-a', {}, user_id='u', action='existing_matrix', operation_id='op', matrix_id='matrix-a')
            result = await routing.route_task('tenant-a', 'task-a', {}, user_id='u', action='existing_matrix', operation_id='op', matrix_id='matrix-a')
        self.assertEqual(len(rows), 1)
        self.assertEqual(result['opportunity_id'], next(iter(rows)))

    async def test_unauthorized_user_never_creates(self):
        body = task_work.SocialTaskInput(action='calendar', operation_id=UUID('11111111-1111-4111-8111-111111111111'), scheduled_date=date(2027,1,2))
        with patch.object(task_work, '_scope', AsyncMock(return_value=('tenant-a', {}))), \
             patch.object(task_work, 'require_client_role', AsyncMock(side_effect=HTTPException(status_code=403))), \
             patch.object(routing, 'route_task', AsyncMock()) as route:
            with self.assertRaises(HTTPException) as err:
                await task_work.route_social_task('tenant-a', UUID('22222222-2222-4222-8222-222222222222'), body, 'Bearer fake')
        self.assertEqual(err.exception.status_code, 403)
        route.assert_not_awaited()

    async def test_default_operation_is_same_across_tabs_and_extra_is_explicit(self):
        task = UUID('22222222-2222-4222-8222-222222222222')
        first = task_work.SocialTaskInput(action='new_matrix', operation_id=UUID('11111111-1111-4111-8111-111111111111'))
        second = task_work.SocialTaskInput(action='new_matrix', operation_id=UUID('33333333-3333-4333-8333-333333333333'))
        with patch.object(task_work, '_scope', AsyncMock(return_value=('tenant-a', {'team': True}))), \
             patch.object(task_work, 'require_client_role', AsyncMock()), \
             patch.object(task_work, 'require_user_id', AsyncMock(return_value='u')), \
             patch.object(routing, 'route_task', AsyncMock(return_value={'id': 'm1'})) as route:
            await task_work.route_social_task('tenant-a', task, first, 'Bearer fake')
            await task_work.route_social_task('tenant-a', task, second, 'Bearer fake')
            self.assertEqual(route.await_args_list[0].kwargs['operation_id'], route.await_args_list[1].kwargs['operation_id'])
            second.new_content = True
            await task_work.route_social_task('tenant-a', task, second, 'Bearer fake')
            self.assertEqual(route.await_args.kwargs['operation_id'], str(second.operation_id))
