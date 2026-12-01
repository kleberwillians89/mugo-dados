"""Encaminhamento manual idempotente de uma tarefa para Social Media."""
from datetime import datetime, time
from uuid import NAMESPACE_URL, uuid5

from .ig_supabase import sb_insert, sb_select
from .studio_calendar import StudioError, _item_row, load_profile, SAO_PAULO
from .studio_matrix import MATRICES, OPPORTUNITIES, PLATFORM_FORMATS, normalize_request, get_matrix, _mark_changed
from .task_context import task_context, claim_work, complete_work, fail_work


def _id(client_id, task_id, operation_id, kind):
    return str(uuid5(NAMESPACE_URL, f'mugoverso:social:{client_id}:{task_id}:{operation_id}:{kind}'))


async def _ensure(table, client_id, record_id, row):
    async def find():
        rows = await sb_select(table, select='*', filters={'client_id': f'eq.{client_id}', 'id': f'eq.{record_id}'}, limit=1)
        return rows[0] if rows else None
    existing = await find()
    if existing:
        return existing, False
    try:
        result = await sb_insert(table, {'id': record_id, 'client_id': client_id, **row})
        if result:
            return result, True
    except Exception:
        existing = await find()
        if existing:
            return existing, False
        raise
    raise StudioError('WORK_LINK_FAILED', 'Não foi possível confirmar a criação. Tente novamente.')


async def route_task(client_id, task_id, scope, *, user_id, action, operation_id, matrix_id=None, scheduled_date=None):
    ctx = await task_context(client_id, task_id, scope, module='social_media')
    title = str(ctx['task']['title'])[:200]
    c = ctx['context']
    direction = '\n'.join(f'{label}: {c[key]}' for key, label in (
        ('summary', 'Resumo'), ('objective', 'Objetivo'), ('key_message', 'Mensagem'),
        ('audience', 'Público'), ('deadline', 'Prazo'), ('your_part', 'Orientação')) if c.get(key))[:1200]
    module = 'calendar' if action == 'calendar' else 'social_media'
    # Uma chave explícita permite retomar após falha, sem impedir outros entregáveis.
    opportunity_id = _id(client_id, task_id, operation_id, 'opportunity')
    operation_key = f'social-route:{action}:{opportunity_id if module == "social_media" else operation_id}'
    claim = await claim_work(client_id, task_id, module=module, operation_key=operation_key,
                             deliverable=title[:160], brief_id=ctx.get('brief_id'), user_id=user_id)
    if claim.get('link_status') == 'linked':
        if action == 'existing_matrix' and str(claim['record_id']) != str(matrix_id):
            raise StudioError('WORK_ALREADY_LINKED', 'Esta operação já foi concluída em outra matriz.')
        return {'id': claim['record_id'], 'action': action, 'existing': True,
                'opportunity_id': opportunity_id if module == 'social_media' else None}
    if not claim.get('acquired'):
        raise StudioError('WORK_IN_PROGRESS', 'Esta ação já está em andamento. Aguarde e tente novamente.')
    try:
        profile = (await load_profile(client_id))['profile'] if action != 'existing_matrix' else {}
        if action == 'calendar':
            platforms = [p for p in profile.get('editorial_platforms') or [] if p in PLATFORM_FORMATS]
            if not platforms:
                raise StudioError('MATRIX_PLATFORMS_REQUIRED', 'Configure as plataformas no Perfil da Marca.')
            when = datetime.combine(scheduled_date, time(12), tzinfo=SAO_PAULO).isoformat()
            data = {'scheduled_at': when, 'channel': platforms[0], 'format': PLATFORM_FORMATS[platforms[0]][0],
                    'title': title, 'rationale': direction or None}
            rid = _id(client_id, task_id, operation_id, 'calendar')
            await _ensure('studio_calendar_items', client_id, rid, _item_row(client_id, data, user_id=user_id))
        else:
            if action == 'new_matrix':
                request = normalize_request({'focus': direction}, profile)
                rid = _id(client_id, task_id, operation_id, 'matrix')
                await _ensure(MATRICES, client_id, rid, {'week_start': request['week_start'].isoformat(),
                    'platforms': request['platforms'], 'pillars': profile.get('pillars') or [],
                    'focus': request['focus'] or None, 'brief_id': ctx.get('brief_id'), 'created_by': user_id})
            else:
                rid = str(matrix_id)
            matrix = await get_matrix(client_id, rid)
            if matrix.get('status') != 'ativa':
                raise StudioError('MATRIX_NOT_FOUND', 'Escolha uma matriz ativa.')
            platforms = matrix.get('platforms') or []
            pillars = matrix.get('pillars') or []
            if not platforms or not pillars:
                raise StudioError('MATRIX_PILLARS_REQUIRED', 'Configure plataformas e pilares no Perfil da Marca.')
            platform = platforms[0]
            if platform not in PLATFORM_FORMATS:
                raise StudioError('MODULE_INVALID', 'A plataforma desta matriz não está disponível.')
            pillar = pillars[0].get('name') if isinstance(pillars[0], dict) else pillars[0]
            row = {'matrix_id': rid, 'platform': platform, 'pillar': pillar, 'week': 1, 'weekday': 0,
                   'format': PLATFORM_FORMATS[platform][0], 'title': title, 'rationale': direction or None,
                   'status': 'sugerida', 'edited': True, 'guard': [], 'position': len(matrix.get('opportunities') or [])}
            await _ensure(OPPORTUNITIES, client_id, opportunity_id, row)
            await _mark_changed(client_id, rid)
        await complete_work(claim, rid)
        return {'id': rid, 'action': action, 'existing': False,
                'opportunity_id': opportunity_id if module == 'social_media' else None}
    except Exception:
        await fail_work(claim)
        raise
