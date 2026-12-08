"""
Matriz de Conteúdo (trazida da iAgência) — parte da tela Social Media.

A partir dos pilares editoriais do Perfil de Marca e do contexto autorizado da marca (o mesmo cérebro
do Calendário e da Redação: studio_intelligence), a IA sugere oportunidades de conteúdo organizadas por
plataforma, pilar e semanas (4 por padrão, de 1 a 8 quando pedido). A equipe edita, refina, seleciona e descarta; as selecionadas vão
para o Calendário existente como rascunho (origem "matriz") e seguem a aprovação de sempre.

Regras que tornam isso confiável:
* O CÓDIGO confere a saída da IA: plataforma fora do pedido, pilar fora do perfil, semana fora do período
  e formato que a plataforma não tem são descartados; textos são cortados no limite do banco.
* Exportar não duplica: cada oportunidade guarda a pauta criada, e o banco tem índice único em
  studio_calendar_items.matrix_opportunity_id (dois cliques ou duas abas criam uma pauta só).
* Origem "matriz": o "Gerar mês" do Calendário só troca rascunhos com origem "ia", então o que veio
  da Matriz nunca é apagado por uma nova geração.
* Nada aqui cria tarefa: o CRM continua sendo a fonte das tarefas e jobs (fluxo de aprovação de sempre).
"""
from __future__ import annotations

import json
import re
from datetime import date, datetime, time as dtime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

import httpx

from .brand_guard import check as brand_check
from .ig_supabase import sb_delete, sb_insert, sb_insert_many, sb_select, sb_update, sb_rpc
from .studio_calendar import (
    CHANNEL_LABELS, CHANNELS, FORMATS, SAO_PAULO, StudioError, _peak_hour_in_block, best_block_for,
    create_item, language_rule, load_profile,
)
from .studio_engines import throttle
from .studio_intelligence import LIBRARY_RULE, PLANS_RULE, build_content_intelligence, passages_for, to_prompt
from .studio_llm import INT, STR, arr, flag_words, llm_json, obj

MATRICES = "studio_content_matrices"
OPPORTUNITIES = "studio_matrix_opportunities"
ITEMS = "studio_calendar_items"
APPROVAL_EVENTS = "studio_matrix_approval_events"

WEEKS = 4                    # padrão (sem período pedido, a Matriz segue com 4 semanas)
MAX_WEEKS = 8
MAX_OPPORTUNITIES = 80
STATUSES = ("sugerida", "selecionada", "descartada", "exportada")
USER_STATUSES = ("sugerida", "selecionada", "descartada")
# Formatos que cada plataforma tem (os mesmos nomes do Calendário).
PLATFORM_FORMATS: Dict[str, tuple] = {
    "instagram": ("reels", "carrossel", "imagem", "stories"),
    "facebook": ("imagem", "video", "carrossel", "stories"),
    "tiktok": ("video",),
    "linkedin": ("imagem", "carrossel", "video"),
    "youtube": ("video",),
    "pinterest": ("imagem", "carrossel", "video"),
}
PLATFORM_TASKS = {
    "instagram": "Instagram: Reels com gancho nos 3 primeiros segundos, carrossel que ensina ou conta história, imagem única forte, Stories com interação.",
    "facebook": "Facebook: posts que geram conversa e compartilhamento; vídeo curto; público um pouco mais maduro.",
    "tiktok": "TikTok: vídeo nativo, cru, com tendência ou formato da plataforma; gancho imediato; nada com cara de anúncio.",
    "linkedin": "LinkedIn: bastidores, aprendizado, autoridade e números do negócio; tom profissional sem ser frio.",
    "youtube": "YouTube: vídeo (Shorts ou longo) com título buscável e promessa clara.",
    "pinterest": "Pinterest: Pin visual e buscável, com utilidade duradoura, título descritivo e destino coerente.",
}
EDIT_FIELDS = ("platform", "pillar", "week", "weekday", "format", "title", "hook", "angle", "caption_draft", "rationale", "script", "visual_idea")
LIMITS = {"title": 200, "hook": 400, "angle": 600, "caption_draft": 4000, "rationale": 1200, "pillar": 120, "script": 4000, "visual_idea": 2000}

ROLE = ("Você é estrategista de conteúdo e social media sênior de agência. Monta a matriz de conteúdo do próximo "
        "mês para a marca descrita nos DADOS: oportunidades concretas, ligadas aos pilares editoriais da marca, ao "
        "que já performou, ao que vendeu e ao momento do negócio. Cada oportunidade é uma pauta que dá para produzir.")

OPPORTUNITY_SCHEMA = obj({"plataforma": STR, "pilar": STR, "semana": INT, "dia_semana": INT, "formato": STR,
                          "titulo": STR, "gancho": STR, "angulo": STR, "legenda": STR, "por_que": STR})
MATRIX_SCHEMA = obj({"resumo": STR, "oportunidades": arr(OPPORTUNITY_SCHEMA)})


# ---------------------------------------------------------------- utilidades

def _clip(value: Any, limit: int) -> str:
    return re.sub(r"\s*[—–]\s*", ", ", str(value or "")).strip()[:limit]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def next_monday(today: Optional[date] = None) -> date:
    today = today or datetime.now(SAO_PAULO).date()
    return today + timedelta(days=(7 - today.weekday()) % 7 or 7)


def _pillar_names(profile: Dict[str, Any]) -> List[str]:
    return [p["name"] for p in profile.get("pillars") or [] if p.get("name")]


def _match_pillar(value: Any, pillars: Iterable[str]) -> Optional[str]:
    wanted = str(value or "").strip().lower()
    for name in pillars:
        if name.lower() == wanted:
            return name
    return None


def normalize_request(data: Dict[str, Any], profile: Dict[str, Any], *, today: Optional[date] = None) -> Dict[str, Any]:
    """Plano automático: o corpo legado não altera as premissas salvas no Perfil da marca."""
    pillars_all = _pillar_names(profile)
    if not pillars_all:
        raise StudioError("MATRIX_PILLARS_REQUIRED")
    platforms = [p for p in dict.fromkeys(profile.get("editorial_platforms") or []) if p in CHANNELS]
    if not platforms:
        raise StudioError("MATRIX_PLATFORMS_REQUIRED")
    today = today or datetime.now(SAO_PAULO).date()
    specific = profile.get("posts_per_week_by_platform") if isinstance(profile.get("posts_per_week_by_platform"), dict) else {}
    quotas = {p: max(1, min(14, int(specific[p]))) for p in platforms if specific.get(p)}
    configured_total = max(1, min(14, int(profile.get("posts_per_week") or 3)))
    # Frequências específicas são pisos exatos das redes configuradas. Quando somente algumas
    # redes têm ritmo próprio, o restante do total continua disponível para as demais.
    total = max(configured_total, sum(quotas.values())) if quotas else configured_total
    weeks, week_start = request_period(data, today)
    if total * weeks > MAX_OPPORTUNITIES:
        raise StudioError("MATRIX_FREQUENCY_TOO_HIGH")
    focus = data.get("focus") if isinstance(data.get("focus"), str) else data.get("briefing")
    return {"week_start": week_start, "weeks": weeks, "platforms": platforms, "pillars": pillars_all,
            "posts_per_week": total, "platform_quotas": quotas,
            # Foco vem do Briefing (não é premissa do perfil): direciona o período sem mudar plataformas nem ritmo.
            "focus": _clip(focus, 1000) if isinstance(focus, str) else ""}


def request_period(data: Dict[str, Any], today: date) -> tuple[int, date]:
    """Período pedido: ``weeks`` (1 a 8) e ``start`` (data). Sem nada, 4 semanas a partir da próxima segunda.

    O início sempre cai numa segunda (a semana da data pedida); dias que já passaram são remarcados no export."""
    try:
        raw_weeks = data.get("weeks")
        weeks = WEEKS if raw_weeks is None or raw_weeks == "" else int(raw_weeks)
    except (TypeError, ValueError):
        raise StudioError("MATRIX_PERIOD_INVALID", "Período inválido: escolha de 1 a 8 semanas.")
    if not 1 <= weeks <= MAX_WEEKS:
        raise StudioError("MATRIX_PERIOD_INVALID", "Período inválido: escolha de 1 a 8 semanas.")
    raw = data.get("start")
    if not raw:
        return weeks, next_monday(today)
    try:
        start = date.fromisoformat(str(raw)[:10])
    except ValueError:
        raise StudioError("MATRIX_PERIOD_INVALID", "Data de início inválida.")
    if start < today - timedelta(days=6) or start > today + timedelta(days=180):
        raise StudioError("MATRIX_PERIOD_INVALID", "A data de início precisa ser desta semana até 6 meses à frente.")
    return weeks, start - timedelta(days=start.weekday())


def weeks_for_deadline(deadline: Any, today: Optional[date] = None) -> Optional[int]:
    """Prazo do briefing → quantas semanas a Matriz cobre (da próxima segunda até o prazo, 1 a 8)."""
    try:
        end = date.fromisoformat(str(deadline)[:10])
    except (TypeError, ValueError):
        return None
    start = next_monday(today or datetime.now(SAO_PAULO).date())
    if end < start:
        return 1
    return max(1, min(MAX_WEEKS, (end - start).days // 7 + 1))


def week_dates(start: date, week: int) -> tuple[date, date]:
    first = start + timedelta(days=7 * (week - 1))
    return first, first + timedelta(days=6)


def clean_opportunity(raw: Dict[str, Any], *, platforms: List[str], pillars: List[str], weeks: int = WEEKS) -> Optional[Dict[str, Any]]:
    """Uma oportunidade da IA, conferida campo a campo. None = descartada."""
    platform = str(raw.get("plataforma") or "").strip().lower()
    platform = {"ig": "instagram", "fb": "facebook", "tik tok": "tiktok", "yt": "youtube"}.get(platform, platform)
    if platform not in platforms:
        return None
    pillar = _match_pillar(raw.get("pilar"), pillars)
    title = _clip(raw.get("titulo"), LIMITS["title"])
    if not pillar or not title:
        return None
    try:
        week = int(raw.get("semana"))
    except (TypeError, ValueError):
        return None
    if not 1 <= week <= weeks:
        return None
    try:
        weekday = int(raw.get("dia_semana"))
    except (TypeError, ValueError):
        weekday = 1
    weekday = weekday if 0 <= weekday <= 6 else 1
    fmt = str(raw.get("formato") or "").strip().lower()
    allowed = PLATFORM_FORMATS[platform]
    fmt = fmt if fmt in allowed else allowed[0]
    return {"platform": platform, "pillar": pillar, "week": week, "weekday": weekday, "format": fmt, "title": title,
            "hook": _clip(raw.get("gancho"), LIMITS["hook"]) or None, "angle": _clip(raw.get("angulo"), LIMITS["angle"]) or None,
            "caption_draft": _clip(raw.get("legenda"), LIMITS["caption_draft"]) or None,
            "rationale": _clip(raw.get("por_que"), LIMITS["rationale"]) or None}


def _guard(op: Dict[str, Any], avoid: List[str], context: str) -> List[Dict[str, str]]:
    text = "\n".join(str(op.get(k) or "") for k in ("title", "hook", "angle", "caption_draft"))
    issues = [g for g in brand_check(text, avoid=avoid, context=context) if g.get("type") != "palavra_proibida"]
    words = flag_words(text, avoid)
    if words:
        issues.append({"type": "palavra_evitar", "text": ", ".join(words), "fix": f"Palavra a evitar: {', '.join(words)}"})
    return issues[:6]


def cap_to_plan(items: List[Dict[str, Any]], request: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Aplica o ritmo do Perfil sem multiplicá-lo pela quantidade de plataformas."""
    count: Dict[tuple, int] = {}
    per_week: Dict[int, int] = {}
    quotas = request.get("platform_quotas") or {}
    out: List[Dict[str, Any]] = []
    for it in items:
        key = (it["platform"], it["week"])
        if it["platform"] in quotas and count.get(key, 0) >= int(quotas[it["platform"]]):
            continue
        if per_week.get(it["week"], 0) >= int(request["posts_per_week"]):
            continue
        count[key] = count.get(key, 0) + 1
        per_week[it["week"]] = per_week.get(it["week"], 0) + 1
        out.append(it)
    return out[:MAX_OPPORTUNITIES]


MANUAL_TITLE = "Pauta a definir"
MANUAL_RATIONALE = "Criada sem IA: escreva o tema, o gancho e a legenda à mão."
_WEEKDAYS = (1, 3, 5, 2, 4, 6, 0)


def blank_plan(req: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Grade da Matriz sem IA: o ritmo do Perfil (plataforma × pilar × semana) com pautas em branco para preencher.

    Respeita as cotas por rede e o total por semana (cap_to_plan); pilares e dias se revezam."""
    platforms = list(req["platforms"])
    pillars = list(req["pillars"]) or ["Geral"]
    quotas = {p: int(q) for p, q in (req.get("platform_quotas") or {}).items() if p in platforms}
    per_week = int(req["posts_per_week"])
    out: List[Dict[str, Any]] = []
    pillar_turn = 0
    for week in range(1, int(req.get("weeks") or WEEKS) + 1):
        order = [p for p in platforms for _ in range(quotas.get(p, 0))]
        free = [p for p in platforms if p not in quotas] or platforms
        i = 0
        while len(order) < per_week:
            order.append(free[i % len(free)])
            i += 1
        for slot, platform in enumerate(order[:per_week]):
            pillar = pillars[pillar_turn % len(pillars)]
            pillar_turn += 1
            out.append({"platform": platform, "pillar": pillar, "week": week, "weekday": _WEEKDAYS[slot % len(_WEEKDAYS)],
                        "format": PLATFORM_FORMATS[platform][0], "title": f"{MANUAL_TITLE}: {pillar}"[:LIMITS["title"]],
                        "hook": None, "angle": None, "caption_draft": None, "rationale": MANUAL_RATIONALE})
    return cap_to_plan(out, req)


def build_prompt(req: Dict[str, Any], profile: Dict[str, Any], intel: Dict[str, Any], recent: Optional[List[Dict[str, Any]]] = None) -> str:
    start: date = req["week_start"]
    total_weeks = int(req.get("weeks") or WEEKS)
    weeks = "\n".join(f"- Semana {w}: {week_dates(start, w)[0].strftime('%d/%m')} a {week_dates(start, w)[1].strftime('%d/%m')}"
                      for w in range(1, total_weeks + 1))
    pillars = [p for p in profile.get("pillars") or [] if p.get("name") in req["pillars"]]
    return (
        f"PERÍODO ({total_weeks} semana{'s' if total_weeks > 1 else ''}, começando na segunda):\n{weeks}\n"
        f"\nPLATAFORMAS E COMO PENSAR CADA UMA:\n" + "\n".join(f"- {p} ({', '.join(PLATFORM_FORMATS[p])}): {PLATFORM_TASKS[p]}" for p in req["platforms"])
        + f"\n\nPILARES EDITORIAIS (use exatamente estes nomes; respeite o peso de cada um):\n{json.dumps(pillars, ensure_ascii=False)}"
        + f"\n\nRITMO TOTAL: exatamente {req['posts_per_week']} oportunidade(s) por semana, somadas entre todas as plataformas; "
          "não multiplique pela quantidade de plataformas. "
        + (f"Use exatamente estas quantidades por rede e distribua o restante entre as demais: "
           f"{json.dumps(req['platform_quotas'], ensure_ascii=False)}."
           if req["platform_quotas"] else "Escolha a distribuição mais pertinente à estratégia da marca.")
        + f"\n\nCada oportunidade: plataforma (um dos nomes acima, minúsculo), pilar, semana (1 a {total_weeks}), dia_semana "
          "(0 = segunda ... 6 = domingo), formato (um dos da plataforma), título da pauta, gancho (primeira frase ou cena), "
          "ângulo (o que torna esta pauta diferente), rascunho de legenda e por que (cite o dado da marca que sustenta). "
          "Sem travessão. Não invente oferta, preço, número ou prazo que não esteja nos DADOS."
        + "\n\nVARIEDADE: cada gancho começa de um jeito diferente (as 3 primeiras palavras não se repetem), nunca duas pautas "
          "seguidas com o mesmo ângulo, a mesma CTA no máximo 2 vezes, e nada parecido com outra oportunidade nem com o que já foi planejado "
          "recentemente (abaixo). Legenda enxuta, até 600 caracteres."
        + (f"\nJÁ PLANEJADO RECENTEMENTE (não repetir tema nem abertura):\n{json.dumps(recent, ensure_ascii=False)}" if recent else "")
        + f"\n{PLANS_RULE}"
        + "\nAlém das oportunidades: um resumo da estratégia do período em 2 frases."
        + (f"\n\nFOCO DO PERÍODO (briefing aprovado pela equipe; PRIORIDADE MÁXIMA, sem fugir dos pilares):\n{req['focus']}" if req.get("focus") else "")
        + f"\n\nDADOS DA MARCA:\n{to_prompt(intel)}\n\n{language_rule(profile)}"
    )


def _guard_context(profile: Dict[str, Any], intel: Dict[str, Any], focus: str = "") -> str:
    return json.dumps({"foco": focus, "marca": profile, "negocio": intel.get("negocio"),
                       "vendas_por_origem": intel.get("vendas_por_origem"), "campanhas_ativas": intel.get("campanhas_ativas")},
                      ensure_ascii=False, default=str)


# ---------------------------------------------------------------- leitura

async def list_matrices(client_id: str, *, month: Optional[str] = None, include_archived: bool = False) -> List[Dict[str, Any]]:
    filters = {"client_id": f"eq.{client_id}"}
    if not include_archived:
        filters["status"] = "eq.ativa"
    if not month:
        return await sb_select(MATRICES, select="*", filters=filters, order="created_at.desc", limit=20)
    try:
        first = date.fromisoformat(month + "-01")
        next_month = (first.replace(day=28) + timedelta(days=4)).replace(day=1)
    except (ValueError, TypeError):
        raise StudioError("MATRIX_PERIOD_INVALID", "Escolha um mês válido.") from None
    filters["and"] = f"(week_start.gte.{first-timedelta(days=55)},week_start.lt.{next_month})"
    # Include matrices that overlap the month, even if their Monday is in
    # the previous month. Page until exhaustion, not a latest-20 cutoff.
    result = []
    offset = 0
    while True:
        rows = await sb_select(MATRICES, select="*", filters=filters,
                               order="created_at.desc,id.desc", limit=100, offset=offset)
        for row in rows:
            start = date.fromisoformat(str(row["week_start"])[:10])
            weeks = min(8, max(1, int(row.get("weeks") or 4)))
            if start < next_month and start + timedelta(days=7*weeks) > first:
                result.append(row)
        if len(rows) < 100:
            return result
        offset += len(rows)


async def get_matrix(client_id: str, matrix_id: str) -> Dict[str, Any]:
    rows = await sb_select(MATRICES, select="*", filters={"client_id": f"eq.{client_id}", "id": f"eq.{matrix_id}"}, limit=1)
    if not rows:
        raise StudioError("MATRIX_NOT_FOUND")
    ops = await sb_select(OPPORTUNITIES, select="*", filters={"client_id": f"eq.{client_id}", "matrix_id": f"eq.{matrix_id}"},
                          order="week.asc,platform.asc,position.asc", limit=MAX_OPPORTUNITIES + 20)
    events = await sb_select(APPROVAL_EVENTS, select="*",
                             filters={"client_id": f"eq.{client_id}", "matrix_id": f"eq.{matrix_id}"},
                             order="created_at.asc", limit=300)
    active = [op for op in ops if op.get("status") != "descartada"]
    target = int(rows[0].get("target_count") or len(active))
    return {**rows[0], "target_count": target, "generated_count": len(active),
            "missing_count": max(0, target - len(active)), "approval_events": events, "opportunities": ops}


async def _opportunity(client_id: str, opportunity_id: str, *, matrix_id: Optional[str] = None) -> Dict[str, Any]:
    filters = {"client_id": f"eq.{client_id}", "id": f"eq.{opportunity_id}"}
    if matrix_id is not None:
        filters["matrix_id"] = f"eq.{matrix_id}"
    rows = await sb_select(OPPORTUNITIES, select="*", filters=filters, limit=1)
    if not rows or (matrix_id is not None and (
        rows[0].get("client_id") != client_id or str(rows[0].get("id")) != opportunity_id
        or str(rows[0].get("matrix_id")) != matrix_id
    )):
        raise StudioError("OPPORTUNITY_NOT_FOUND")
    return rows[0]


async def _linked_focus(client_id: str, matrix_id: Any) -> str:
    if not matrix_id:
        return ""
    rows = await sb_select(MATRICES, select="focus", filters={"client_id": f"eq.{client_id}", "id": f"eq.{matrix_id}"}, limit=1)
    return _clip(rows[0].get("focus"), 1000) if rows else ""


# ---------------------------------------------------------------- geração

async def generate(client_id: str, data: Dict[str, Any], *, user_id: str, today: Optional[date] = None) -> Dict[str, Any]:
    profile = (await load_profile(client_id))["profile"]
    data = dict(data)
    brief_snapshot: Optional[Dict[str, Any]] = None
    brief_id = str(data.get("brief_id") or "").strip() or None
    if brief_id:
        from .studio_briefs import brief_text, get_brief
        brief = await get_brief(client_id, brief_id, team=True)
        if brief.get("status") == "arquivado":
            raise StudioError("MATRIX_BRIEF_INVALID")
        data["focus"] = brief_text(brief)
        content = brief.get("brief") or {}
        brief_snapshot = {"id": brief_id, "title": content.get("title"), "summary": content.get("summary"),
                          "objective": content.get("objective"), "audience": content.get("audience"),
                          "deadline": content.get("deadline"), "goal": content.get("goal"),
                          "deliverables": content.get("deliverables") or [], "avoid": content.get("avoid") or []}
    req = normalize_request(data, profile, today=today)
    if data.get("manual") is True:
        # Explicit user choice: no provider, research, throttle, or generated placeholders.
        matrix = await sb_insert(MATRICES, {
            "client_id": client_id, "week_start": req["week_start"].isoformat(),
            "weeks": req["weeks"], "platforms": req["platforms"],
            "pillars": [p for p in profile.get("pillars") or [] if p.get("name") in req["pillars"]],
            "focus": req["focus"] or None, "brief_id": brief_id, "brief_snapshot": brief_snapshot,
            "target_count": None, "notes": [], "created_by": user_id,
        })
        if not matrix or not matrix.get("id"):
            raise StudioError("MATRIX_SAVE_FAILED")
        return await get_matrix(client_id, matrix["id"])
    expected = req["posts_per_week"] * req["weeks"]
    intel: Dict[str, Any] = {}
    manual: Optional[str] = None

    async def attempt(attempt_prompt: str) -> tuple:
        raw = await llm_json(client_id=client_id, instructions=ROLE, prompt=attempt_prompt,
                             schema_name="studio_content_matrix", schema=MATRIX_SCHEMA, temperature=0.7, timeout=150)
        cleaned = [c for c in (clean_opportunity(r, platforms=req["platforms"], pillars=req["pillars"], weeks=req["weeks"])
                               for r in raw.get("oportunidades") or [] if isinstance(r, dict)) if c]
        return raw, cleaned, cap_to_plan(cleaned, req)

    # A IA raramente acerta a contagem exata (ou erra um pilar/semana): antes a matriz inteira era recusada.
    # Agora tenta de novo uma vez e, se ainda faltar, salva o que veio e avisa o que falta.
    from .platform_ai import is_ai_failure, manual_reason, release_hit
    try:
        throttle(client_id)
        intel = await build_content_intelligence(client_id)
        from .content_variety import recent_content
        prompt = build_prompt(req, profile, intel, recent=await recent_content(client_id))
        raw, cleaned, items = await attempt(prompt)
        if not items:
            raise StudioError("AI_INVALID_OUTPUT")
    except Exception as exc:  # noqa: BLE001 — sem IA, a matriz nasce em branco no ritmo do Perfil
        if not is_ai_failure(exc):
            raise
        print(f"[studio][matrix] manual_fallback client_id={client_id} code={getattr(exc, 'code', type(exc).__name__)}")
        release_hit()
        manual = manual_reason(exc)
        raw, cleaned, items = {}, [], blank_plan(req)
    discarded_total = len(raw.get("oportunidades") or []) - len(cleaned)
    if len(items) < expected and not manual:
        try:
            missing_count = expected - len(items)
            retry_prompt = (prompt + f"\n\nCOMPLEMENTO: já existem {len(items)} pautas válidas. Gere somente {missing_count} novas pautas "
                            "para completar o plano. Não repita título, tema, gancho, plataforma/semana das pautas abaixo:\n"
                            + json.dumps(items, ensure_ascii=False))
            retry_raw, retry_cleaned, retry_items = await attempt(retry_prompt)
            discarded_total += len(retry_raw.get("oportunidades") or []) - len(retry_cleaned)
            seen = {_clip(it.get("title"), 200).lower() for it in items}
            additions = []
            for candidate in retry_items:
                key = _clip(candidate.get("title"), 200).lower()
                if key not in seen:
                    seen.add(key)
                    additions.append(candidate)
                else:
                    discarded_total += 1
            items = cap_to_plan(items + additions, req)
            if retry_raw.get("resumo") and not raw.get("resumo"):
                raw["resumo"] = retry_raw["resumo"]
        except StudioError:
            pass
    if not items:
        raise StudioError("AI_INVALID_OUTPUT")
    notes: List[str] = [f"{manual} A grade tem {len(items)} pautas em branco no ritmo do Perfil."] if manual else []
    if len(items) < expected:
        notes.append(f"A IA sugeriu {len(items)} de {expected} pautas planejadas. Faltam {expected - len(items)}; use Gerar pautas restantes ou complete à mão.")
    if discarded_total > 0:
        notes.append(f"{discarded_total} sugestão(ões) da IA fora da plataforma, do pilar, da semana ou repetidas foram descartadas.")
    missing = [p for p in req["platforms"] if not any(i["platform"] == p for i in items)]
    if missing and not manual:
        notes.append(f"A IA não sugeriu nada para {', '.join(CHANNEL_LABELS[p] for p in missing)}. Gere de novo ou crie à mão.")
    pillars = [p for p in profile.get("pillars") or [] if p.get("name") in req["pillars"]]
    matrix = await sb_insert(MATRICES, {
        "client_id": client_id, "week_start": req["week_start"].isoformat(), "platforms": req["platforms"],
        **({"weeks": req["weeks"]} if req["weeks"] != WEEKS else {}),
        "pillars": pillars, "focus": req["focus"] or None, "brief_id": brief_id, "brief_snapshot": brief_snapshot,
        "target_count": expected, "summary": _clip(raw.get("resumo"), 1200) or None,
        "notes": notes, "created_by": user_id,
    })
    if not matrix or not matrix.get("id"):
        raise StudioError("MATRIX_SAVE_FAILED")
    avoid = list(profile.get("keywords_avoid") or [])
    context = _guard_context(profile, intel, req["focus"])
    rows = [{**it, "matrix_id": matrix["id"], "client_id": client_id, "position": i, "status": "sugerida",
             "guard": _guard(it, avoid, context)} for i, it in enumerate(items)]
    await sb_insert_many(OPPORTUNITIES, rows)
    return await get_matrix(client_id, matrix["id"])


async def complete(client_id: str, matrix_id: str) -> Dict[str, Any]:
    """Gera somente o que falta, preservando pautas e edições existentes."""
    matrix = await get_matrix(client_id, matrix_id)
    missing = int(matrix.get("missing_count") or 0)
    if missing <= 0:
        return matrix
    profile = (await load_profile(client_id))["profile"]
    req = normalize_request({"weeks": matrix.get("weeks"), "start": matrix.get("week_start"),
                             "focus": matrix.get("focus") or ""}, profile,
                            today=date.fromisoformat(str(matrix["week_start"])[:10]))
    req["week_start"] = date.fromisoformat(str(matrix["week_start"])[:10])
    req["platforms"] = [p for p in matrix.get("platforms") or [] if p in PLATFORM_FORMATS]
    req["pillars"] = _pillar_names({"pillars": matrix.get("pillars") or []})
    req["posts_per_week"] = max(1, (int(matrix.get("target_count") or 1) + int(matrix.get("weeks") or WEEKS) - 1)
                                // int(matrix.get("weeks") or WEEKS))
    intel: Dict[str, Any] = {}
    from .platform_ai import is_ai_failure, release_hit
    try:
        throttle(client_id)
        intel = await build_content_intelligence(client_id)
        existing = [{k: op.get(k) for k in ("platform", "pillar", "week", "weekday", "format", "title", "hook", "angle")}
                    for op in matrix.get("opportunities") or []]
        prompt = (build_prompt(req, profile, intel, recent=existing)
                  + f"\n\nCOMPLEMENTO DA MATRIZ {matrix_id}: gere somente {missing} pautas novas. "
                    "Não reescreva nem repita nenhuma pauta existente. Responda apenas com as pautas restantes.")
        raw = await llm_json(client_id=client_id, instructions=ROLE, prompt=prompt,
                             schema_name="studio_content_matrix_complete", schema=MATRIX_SCHEMA, temperature=0.7, timeout=150)
        candidates = [c for c in (clean_opportunity(r, platforms=req["platforms"], pillars=req["pillars"], weeks=req["weeks"])
                                  for r in raw.get("oportunidades") or [] if isinstance(r, dict)) if c]
        existing_keys = {_clip(op.get("title"), 200).lower() for op in matrix.get("opportunities") or []}
        additions: List[Dict[str, Any]] = []
        for candidate in candidates:
            key = _clip(candidate.get("title"), 200).lower()
            if key not in existing_keys:
                existing_keys.add(key)
                additions.append(candidate)
            if len(additions) >= missing:
                break
        if not additions:
            raise StudioError("AI_INVALID_OUTPUT")
    except Exception as exc:  # noqa: BLE001 — sem IA, entram pautas em branco nas semanas que faltam
        if not is_ai_failure(exc):
            raise
        print(f"[studio][matrix] manual_complete client_id={client_id} code={getattr(exc, 'code', type(exc).__name__)}")
        release_hit()
        current = [{k: op.get(k) for k in ("platform", "week")} for op in matrix.get("opportunities") or []
                   if op.get("status") != "descartada"]
        additions = [it for it in cap_to_plan(current + blank_plan(req), req) if it.get("rationale") == MANUAL_RATIONALE][:missing]
        if not additions:
            raise StudioError("MATRIX_COMPLETE_NOTHING", "Não há espaço no ritmo do Perfil para novas pautas.") from None
    avoid = list(profile.get("keywords_avoid") or [])
    context = _guard_context(profile, intel, str(matrix.get("focus") or ""))
    position = max((int(op.get("position") or 0) for op in matrix.get("opportunities") or []), default=-1) + 1
    rows = [{**it, "matrix_id": matrix_id, "client_id": client_id, "position": position + index,
             "status": "sugerida", "guard": _guard(it, avoid, context)} for index, it in enumerate(additions)]
    await sb_insert_many(OPPORTUNITIES, rows)
    await _mark_changed(client_id, matrix_id)
    return await get_matrix(client_id, matrix_id)


async def set_briefing(client_id: str, matrix_id: str, *, brief_id: Optional[str], focus: Optional[str]) -> Dict[str, Any]:
    """Substitui ou remove o direcionamento somente por ação explícita."""
    await get_matrix(client_id, matrix_id)
    snapshot = None
    clean_focus = _clip(focus, 1000) if focus else None
    if brief_id:
        from .studio_briefs import brief_text, get_brief
        brief = await get_brief(client_id, brief_id, team=True)
        if brief.get("status") == "arquivado":
            raise StudioError("MATRIX_BRIEF_INVALID")
        content = brief.get("brief") or {}
        clean_focus = brief_text(brief)
        snapshot = {"id": brief_id, "title": content.get("title"), "summary": content.get("summary"),
                    "objective": content.get("objective"), "audience": content.get("audience"),
                    "deadline": content.get("deadline"), "goal": content.get("goal"),
                    "deliverables": content.get("deliverables") or [], "avoid": content.get("avoid") or []}
    rows = await sb_update(MATRICES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{matrix_id}"},
                           patch={"brief_id": brief_id, "brief_snapshot": snapshot, "focus": clean_focus,
                                  "approval_status": "rascunho", "updated_at": _now().isoformat()})
    if not rows:
        raise StudioError("MATRIX_NOT_FOUND")
    return await get_matrix(client_id, matrix_id)


async def set_period(client_id: str, matrix_id: str, *, weeks: int, start: str, today: Optional[date] = None) -> Dict[str, Any]:
    """Altera o período sem reescrever pautas; posts já exportados permanecem protegidos no Calendário."""
    matrix = await get_matrix(client_id, matrix_id)
    if any(op.get("status") == "exportada" or op.get("calendar_item_id") for op in matrix.get("opportunities") or []):
        raise StudioError("MATRIX_PERIOD_EXPORTED")
    parsed_weeks, parsed_start = request_period({"weeks": weeks, "start": start}, today or datetime.now(SAO_PAULO).date())
    max_used = max((int(op.get("week") or 1) for op in matrix.get("opportunities") or [] if op.get("status") != "descartada"), default=1)
    if parsed_weeks < max_used:
        raise StudioError("MATRIX_PERIOD_HAS_CONTENT")
    rows = await sb_update(MATRICES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{matrix_id}"},
                           patch={"weeks": parsed_weeks, "week_start": parsed_start.isoformat(),
                                  "approval_status": "rascunho", "updated_at": _now().isoformat()})
    if not rows:
        raise StudioError("MATRIX_NOT_FOUND")
    return await get_matrix(client_id, matrix_id)


async def _mark_changed(client_id: str, matrix_id: str) -> None:
    await sb_update(MATRICES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{matrix_id}"},
                    patch={"approval_status": "rascunho", "updated_at": _now().isoformat()})


def _approval_snapshot(matrix: Dict[str, Any]) -> Dict[str, Any]:
    return {"matrix": {k: matrix.get(k) for k in ("id", "week_start", "weeks", "platforms", "pillars", "focus", "brief_id", "summary")},
            "opportunities": [{k: op.get(k) for k in EDIT_FIELDS + ("id", "status")} for op in matrix.get("opportunities") or []]}


def _matches_submitted_plan(snapshot: Dict[str, Any], matrix: Dict[str, Any]) -> bool:
    """Compare the exact submitted plan, allowing only confirmed calendar export.
    Order may change after a write, but the same IDs and every editorial field must match.
    """
    if not isinstance(snapshot, dict):
        return False
    current = _approval_snapshot(matrix)
    if snapshot.get("matrix") != current["matrix"]:
        return False
    before_rows = snapshot.get("opportunities")
    if not isinstance(before_rows, list) or len(before_rows) != len(current["opportunities"]):
        return False
    before = {op.get("id"): op for op in before_rows if isinstance(op, dict)}
    if len(before) != len(before_rows):
        return False
    linked_ids = {op.get("id") for op in matrix.get("opportunities", []) if op.get("calendar_item_id")}
    for op in current["opportunities"]:
        original = before.pop(op.get("id"), None)
        if original is None:
            return False
        if original == op:
            continue
        if (op.get("id") in linked_ids and op.get("status") == "exportada"
                and original.get("status") in ("sugerida", "selecionada")
                and {**op, "status": original["status"]} == original):
            continue
        return False
    return not before


async def _transition_review(client_id: str, matrix: Dict[str, Any], action: str, *,
                             actor_id: str, actor_name: str, comment: Optional[str] = None) -> Dict[str, Any]:
    try:
        rpc = "resubmit_legacy_matrix_review" if action == "submit" and matrix.get("approval_status") == "aprovada" else "transition_matrix_review"
        result = await sb_rpc(rpc, {
            "p_client_id": client_id, "p_matrix_id": str(matrix["id"]),
            "p_expected_status": matrix.get("approval_status") or "rascunho",
            "p_expected_version": int(matrix.get("approval_version") or 0),
            "p_action": action, "p_actor_id": actor_id, "p_actor_name": actor_name[:120],
            "p_comment": comment,
        })
    except Exception as exc:
        detail = str(exc)
        if isinstance(exc, httpx.HTTPStatusError) and exc.response is not None:
            try:
                detail = str(exc.response.json().get("message") or "")
            except (ValueError, AttributeError):
                detail = ""
        for code in ("MATRIX_NOT_FOUND", "MATRIX_REVIEW_CHANGED", "MATRIX_NOT_IN_REVIEW", "MATRIX_NOTHING_SELECTED", "COMMENT_REQUIRED"):
            if code in detail:
                raise StudioError(code) from None
        raise
    if not isinstance(result, dict) or not result.get("id"):
        raise StudioError("CREATE_FAILED")
    return await get_matrix(client_id, str(matrix["id"]))


async def submit_approval(client_id: str, matrix_id: str, *, actor_id: str, actor_name: str) -> Dict[str, Any]:
    matrix = await get_matrix(client_id, matrix_id)
    if matrix.get("approval_status") == "em_revisao":
        return matrix
    return await _transition_review(client_id, matrix, "submit", actor_id=actor_id, actor_name=actor_name)


async def approval_comment(client_id: str, matrix_id: str, *, opportunity_id: Optional[str], comment: str,
                           actor_id: str, actor_name: str) -> Dict[str, Any]:
    matrix = await get_matrix(client_id, matrix_id)
    if matrix.get("approval_status") != "em_revisao":
        raise StudioError("MATRIX_NOT_IN_REVIEW")
    if opportunity_id and not any(str(op.get("id")) == opportunity_id for op in matrix.get("opportunities") or []):
        raise StudioError("OPPORTUNITY_NOT_FOUND")
    await sb_insert(APPROVAL_EVENTS, {"client_id": client_id, "matrix_id": matrix_id,
                                      "opportunity_id": opportunity_id, "version": int(matrix.get("approval_version") or 1),
                                      "action": "comentario", "comment": _clip(comment, 2000),
                                      "actor_id": actor_id, "actor_name": actor_name[:120] or None})
    return await get_matrix(client_id, matrix_id)


def _submitted(matrix: Dict[str, Any]) -> Dict[str, Any]:
    version = matrix.get("approval_version")
    event = next((e for e in reversed(matrix.get("approval_events") or [])
                  if e.get("action") == "enviada" and e.get("version") == version), None)
    if not event or not _matches_submitted_plan(event.get("snapshot"), matrix):
        raise StudioError("MATRIX_REVIEW_CHANGED")
    return event


async def decide_approval(client_id: str, matrix_id: str, *, decision: str, comment: Optional[str],
                          actor_id: str, actor_name: str, expected_version: Optional[int] = None,
                          final: bool = False) -> Dict[str, Any]:
    matrix = await get_matrix(client_id, matrix_id)
    if matrix.get("approval_status") != ("em_aprovacao_final" if final else "em_revisao"):
        raise StudioError("MATRIX_NOT_IN_REVIEW")
    if expected_version is not None and matrix.get("approval_version") != expected_version:
        raise StudioError("MATRIX_REVIEW_CHANGED")
    _submitted(matrix)
    if decision not in ("aprovar", "solicitar_ajuste"):
        raise StudioError("ACTION_INVALID")
    action = ("final_" if final else "internal_") + ("approve" if decision == "aprovar" else "changes")
    return await _transition_review(client_id, matrix, action, actor_id=actor_id, actor_name=actor_name, comment=comment)


async def forward_final(client_id: str, matrix_id: str, *, actor_id: str, actor_name: str, expected_version: int) -> Dict[str, Any]:
    matrix = await get_matrix(client_id, matrix_id)
    if matrix.get("approval_status") != "aprovada" or matrix.get("approval_version") != expected_version:
        raise StudioError("MATRIX_REVIEW_CHANGED")
    _submitted(matrix)
    return await _transition_review(client_id, matrix, "forward_final", actor_id=actor_id, actor_name=actor_name)


def _final_summary(matrix: Dict[str, Any]) -> Dict[str, Any]:
    return {k: matrix.get(k) for k in ("id", "week_start", "weeks", "approval_status", "approval_version")}


async def final_queue(client_id: str, month: str) -> List[Dict[str, Any]]:
    return [_final_summary(m) for m in await list_matrices(client_id, month=month)
            if m.get("approval_status") == "em_aprovacao_final"]


async def final_preview(client_id: str, matrix_id: str) -> Dict[str, Any]:
    matrix = await get_matrix(client_id, matrix_id)
    if matrix.get("status") != "ativa" or matrix.get("approval_status") != "em_aprovacao_final":
        raise StudioError("MATRIX_NOT_FOUND")
    event = _submitted(matrix)
    if not any(e.get("action") == "aprovada" and e.get("version") == matrix.get("approval_version")
               for e in matrix.get("approval_events") or []):
        raise StudioError("MATRIX_REVIEW_CHANGED")
    # The final reviewer sees the submitted themes only; never internal brief,
    # notes, directions, actor IDs, captions, or unsubmitted working data.
    snapshot = event["snapshot"]
    safe = {"matrix": {k: snapshot["matrix"].get(k) for k in ("week_start", "weeks")},
            "opportunities": [{k: o.get(k) for k in ("id", "platform", "pillar", "format", "title", "week", "weekday", "status")}
                              for o in snapshot["opportunities"] if o.get("status") != "descartada"]}
    return {**_final_summary(matrix), "approval_events": [{**{k: event.get(k) for k in ("id", "version", "action", "created_at")},
                                                             "snapshot": safe}]}


# ---------------------------------------------------------------- edição

def _clean_patch(patch: Dict[str, Any]) -> Dict[str, Any]:
    clean: Dict[str, Any] = {}
    for key in EDIT_FIELDS:
        if key not in patch or patch[key] is None:
            continue
        value = patch[key]
        if key == "platform":
            if value not in PLATFORM_FORMATS:
                raise StudioError("CHANNEL_INVALID")
        elif key == "pillar":
            value = _clip(value, LIMITS["pillar"])
            if not value:
                raise StudioError("OPPORTUNITY_INVALID")
        elif key == "week":
            if not 1 <= int(value) <= MAX_WEEKS:
                raise StudioError("OPPORTUNITY_INVALID")
        elif key == "weekday":
            if not 0 <= int(value) <= 6:
                raise StudioError("OPPORTUNITY_INVALID")
        elif key == "format":
            if value not in FORMATS:
                raise StudioError("FORMAT_INVALID")
        else:
            value = _clip(value, LIMITS[key]) or None
            if key == "title" and not value:
                raise StudioError("OPPORTUNITY_INVALID")
        clean[key] = value
    return clean


async def update_opportunity(client_id: str, opportunity_id: str, patch: Dict[str, Any], *, matrix_id: Optional[str] = None) -> Dict[str, Any]:
    """Equipe edita a oportunidade (texto, plataforma, pilar, semana) ou muda o status (selecionar/descartar)."""
    current = await _opportunity(client_id, opportunity_id, **({"matrix_id": matrix_id} if matrix_id is not None else {}))
    if current.get("calendar_item_id") and set(patch) == {"status"} and patch["status"] in ("descartada", "sugerida"):
        # Discard only the matrix entry; never delete or modify the calendar post.
        status = "descartada" if patch["status"] == "descartada" else "exportada"
        rows = await sb_update(OPPORTUNITIES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{opportunity_id}",
                               "status": f"eq.{current['status']}", "calendar_item_id": f"eq.{current['calendar_item_id']}"},
                               patch={"status": status, "updated_at": _now().isoformat()})
        if not rows:
            raise StudioError("OPPORTUNITY_EXPORTED")
        await _mark_changed(client_id, str(current["matrix_id"]))
        return rows[0]
    linked = bool(current.get("calendar_item_id"))
    if current.get("status") == "exportada" and not linked:
        raise StudioError("OPPORTUNITY_EXPORTED")
    if linked and "calendar_pending_fields" not in current:
        raise StudioError("MATRIX_SYNC_MIGRATION_REQUIRED")
    if linked and (current.get("status") == "descartada" or not set(patch) <= {"title","platform","pillar","format","week","weekday"}):
        raise StudioError("OPPORTUNITY_EXPORTED")
    clean = _clean_patch(patch)
    status = patch.get("status")
    if status is not None:
        if status not in USER_STATUSES:
            raise StudioError("STATUS_INVALID")
        clean["status"] = status
    if linked or any(key in clean for key in ("platform", "pillar", "week", "weekday", "format")):
        parent = await get_matrix(client_id, str(current["matrix_id"]))
        if parent.get("status") != "ativa":
            raise StudioError("MATRIX_NOT_FOUND")
        if clean.get("platform", current.get("platform")) not in parent.get("platforms", []):
            raise StudioError("CHANNEL_INVALID")
        if "pillar" in clean and clean["pillar"] not in _pillar_names({"pillars": parent.get("pillars") or []}):
            raise StudioError("OPPORTUNITY_INVALID")
        if "week" in clean and int(clean["week"]) > int(parent.get("weeks") or WEEKS):
            raise StudioError("OPPORTUNITY_INVALID")
    platform = clean.get("platform", current.get("platform"))
    fmt = clean.get("format", current.get("format"))
    if fmt not in PLATFORM_FORMATS.get(platform, FORMATS):
        if "format" in clean:
            raise StudioError("FORMAT_INVALID")
        clean["format"] = PLATFORM_FORMATS[platform][0]
    if not clean:
        raise StudioError("EMPTY_PATCH")
    if any(k in clean for k in EDIT_FIELDS):
        clean["edited"] = True
    filters = {"client_id": f"eq.{client_id}", "id": f"eq.{opportunity_id}",
               **({"status": f"eq.{current['status']}", "calendar_item_id": f"eq.{current['calendar_item_id']}"}
                  if linked else {"status": "neq.exportada", "calendar_item_id": "is.null"})}
    if current.get("updated_at"):
        filters["updated_at"] = f"eq.{current['updated_at']}"
    rows = await sb_update(OPPORTUNITIES, filters=filters, patch={**clean, "updated_at": _now().isoformat()})
    if not rows:
        raise StudioError("OPPORTUNITY_EXPORTED")
    await _mark_changed(client_id, str(current["matrix_id"]))
    return rows[0]


async def create_opportunity(client_id: str, matrix_id: str, data: Dict[str, Any]) -> Dict[str, Any]:
    """Acrescenta uma oportunidade editável à matriz ativa, sempre dentro do mesmo tenant."""
    matrix = await get_matrix(client_id, matrix_id)
    if matrix.get("status") != "ativa":
        raise StudioError("MATRIX_NOT_FOUND")
    required = {"platform", "pillar", "week", "weekday", "format", "title"}
    if not required <= {k for k, value in data.items() if value is not None and value != ""}:
        raise StudioError("OPPORTUNITY_INVALID")
    clean = _clean_patch(data)
    if clean.get("platform") not in (matrix.get("platforms") or []):
        raise StudioError("CHANNEL_INVALID")
    known_pillars = _pillar_names({"pillars": matrix.get("pillars") or []})
    if clean.get("pillar") not in known_pillars:
        raise StudioError("OPPORTUNITY_INVALID")
    if clean.get("format") not in PLATFORM_FORMATS[clean["platform"]]:
        raise StudioError("FORMAT_INVALID")
    position = max((int(o.get("position") or 0) for o in matrix.get("opportunities") or []), default=-1) + 1
    row = await sb_insert(OPPORTUNITIES, {**clean, "matrix_id": matrix_id, "client_id": client_id, "position": position,
                                          "status": "sugerida", "edited": True, "guard": []})
    if not row or not row.get("id"):
        raise StudioError("MATRIX_SAVE_FAILED")
    await _mark_changed(client_id, matrix_id)
    return row


async def delete_opportunity(client_id: str, matrix_id: str, opportunity_id: str) -> Dict[str, Any]:
    """Exclui somente uma oportunidade não exportada; o vínculo com Calendário nunca é apagado."""
    current = await _opportunity(client_id, opportunity_id)
    if current.get("matrix_id") != matrix_id:
        raise StudioError("OPPORTUNITY_NOT_FOUND")
    if current.get("status") == "exportada" or current.get("calendar_item_id"):
        raise StudioError("OPPORTUNITY_EXPORTED")
    rows = await sb_delete(OPPORTUNITIES, filters={"client_id": f"eq.{client_id}", "matrix_id": f"eq.{matrix_id}",
                                                   "id": f"eq.{opportunity_id}",
                                                   "status": "neq.exportada"})
    if not rows:
        raise StudioError("OPPORTUNITY_NOT_FOUND")
    await _mark_changed(client_id, matrix_id)
    return current


async def set_many_status(client_id: str, matrix_id: str, ids: List[str], status: str) -> Dict[str, Any]:
    """Selecionar ou descartar várias de uma vez. As já exportadas ficam como estão."""
    if status not in USER_STATUSES:
        raise StudioError("STATUS_INVALID")
    ids = [i for i in dict.fromkeys(ids) if i][:MAX_OPPORTUNITIES]
    if not ids:
        raise StudioError("EMPTY_PATCH")
    rows = await sb_update(OPPORTUNITIES, filters={"client_id": f"eq.{client_id}", "matrix_id": f"eq.{matrix_id}",
                                                   "id": f"in.({','.join(ids)})", "status": "neq.exportada", "calendar_item_id": "is.null"},
                           patch={"status": status, "updated_at": _now().isoformat()})
    await _mark_changed(client_id, matrix_id)
    return {"updated": len(rows or []), "matrix": await get_matrix(client_id, matrix_id)}


async def refine_opportunity(client_id: str, opportunity_id: str, *, instruction: Optional[str], matrix_id: Optional[str] = None) -> Dict[str, Any]:
    """Reescreve uma oportunidade com a IA (outro ângulo ou o pedido da equipe), mantendo plataforma, pilar e semana."""
    current = await _opportunity(client_id, opportunity_id, **({"matrix_id": matrix_id} if matrix_id is not None else {}))
    if current.get("status") == "exportada" or current.get("calendar_item_id"):
        raise StudioError("OPPORTUNITY_EXPORTED")
    throttle(client_id)
    profile = (await load_profile(client_id))["profile"]
    intel = await build_content_intelligence(client_id)
    linked_focus = await _linked_focus(client_id, current.get("matrix_id"))
    platform = current["platform"]
    keep = {k: current.get(k) for k in ("platform", "pillar", "week", "weekday", "format", "title", "hook", "angle", "caption_draft", "rationale")}
    prompt = (f"OPORTUNIDADE ATUAL (reescreva mantendo plataforma, pilar e semana):\n{json.dumps(keep, ensure_ascii=False)}\n"
              f"PLATAFORMA: {PLATFORM_TASKS[platform]} Formatos possíveis: {', '.join(PLATFORM_FORMATS[platform])}.\n"
              + (f"PEDIDO DA EQUIPE: {_clip(instruction, 600)}\n" if instruction and instruction.strip()
                 else "Sem pedido específico: traga outro ângulo, mais forte.\n")
              + (f"DIRECIONAMENTO VINCULADO À MATRIZ (respeite):\n{linked_focus}\n" if linked_focus else "")
              + "Sem travessão. Não invente oferta, preço, número ou prazo que não esteja nos DADOS.\n"
              + f"\nDADOS DA MARCA:\n{to_prompt(intel)}\n\n{language_rule(profile)}")
    data = await llm_json(client_id=client_id, instructions=ROLE, prompt=prompt, schema_name="studio_matrix_refine",
                          schema=obj({"oportunidade": OPPORTUNITY_SCHEMA}), temperature=0.8)
    raw = {**(data.get("oportunidade") or {}), "plataforma": platform, "pilar": current["pillar"], "semana": current["week"]}
    cleaned = clean_opportunity(raw, platforms=[platform], pillars=[current["pillar"]])
    if not cleaned:
        raise StudioError("AI_INVALID_OUTPUT")
    guard = _guard(cleaned, list(profile.get("keywords_avoid") or []), _guard_context(profile, intel))
    rows = await sb_update(OPPORTUNITIES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{opportunity_id}",
                                                   "status": "neq.exportada"},
                           patch={**cleaned, "guard": guard, "edited": True, "updated_at": _now().isoformat()})
    if not rows:
        raise StudioError("OPPORTUNITY_EXPORTED")
    await _mark_changed(client_id, str(current["matrix_id"]))
    return rows[0]


# ---------------------------------------------------------------- criação do conteúdo (na Matriz)

SCRIPT_GUIDE = {
    "reels": "Roteiro de vídeo curto em cenas numeradas (Cena 1, Cena 2…): o que aparece e o que se fala, com o gancho nos 3 primeiros segundos e CTA no fim.",
    "video": "Roteiro de vídeo em cenas numeradas (Cena 1, Cena 2…): o que aparece e o que se fala, gancho no início e CTA no fim.",
    "carrossel": "Texto de cada slide numerado (Slide 1 = capa com o gancho, slides do meio desenvolvem, último slide com CTA). Frases curtas.",
    "stories": "Sequência de telas numeradas (Tela 1, Tela 2…), com o texto de cada uma e a interação sugerida (enquete, caixa, link).",
    "imagem": "Texto curto que vai na arte (título e, se fizer sentido, uma linha de apoio).",
}
CONTENT_SCHEMA = obj({"gancho": STR, "legenda": STR, "roteiro": STR, "ideia_imagem": STR})


async def create_content(client_id: str, opportunity_id: str, *, instruction: Optional[str] = None,
                         throttle_calls: bool = True, manual_fallback: bool = True, matrix_id: Optional[str] = None) -> Dict[str, Any]:
    """A IA cria o conteúdo da pauta: gancho, legenda, roteiro (cenas/slides/telas) e ideia de imagem.
    ``throttle_calls=False``: a esteira de agentes controla o ritmo dela (2 por vez).
    Sem IA, devolve a pauta como está com ``manual_reason`` (a tela abre para escrever à mão);
    ``manual_fallback=False`` (esteira de agentes) mantém o erro, porque ali não há ninguém para escrever."""
    current = await _opportunity(client_id, opportunity_id, **({"matrix_id": matrix_id} if matrix_id is not None else {}))
    if current.get("status") == "exportada" or current.get("calendar_item_id"):
        raise StudioError("OPPORTUNITY_EXPORTED")
    try:
        return await _create_content_ai(client_id, opportunity_id, current, instruction=instruction, throttle_calls=throttle_calls)
    except Exception as exc:  # noqa: BLE001 — sem IA, a pauta abre para a equipe escrever à mão
        from .platform_ai import is_ai_failure, manual_reason, release_hit
        if not manual_fallback or not is_ai_failure(exc):
            raise
        print(f"[studio][matrix] manual_content client_id={client_id} code={getattr(exc, 'code', type(exc).__name__)}")
        release_hit()
        return {**current, "manual": True, "manual_reason": manual_reason(exc)}


async def _create_content_ai(client_id: str, opportunity_id: str, current: Dict[str, Any], *,
                             instruction: Optional[str], throttle_calls: bool) -> Dict[str, Any]:
    if throttle_calls:
        throttle(client_id)
    profile = (await load_profile(client_id))["profile"]
    intel = await build_content_intelligence(client_id)
    linked_focus = await _linked_focus(client_id, current.get("matrix_id"))
    fmt = current.get("format") or "imagem"
    base = {k: current.get(k) for k in ("platform", "pillar", "format", "title", "hook", "angle", "rationale")}
    passages = await passages_for(client_id, str(current.get("title") or ""), str(current.get("angle") or ""), str(current.get("pillar") or ""))
    prompt = (f"PAUTA (crie o conteúdo completo dela, sem mudar o tema):\n{json.dumps(base, ensure_ascii=False)}\n"
              f"PLATAFORMA: {PLATFORM_TASKS[current['platform']]}\n"
              f"ROTEIRO: {SCRIPT_GUIDE.get(fmt, SCRIPT_GUIDE['imagem'])}\n"
              "IDEIA DE IMAGEM: direção da arte para o designer ou a IA de imagem: cena ou composição, enquadramento, pessoas ou objetos, "
              "cores e estilo da marca, texto na arte. 3 a 6 linhas, concreto.\n"
              "LEGENDA: no tom da marca, com CTA e hashtags do perfil se houver.\n"
              f"{LIBRARY_RULE}\n{PLANS_RULE}\n"
              + (f"PEDIDO DA EQUIPE: {_clip(instruction, 600)}\n" if instruction and instruction.strip() else "")
              + (f"DIRECIONAMENTO VINCULADO À MATRIZ (respeite):\n{linked_focus}\n" if linked_focus else "")
              + (f"TRECHOS DOS DOCUMENTOS DA MARCA SOBRE ESTE TEMA (fatos a usar, nunca contrariar):\n{passages}\n" if passages else "")
              + "Sem travessão. Não invente oferta, preço, número ou prazo que não esteja nos DADOS.\n"
              + f"\nDADOS DA MARCA:\n{to_prompt(intel)}\n\n{language_rule(profile)}")
    data = await llm_json(client_id=client_id, instructions=ROLE, prompt=prompt, schema_name="studio_matrix_content",
                          schema=CONTENT_SCHEMA, temperature=0.7)
    patch = {"hook": _clip(data.get("gancho"), LIMITS["hook"]) or current.get("hook"),
             "caption_draft": _clip(data.get("legenda"), LIMITS["caption_draft"]) or None,
             "script": _clip(data.get("roteiro"), LIMITS["script"]) or None,
             "visual_idea": _clip(data.get("ideia_imagem"), LIMITS["visual_idea"]) or None}
    if not (patch["caption_draft"] or patch["script"] or patch["visual_idea"]):
        raise StudioError("AI_INVALID_OUTPUT")
    merged = {**current, **patch}
    guard = _guard(merged, list(profile.get("keywords_avoid") or []), _guard_context(profile, intel))
    rows = await sb_update(OPPORTUNITIES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{opportunity_id}", "status": "neq.exportada"},
                           patch={**patch, "guard": guard, "edited": True, "updated_at": _now().isoformat()})
    if not rows:
        raise StudioError("OPPORTUNITY_EXPORTED")
    await _mark_changed(client_id, str(current["matrix_id"]))
    return rows[0]


# ---------------------------------------------------------------- exportação para o Calendário

async def _posting_times(client_id: str) -> Dict[str, Any]:
    try:
        from .posting_times import build_posting_times
        today = datetime.now(SAO_PAULO).date()
        return await build_posting_times(client_id, start=(today - timedelta(days=179)).isoformat(), end=today.isoformat())
    except Exception as exc:  # noqa: BLE001 — sem histórico, horário padrão de mercado
        print(f"[studio][matrix] client_id={client_id} posting_times_failed={type(exc).__name__}")
        return {}


def schedule_for(op: Dict[str, Any], week_start: date, best: Dict[str, Any], *, now: Optional[datetime] = None) -> datetime:
    """Data da oportunidade (semana + dia sugerido) no melhor horário daquele dia da semana.
    Se o dia já passou, vai para o próximo dia livre (amanhã), no mesmo horário."""
    day = week_start + timedelta(days=7 * (int(op["week"]) - 1) + int(op.get("weekday") or 0))
    block, _ = best_block_for(day.weekday(), best)
    hour = _peak_hour_in_block(block, best)
    when = datetime.combine(day, dtime(hour=hour), tzinfo=SAO_PAULO)
    now = (now or _now()).astimezone(SAO_PAULO)
    if when <= now + timedelta(hours=1):
        when = datetime.combine(now.date() + timedelta(days=1), dtime(hour=hour), tzinfo=SAO_PAULO)
    return when


def _calendar_row(op: Dict[str, Any], when: datetime, summary: Optional[str]) -> Dict[str, Any]:
    why = " ".join(x for x in (op.get("rationale"), f"Ângulo: {op['angle']}" if op.get("angle") else None) if x)
    return {"scheduled_at": when.isoformat(), "channel": op["platform"], "format": op["format"], "title": op["title"],
            "pillar": op.get("pillar"), "hook": op.get("hook"), "caption_draft": op.get("caption_draft"),
            "script": op.get("script"), "visual_idea": op.get("visual_idea"), "matrix_guard": op.get("guard") or [],
            "rationale": (f"Matriz de conteúdo: {why}" if why else (f"Matriz de conteúdo. {summary or ''}".strip()))[:1200]}


def _is_conflict(exc: Exception) -> bool:
    return isinstance(exc, httpx.HTTPStatusError) and exc.response is not None and exc.response.status_code == 409


async def _existing_item(client_id: str, opportunity_id: str) -> Optional[Dict[str, Any]]:
    rows = await sb_select(ITEMS, select="id", filters={"client_id": f"eq.{client_id}", "matrix_opportunity_id": f"eq.{opportunity_id}"}, limit=1)
    return rows[0] if rows else None


async def _link_exported_calendar(client_id: str, matrix_id: str, item_id: str,
                                  opportunity_id: str, title: str, user_id: str) -> bool:
    """Propaga o vínculo Matriz → tarefa para o post, sem criar uma segunda origem de trabalho."""
    try:
        from .task_context import record_link
        last_id = None
        while True:
            filters = {"client_id": f"eq.{client_id}", "module": "eq.social_media", "record_id": f"eq.{matrix_id}",
                       "link_status": "eq.linked"}
            if last_id:
                filters["id"] = f"gt.{last_id}"
            source = await sb_select("task_work_links", select="id,task_id,brief_id,operation_key", limit=100,
                                     order="id.asc", filters=filters)
            for link in source:
                key = str(link.get("operation_key") or "")
                if key.startswith("social-route:") and not key.endswith(f":{opportunity_id}"):
                    continue
                await record_link(client_id, str(link["task_id"]), module="calendar", record_id=item_id,
                                  deliverable=title[:160], brief_id=link.get("brief_id"), user_id=user_id,
                                  operation_key=f"calendar:{opportunity_id}")
            if len(source) < 100:
                break
            last_id = str(source[-1]["id"])
        return True
    except Exception as exc:  # noqa: BLE001 - exportacao confirmada nao e desfeita por vinculo complementar
        print(f"[studio_matrix] calendar_task_link_deferred client_id={client_id} error_type={type(exc).__name__}")
        return False


async def export_to_calendar(client_id: str, matrix_id: str, *, user_id: str, ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Selecionadas (ou as ``ids`` pedidas) viram rascunho no Calendário. Repetir não duplica."""
    matrix = await get_matrix(client_id, matrix_id)
    wanted = set(ids or [])
    targets = [o for o in matrix["opportunities"]
               if (o["id"] in wanted if wanted else o.get("status") == "selecionada") and o.get("status") != "descartada"]
    if not targets:
        raise StudioError("MATRIX_NOTHING_SELECTED")
    week_start = date.fromisoformat(str(matrix["week_start"])[:10])
    best = await _posting_times(client_id)
    created, already, item_ids, created_ids = 0, 0, [], []
    pending_links: List[str] = []
    sync_blocked: List[str] = []
    updated = 0
    for op in targets:
        item_id = op.get("calendar_item_id")
        if item_id:
            if op.get("calendar_pending_fields"):
                try:
                    result = await sb_rpc("sync_matrix_calendar_plan", {
                        "p_client_id": client_id, "p_matrix_id": matrix_id, "p_opportunity_id": op["id"]})
                except httpx.HTTPStatusError as exc:
                    try:
                        code = exc.response.json().get("message")
                    except (ValueError, AttributeError):
                        code = None
                    if code not in ("CALENDAR_SYNC_REVIEWED", "CALENDAR_SYNC_UNAVAILABLE"):
                        raise
                    sync_blocked.append(str(op["id"]))
                    continue
                if not isinstance(result, dict) or result.get("item_id") != item_id:
                    raise StudioError("CREATE_FAILED")
                updated += int(bool(result.get("updated")))
            already += 1
            item_ids.append(item_id)
            # Retentativas também reconstroem o vínculo se a exportação anterior
            # terminou depois de criar a pauta, mas antes de ligar a tarefa.
            if not await _link_exported_calendar(client_id, matrix_id, str(item_id), str(op["id"]), str(op.get("title") or "Post"), user_id):
                pending_links.append(str(op["id"]))
            continue
        found = await _existing_item(client_id, op["id"])
        if found:
            already += 1
        else:
            try:
                found = await create_item(client_id, _calendar_row(op, schedule_for(op, week_start, best), matrix.get("summary")),
                                          user_id=user_id, origin="matriz", matrix_opportunity_id=op["id"])
                created += 1
                created_ids.append(found.get("id"))
            except Exception as exc:  # noqa: BLE001
                if not _is_conflict(exc):
                    raise
                # Outra aba exportou ao mesmo tempo: o índice único segurou; usa a pauta que já existe.
                found = await _existing_item(client_id, op["id"])
                already += 1
        if not found or not found.get("id"):
            raise StudioError("CREATE_FAILED")
        item_ids.append(found["id"])
        if not await _link_exported_calendar(client_id, matrix_id, str(found["id"]), str(op["id"]), str(op.get("title") or "Post"), user_id):
            pending_links.append(str(op["id"]))
        await sb_update(OPPORTUNITIES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{op['id']}"},
                        patch={"status": "exportada", "calendar_item_id": found["id"], "updated_at": _now().isoformat()})
    return {"created": created, "already": already, "calendar_item_ids": item_ids, "created_ids": [i for i in created_ids if i], "pending_links": pending_links, "updated": updated, "sync_blocked": sync_blocked,
            "matrix": await get_matrix(client_id, matrix_id)}


async def archive(client_id: str, matrix_id: str) -> Dict[str, Any]:
    rows = await sb_update(MATRICES, filters={"client_id": f"eq.{client_id}", "id": f"eq.{matrix_id}"},
                           patch={"status": "arquivada", "updated_at": _now().isoformat()})
    if not rows:
        raise StudioError("MATRIX_NOT_FOUND")
    return rows[0]
