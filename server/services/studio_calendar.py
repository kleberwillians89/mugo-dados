"""Mugô Studio — perfil de marca e calendário editorial do mês.

Divisão de responsabilidades (o que torna o calendário confiável):

* O CÓDIGO decide QUANDO e EM QUE FORMATO: dias e faixas de horário vêm do
  desempenho real dos posts (services/posting_times.py), o formato segue o
  alcance mediano de cada formato na conta, e datas sazonais ganham post.
* A IA decide O QUÊ: pilar, pauta, gancho e rascunho de legenda, com o perfil
  da marca, o contexto do negócio, os posts que mais performaram e, se
  combinar, um assunto em alta com fonte. Saída validada campo a campo:
  slot desconhecido, pilar fora do perfil ou tendência sem fonte são
  descartados.
* A PESSOA decide se vai ao ar: tudo nasce "rascunho" e só a revisão aprova.
  Nada aqui publica em rede social.
"""
from __future__ import annotations

import json
import os
import re
import uuid
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx

from .business_context import load_business_context
from .ig_supabase import sb_delete, sb_insert_many, sb_select, sb_update, sb_upsert
from .posting_times import WEEKDAYS, build_posting_times
from .studio_dates import COMMERCIAL, CUSTOM, dates_for_month
from .studio_trends import fetch_trends_br
from .studio_llm import CREATIVE_GUIDANCE
from .content_variety import ANGLES, BRIEFING_RULES, VARIETY_RULES, find_repetitions, recent_content

SAO_PAULO = ZoneInfo("America/Sao_Paulo")
FORMATS = ("reels", "carrossel", "imagem", "stories", "video")
# Plataformas do calendário. Só o Instagram publica sozinho; nas demais o post é agendado e, na hora,
# fica marcado para publicar à mão (ig_publish.publish_item).
CHANNELS = ("instagram", "facebook", "tiktok", "linkedin", "youtube", "pinterest")
CHANNEL_LABELS = {"instagram": "Instagram", "facebook": "Facebook", "tiktok": "TikTok", "linkedin": "LinkedIn", "youtube": "YouTube",
                  "pinterest": "Pinterest"}
AUTO_PUBLISH_CHANNELS = ("instagram",)
DEFAULT_FORMATS = ("reels", "carrossel", "imagem")
STATUSES = ("rascunho", "em_revisao", "aprovado", "rejeitado", "publicado")
DEFAULT_WEEKDAY_ORDER = (1, 3, 2, 0, 4, 5, 6)  # ter, qui, qua, seg, sex, sáb, dom
DEFAULT_BLOCK = "18h-21h"
GENERATION_COOLDOWN_SECONDS = 90
MAX_TRENDS_IN_PROMPT = 10
MAX_TOP_POSTS = 8

PROFILE_TABLE = "studio_brand_profiles"
ITEMS_TABLE = "studio_calendar_items"


class StudioError(RuntimeError):
    """Erro com código estável para a rota traduzir em HTTP."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


# --------------------------------------------------------------------------
# Perfil de marca
# --------------------------------------------------------------------------

def _text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _str_list(values: Any, *, item_limit: int, max_items: int) -> List[str]:
    if isinstance(values, str):
        values = re.split(r"[,\n]", values)
    out: List[str] = []
    for value in values or []:
        item = _text(value, item_limit)
        if item and item.lower() not in {v.lower() for v in out}:
            out.append(item)
        if len(out) >= max_items:
            break
    return out


# Idioma do que é PUBLICADO (legendas, ganchos, roteiros, hashtags, respostas de comentário).
# A equipe continua lendo pautas, justificativas e notas em português.
LANGUAGES = {"pt-BR": "português do Brasil", "en": "inglês (English)", "es": "espanhol (español)"}
DEFAULT_LANGUAGE = "pt-BR"


def content_language(profile: Dict[str, Any] | None) -> str:
    code = str((profile or {}).get("content_language") or "").strip()
    return code if code in LANGUAGES else DEFAULT_LANGUAGE


def language_rule(profile: Dict[str, Any] | None) -> str:
    """Regra de idioma para os prompts que escrevem peças publicáveis."""
    code = content_language(profile)
    if code == DEFAULT_LANGUAGE:
        return "- IDIOMA: português do Brasil."
    name = LANGUAGES[code]
    return (f"- IDIOMA: esta marca publica em {name}. Todo texto que vai ao ar (legenda, gancho, CTA, hashtags, texto na tela, "
            f"narração, roteiro falado, títulos e textos das peças) deve ser escrito em {name}, nativo e natural, nunca tradução "
            "literal do português. Campos internos para a equipe (pauta/title, rationale, why, ângulo, problemas e correções) "
            "continuam em português do Brasil.")


def normalize_profile(raw: Dict[str, Any] | None) -> Dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    pillars = []
    for p in raw.get("pillars") or []:
        if isinstance(p, str):
            p = {"name": p}
        if not isinstance(p, dict):
            continue
        name = _text(p.get("name"), 80)
        if not name:
            continue
        try:
            weight = max(0, min(100, int(round(float(p.get("weight") or 0)))))
        except (TypeError, ValueError):
            weight = 0
        pillars.append({"name": name, "weight": weight, "description": _text(p.get("description"), 400)})
        if len(pillars) >= 8:
            break
    try:
        ppw = int(raw.get("posts_per_week") or 3)
    except (TypeError, ValueError):
        ppw = 3
    formats = [f for f in _str_list(raw.get("formats_enabled"), item_limit=20, max_items=5) if f in FORMATS]
    editorial_platforms = [p for p in _str_list(raw.get("editorial_platforms"), item_limit=20, max_items=len(CHANNELS)) if p in CHANNELS]
    raw_frequency = raw.get("posts_per_week_by_platform") if isinstance(raw.get("posts_per_week_by_platform"), dict) else {}
    frequency: Dict[str, int] = {}
    for platform in editorial_platforms:
        try:
            value = int(raw_frequency.get(platform))
        except (TypeError, ValueError):
            continue
        if 0 < value <= 14:
            frequency[platform] = value
    custom_dates = []
    for entry in raw.get("custom_dates") or []:
        if isinstance(entry, dict) and _text(entry.get("label"), 80) and _text(entry.get("date"), 10):
            custom_dates.append({"date": _text(entry.get("date"), 10), "label": _text(entry.get("label"), 80)})
        if len(custom_dates) >= 30:
            break
    return {
        "tone_of_voice": _text(raw.get("tone_of_voice"), 1000),
        "personality": _text(raw.get("personality"), 500),
        "audience": _text(raw.get("audience"), 1000),
        "pillars": pillars,
        "keywords_use": _str_list(raw.get("keywords_use"), item_limit=40, max_items=30),
        "keywords_avoid": _str_list(raw.get("keywords_avoid"), item_limit=40, max_items=30),
        "hashtags": _str_list(raw.get("hashtags"), item_limit=40, max_items=30),
        "restrictions": _text(raw.get("restrictions"), 1500),
        "visual_identity": _text(raw.get("visual_identity"), 1500),
        "posts_per_week": max(1, min(14, ppw)),
        "editorial_platforms": editorial_platforms,
        "posts_per_week_by_platform": frequency,
        "formats_enabled": formats or list(DEFAULT_FORMATS),
        "custom_dates": custom_dates,
        "content_language": content_language(raw),
    }


async def load_profile(client_id: str) -> Dict[str, Any]:
    try:
        rows = await sb_select(PROFILE_TABLE, select="client_id,profile,updated_at",
                               filters={"client_id": f"eq.{client_id}"}, limit=1)
    except Exception as exc:
        print(f"[studio][profile] client_id={client_id} status=unavailable error_type={exc.__class__.__name__}")
        rows = []
    row = rows[0] if rows and str(rows[0].get("client_id")) == client_id else {}
    return {"profile": normalize_profile(row.get("profile")), "updated_at": row.get("updated_at"),
            "saved": bool(row)}


async def save_profile(client_id: str, profile: Dict[str, Any], *, user_id: str) -> Dict[str, Any]:
    normalized = normalize_profile(profile)
    await sb_upsert(PROFILE_TABLE, [{"client_id": client_id, "profile": normalized, "updated_by": user_id}],
                    on_conflict="client_id")
    from .brand_knowledge import _invalidate_brand
    _invalidate_brand(client_id)
    return {"profile": normalized, "saved": True}


# --------------------------------------------------------------------------
# Quando e em que formato (determinístico)
# --------------------------------------------------------------------------

def parse_month(value: str) -> date:
    try:
        raw = str(value or "").strip()
        parsed = date.fromisoformat(raw + "-01" if len(raw) == 7 else raw)
    except ValueError:
        raise StudioError("MONTH_INVALID", "Use o mês no formato AAAA-MM.") from None
    return parsed.replace(day=1)


def month_end(month: date) -> date:
    nxt = (month.replace(day=28) + timedelta(days=4)).replace(day=1)
    return nxt - timedelta(days=1)


def _block_start(label: str) -> int:
    match = re.match(r"(\d{2})h", label or "")
    return int(match.group(1)) if match else 18


def rank_weekdays(best: Dict[str, Any]) -> List[Tuple[int, Dict[str, Any] | None]]:
    """Dias da semana do melhor para o pior; sem amostra, ordem padrão de mercado."""
    measured = []
    for row in best.get("by_weekday") or []:
        if row.get("weekday") in WEEKDAYS and (row.get("posts") or 0) >= 2:
            measured.append((WEEKDAYS.index(row["weekday"]), row))
    measured.sort(key=lambda item: (item[1].get("reach_index") or 0, item[1].get("posts") or 0), reverse=True)
    order = [wd for wd, _ in measured] + [wd for wd in DEFAULT_WEEKDAY_ORDER if wd not in {w for w, _ in measured}]
    by_wd = dict(measured)
    return [(wd, by_wd.get(wd)) for wd in order]


def best_block_for(weekday: int, best: Dict[str, Any]) -> Tuple[str, Dict[str, Any] | None]:
    name = WEEKDAYS[weekday]
    for slot in best.get("best_slots") or []:
        if slot.get("weekday") == name:
            return slot.get("hours") or DEFAULT_BLOCK, slot
    hours = [h for h in best.get("by_hours") or [] if (h.get("posts") or 0) >= 2]
    if hours:
        top = max(hours, key=lambda h: (h.get("reach_index") or 0, h.get("posts") or 0))
        return top.get("hours") or DEFAULT_BLOCK, top
    return DEFAULT_BLOCK, None


def _peak_hour_in_block(block: str, best: Dict[str, Any]) -> int:
    start = _block_start(block)
    online = {int(str(h.get("hour", "0"))[:2]): h.get("followers_online") or 0
              for h in (best.get("online_followers") or {}).get("by_hour") or []
              if str(h.get("hour", ""))[:2].isdigit()}
    candidates = [h for h in range(start, min(start + 3, 24)) if h in online]
    if candidates:
        return max(candidates, key=lambda h: online[h])
    return min(start + 1, 23)


def format_rotation(best: Dict[str, Any], enabled: Iterable[str]) -> List[str]:
    """Sequência de formatos ponderada pelo alcance mediano real (50/30/20)."""
    enabled = [f for f in enabled if f in FORMATS] or list(DEFAULT_FORMATS)
    medians = best.get("format_median_reach") or {}
    ranked = sorted(enabled, key=lambda f: medians.get(f, 0), reverse=True)
    pattern = {0: 5, 1: 3, 2: 2}
    seq: List[str] = []
    for idx, fmt in enumerate(ranked[:3]):
        seq.extend([fmt] * pattern.get(idx, 1))
    # Intercala para não ficar "reels, reels, reels, reels, reels" em sequência.
    out: List[str] = []
    buckets = {f: seq.count(f) for f in ranked[:3]}
    while any(buckets.values()):
        for fmt in ranked[:3]:
            if buckets.get(fmt):
                out.append(fmt)
                buckets[fmt] -= 1
    return out or list(DEFAULT_FORMATS)


def plan_slots(
    month: date, best: Dict[str, Any], profile: Dict[str, Any], *,
    today: date, seasonal: List[Dict[str, Any]], busy_days: Iterable[str] = (),
) -> List[Dict[str, Any]]:
    last = month_end(month)
    first_day = max(month, today + timedelta(days=1))
    if first_day > last:
        raise StudioError("MONTH_PAST", "Esse mês já passou; escolha o mês atual ou um próximo.")
    ppw = profile.get("posts_per_week") or 3
    weekdays = rank_weekdays(best)[: min(ppw, 7)]
    chosen_wd = {wd: meta for wd, meta in weekdays}
    busy = set(busy_days)
    days: Dict[str, Dict[str, Any]] = {}
    d = first_day
    while d <= last:
        if d.weekday() in chosen_wd and d.isoformat() not in busy:
            days[d.isoformat()] = {"date": d, "reason": "melhor_dia", "weekday_meta": chosen_wd[d.weekday()]}
        d += timedelta(days=1)
    # Datas comerciais e da marca ganham post no próprio dia (ou no dia útil anterior se já passou).
    for item in seasonal:
        when = date.fromisoformat(item["date"])
        if item["kind"] not in {COMMERCIAL, CUSTOM} or when < first_day or when.isoformat() in busy:
            continue
        days.setdefault(when.isoformat(), {"date": when, "reason": "data_sazonal", "weekday_meta": None})
        days[when.isoformat()]["seasonal"] = item["label"]
    rotation = format_rotation(best, profile.get("formats_enabled") or DEFAULT_FORMATS)
    slots = []
    for idx, key in enumerate(sorted(days)):
        info = days[key]
        block, slot_meta = best_block_for(info["date"].weekday(), best)
        hour = _peak_hour_in_block(block, best)
        local = datetime.combine(info["date"], time(hour, 0), tzinfo=SAO_PAULO)
        slots.append({
            "slot_id": f"s{idx + 1}",
            "date": key,
            "weekday": WEEKDAYS[info["date"].weekday()],
            "time": f"{hour:02d}:00",
            "scheduled_at": local.isoformat(),
            "format": rotation[idx % len(rotation)],
            "seasonal": info.get("seasonal"),
            "basis": {
                "reason": info["reason"],
                "weekday_reach_index": (info.get("weekday_meta") or {}).get("reach_index"),
                "hours": block,
                "slot_reach_index": (slot_meta or {}).get("reach_index"),
                "confidence": (slot_meta or {}).get("confidence") or ("baixa" if not best.get("posts_analyzed") else None),
            },
        })
    return slots


# --------------------------------------------------------------------------
# O quê (IA, com saída validada)
# --------------------------------------------------------------------------

LLM_SCHEMA = {
    "name": "studio_calendar",
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "slot_id": {"type": "string"},
                        "pillar": {"type": "string"},
                        "title": {"type": "string"},
                        "hook": {"type": "string"},
                        "caption_draft": {"type": "string"},
                        "rationale": {"type": "string"},
                        "trend_id": {"type": ["string", "null"]},
                        "angle": {"type": "string", "enum": list(ANGLES)},
                        "objective": {"type": "string"},
                        "key_message": {"type": "string"},
                        "script": {"type": "string"},
                        "visual_idea": {"type": "string"},
                    },
                    "required": ["slot_id", "pillar", "title", "hook", "caption_draft", "rationale", "trend_id",
                                 "angle", "objective", "key_message", "script", "visual_idea"],
                },
            }
        },
        "required": ["items"],
    },
}


async def top_posts(client_id: str, *, days: int = 90) -> List[Dict[str, Any]]:
    """Posts que mais alcançaram em relação ao próprio formato (só texto de negócio)."""
    from .posting_times import score_posts

    since = datetime.now(timezone.utc).date() - timedelta(days=days)
    rows = await sb_select(
        "ig_media", select="media_type,media_product_type,timestamp,insights_json,caption",
        filters={"client_id": f"eq.{client_id}", "timestamp": f"gte.{since.isoformat()}"},
        order="timestamp.desc", limit=300,
    )
    out = [{"format": p["format"], "reach_index": round(p["reach_index"], 2), "caption": _text(p.get("caption"), 220)}
           for p in score_posts(rows, start=since, end=date.max)]
    out.sort(key=lambda p: p["reach_index"], reverse=True)
    return out[:MAX_TOP_POSTS]


async def content_signals(client_id: str) -> Dict[str, Any]:
    """Aprendizados e números da conta para a geração do mês; vazio se a leitura falhar."""
    from .studio_intelligence import build_content_intelligence
    try:
        intel = await build_content_intelligence(client_id)
    except Exception as exc:
        print(f"[studio][calendar] inteligencia_indisponivel erro={exc.__class__.__name__}")
        return {}
    keys = ("aprendizados", "campanhas_que_mais_venderam", "kpis", "metas_do_mes", "ultima_analise",
            "campanhas_ativas", "plano_de_midia", "vendas_por_origem", "clipping", "referencias_do_cliente")
    return {k: intel[k] for k in keys if intel.get(k)}


def build_prompt(
    *, slots: List[Dict[str, Any]], profile: Dict[str, Any], business: Dict[str, Any],
    top: List[Dict[str, Any]], trends: List[Dict[str, Any]], seasonal: List[Dict[str, Any]], month: date,
    signals: Optional[Dict[str, Any]] = None, recent: Optional[List[Dict[str, Any]]] = None,
    avoid: Optional[List[Dict[str, Any]]] = None,
) -> str:
    payload = {
        "mes": month.strftime("%Y-%m"),
        "perfil_da_marca": {k: profile.get(k) for k in (
            "tone_of_voice", "personality", "audience", "pillars", "keywords_use", "keywords_avoid",
            "hashtags", "restrictions", "visual_identity")},
        "contexto_do_negocio": {k: v for k, v in (business or {}).items() if v},
        "posts_que_mais_performaram": top,
        "datas_do_mes": seasonal,
        "assuntos_em_alta_agora": [{"trend_id": t["id"], "assunto": t["topic"], "noticia": t.get("news_title")}
                                   for t in trends[:MAX_TRENDS_IN_PROMPT]],
        "slots": [{k: s[k] for k in ("slot_id", "date", "weekday", "time", "format", "seasonal")} for s in slots],
    }
    if signals:
        payload["inteligencia_da_conta"] = signals
    payload["angulos_disponiveis"] = ANGLES
    if recent:
        payload["ja_planejado_recente"] = recent
    if avoid:
        # Refação das pautas repetidas: as outras pautas do mês, que estas não podem repetir.
        payload["outras_pautas_do_mes"] = avoid
    return (
        "Monte o calendário editorial de Instagram do mês para a marca abaixo.\n"
        "Preencha UMA pauta para CADA slot (mesmo slot_id). Não mude data, horário nem formato.\n"
        "Regras:\n"
        "- pillar: use exatamente o nome de um pilar do perfil; respeite os pesos ao longo do mês.\n"
        "- title: a pauta em uma frase específica desta marca (nada que sirva para qualquer marca).\n"
        "- hook: a primeira frase/cena que faz parar o scroll, adequada ao formato.\n"
        "- caption_draft: rascunho de legenda no tom de voz da marca, com CTA; use hashtags do perfil se houver.\n"
        "- rationale: 1 frase dizendo por que essa pauta neste dia (pilar, data, aprendizado dos posts que performaram).\n"
        "- Slot com 'seasonal' preenchido: a pauta deve tratar dessa data do jeito da marca.\n"
        "- trend_id: só use um assunto em alta se ele combinar de verdade com a marca; senão null. No máximo 2 no mês.\n"
        "- Nunca use palavras de keywords_avoid nem desrespeite restrictions.\n"
        "- Não invente números, resultados, depoimentos, preços nem promoções que não estejam nos dados.\n"
        "- inteligencia_da_conta (se houver): siga o tom do que o cliente aprovou, evite o que ele pediu para ajustar, "
        "puxe pautas para os produtos/ofertas das campanhas que mais venderam e para as metas do mês.\n"
        "- campanhas_ativas (Redação): nos dias da campanha, as pautas conversam com o conceito e a oferta dela "
        "(sem inventar desconto que não esteja na oferta).\n"
        "- plano_de_midia (Mídia On): priorize pautas que sirvam de anúncio para o objetivo e os canais com verba.\n"
        "- clipping: notícia boa da marca pode virar pauta; se houver notícia negativa, nada que soe insensível ao assunto.\n"
        "- referencias_do_cliente (se houver): são posts e artes que o CLIENTE disse que gosta. Use como norte de formato, "
        "estética, gancho e tom (o 'o_que_gostou' diz o porquê); várias pautas do mês devem seguir essas referências, "
        "adaptadas à marca, sem copiar texto. Quando uma pauta seguir uma referência, diga no rationale qual "
        "(ex.: 'segue a referência de luz natural que o cliente enviou').\n"
        + VARIETY_RULES + BRIEFING_RULES
        + ("- Estas pautas substituem pautas repetidas: tema, gancho e CTA precisam ser diferentes de tudo em "
           "outras_pautas_do_mes e ja_planejado_recente.\n" if avoid else "")
        + f"{language_rule(profile)}\n\n"
        f"DADOS:\n{json.dumps(payload, ensure_ascii=False)}"
    )


async def call_llm(prompt: str) -> Dict[str, Any]:
    from .studio_llm import llm_json
    from .tenant import _REQUEST_CLIENT
    return await llm_json(
        instructions="Você é social media sênior de agência. Escreve pautas específicas da marca e nunca inventa dados.",
        prompt=prompt,
        schema_name=LLM_SCHEMA["name"],
        schema=LLM_SCHEMA["schema"],
        temperature=float(os.getenv("STUDIO_CALENDAR_TEMPERATURE") or 0.8),
        timeout=120,
        client_id=_REQUEST_CLIENT.get(),
        guidance=True,
        max_output_tokens=8192,
    )


def validate_items(
    raw: Dict[str, Any], *, slots: List[Dict[str, Any]], profile: Dict[str, Any], trends: List[Dict[str, Any]],
    guard_context: str = "", leak_terms: List[str] = (),
) -> Tuple[List[Dict[str, Any]], List[str]]:
    from .brand_guard import check as brand_check
    from .tenant_guard import find_leaks
    by_slot = {s["slot_id"]: s for s in slots}
    pillars = {p["name"].lower(): p["name"] for p in profile.get("pillars") or []}
    trend_by_id = {t["id"]: t for t in trends}
    avoid = [w.lower() for w in profile.get("keywords_avoid") or []]
    used, warnings, out = set(), [], []
    trends_used = 0
    for item in (raw or {}).get("items") or []:
        if not isinstance(item, dict):
            continue
        slot = by_slot.get(str(item.get("slot_id")))
        if not slot or slot["slot_id"] in used:
            continue
        title = _text(item.get("title"), 200)
        if not title:
            continue
        used.add(slot["slot_id"])
        pillar = _text(item.get("pillar"), 120)
        if pillars:
            pillar = pillars.get(pillar.lower())
            if pillar is None:
                warnings.append(f"{slot['date']}: pilar fora do perfil foi removido.")
        caption = str(item.get("caption_draft") or "").strip()[:4000]
        hook = _text(item.get("hook"), 400)
        leaked = find_leaks(f"{title}\n{hook}\n{caption}\n{item.get('rationale') or ''}", leak_terms) if leak_terms else []
        if leaked:
            # Vazamento entre clientes: a pauta não entra (a equipe gera de novo ou cria à mão).
            warnings.append(f"{slot['date']}: pauta descartada por citar outra marca atendida pela Mugô.")
            used.discard(slot["slot_id"])
            continue
        flagged = sorted({w for w in avoid if w and w in f"{title} {hook} {caption}".lower()})
        trend = trend_by_id.get(str(item.get("trend_id") or ""))
        if trend and trends_used >= 2:
            trend = None
        trends_used += 1 if trend else 0
        signals = {"basis": slot["basis"], "seasonal": slot.get("seasonal")}
        if trend:
            signals["trend"] = {"topic": trend["topic"], "source_url": trend["source_url"],
                                "researched_at": trend["researched_at"]}
        # Trava de fidelidade: oferta, número ou urgência que não está no perfil nem nas campanhas da marca.
        off_brand = [i for i in brand_check(f"{title}\n{hook}\n{caption}", context=guard_context) if i["type"] != "palavra_proibida"]
        if off_brand:
            signals["fora_da_marca"] = off_brand[:5]
        if flagged:
            signals["palavras_evitar_encontradas"] = flagged
            warnings.append(f"{slot['date']}: contém palavra a evitar ({', '.join(flagged)}); revisar.")
        angle = str(item.get("angle") or "")
        briefing = {k: v for k, v in (("objective", _text(item.get("objective"), 300)), ("key_message", _text(item.get("key_message"), 300)),
                                      ("angle", angle if angle in ANGLES else "")) if v}
        if briefing:
            signals["briefing"] = briefing
        out.append({
            "slot": slot, "pillar": pillar, "title": title, "hook": hook or None,
            "caption_draft": caption or None, "rationale": _text(item.get("rationale"), 1200) or None,
            "script": str(item.get("script") or "").strip()[:4000] or None,
            "visual_idea": str(item.get("visual_idea") or "").strip()[:2000] or None,
            "signals": signals,
        })
    missing = [s["date"] for s in slots if s["slot_id"] not in used]
    if missing:
        warnings.append(f"{len(missing)} dia(s) sem pauta válida da IA: {', '.join(missing)}.")
    return out, warnings


# --------------------------------------------------------------------------
# Orquestração e persistência
# --------------------------------------------------------------------------

async def list_items(client_id: str, month: date) -> List[Dict[str, Any]]:
    return await sb_select(
        ITEMS_TABLE, select="*",
        filters={"client_id": f"eq.{client_id}", "month": f"eq.{month.isoformat()}", "deleted_at": "is.null"},
        order="scheduled_at.asc", limit=200,
    )


async def _recent_generation(client_id: str) -> bool:
    since = (datetime.now(timezone.utc) - timedelta(seconds=GENERATION_COOLDOWN_SECONDS)).isoformat()
    rows = await sb_select(ITEMS_TABLE, select="id",
                           filters={"client_id": f"eq.{client_id}", "origin": "eq.ia", "created_at": f"gte.{since}"},
                           limit=1)
    return bool(rows)


async def generate_month(client_id: str, month_value: str, *, user_id: str, today: date | None = None) -> Dict[str, Any]:
    month = parse_month(month_value)
    today = today or datetime.now(SAO_PAULO).date()
    current = today.replace(day=1)
    horizon = (current + timedelta(days=32 * 3)).replace(day=1)
    if month < current or month > horizon:
        raise StudioError("MONTH_OUT_OF_RANGE", "Gere do mês atual até 3 meses à frente.")
    if await _recent_generation(client_id):
        raise StudioError("AI_GENERATION_COOLDOWN", "Um calendário acabou de ser gerado. Aguarde um instante.")

    profile = (await load_profile(client_id))["profile"]
    end_today = today.isoformat()
    best = await build_posting_times(client_id, start=(today - timedelta(days=179)).isoformat(), end=end_today)
    seasonal = dates_for_month(month, profile.get("custom_dates"))
    existing = await list_items(client_id, month)
    # Itens revisados ou manuais são da equipe: ficam, e o dia deles não recebe outro post.
    kept = [r for r in existing if not (r.get("origin") == "ia" and r.get("status") == "rascunho")]
    busy_days = {datetime.fromisoformat(str(r["scheduled_at"]).replace("Z", "+00:00")).astimezone(SAO_PAULO).date().isoformat()
                 for r in kept if r.get("scheduled_at")}
    slots = plan_slots(month, best, profile, today=today, seasonal=seasonal, busy_days=busy_days)
    if not slots:
        raise StudioError("NO_SLOTS", "Não sobrou dia livre neste mês para novas pautas.")

    business = (await load_business_context(client_id)).get("context") or {}
    from .brand_knowledge import knowledge_for_prompt
    knowledge = await knowledge_for_prompt(client_id)
    if knowledge:
        business = {**business, "conhecimento_da_marca": knowledge}
    top = await top_posts(client_id)
    trends = (await fetch_trends_br()).get("items") or []
    signals = await content_signals(client_id)
    recent = await recent_content(client_id, exclude_month=month.isoformat())
    prompt = build_prompt(slots=slots, profile=profile, business=business, top=top,
                          trends=trends, seasonal=seasonal, month=month, signals=signals, recent=recent)
    raw = await call_llm(prompt)
    guard_context = json.dumps({"perfil": profile, "negocio": business, "campanhas_ativas": signals.get("campanhas_ativas"),
                                "vendas_por_origem": signals.get("vendas_por_origem")}, ensure_ascii=False, default=str)
    from .tenant_guard import leak_terms as _leak_terms
    items, warnings = validate_items(raw, slots=slots, profile=profile, trends=trends, guard_context=guard_context,
                                     leak_terms=await _leak_terms(client_id))
    if not items:
        raise StudioError("AI_INVALID_OUTPUT", "A IA não devolveu pautas válidas. Tente de novo.")
    items, variety_notes = await _fix_repetitions(items, recent=recent, slots=slots, profile=profile, business=business, top=top,
                                                  trends=trends, seasonal=seasonal, month=month, signals=signals,
                                                  guard_context=guard_context, leak_terms=await _leak_terms(client_id))
    warnings = list(warnings) + variety_notes

    # Só agora troca os rascunhos antigos da IA: se a IA falhar, nada se perde.
    await sb_delete(ITEMS_TABLE, filters={"client_id": f"eq.{client_id}", "month": f"eq.{month.isoformat()}",
                                          "origin": "eq.ia", "status": "eq.rascunho"})
    batch_id = str(uuid.uuid4())
    rows = [{
        "client_id": client_id, "month": month.isoformat(), "scheduled_at": it["slot"]["scheduled_at"],
        "channel": "instagram", "format": it["slot"]["format"], "pillar": it["pillar"], "title": it["title"],
        "hook": it["hook"], "caption_draft": it["caption_draft"], "rationale": it["rationale"],
        "signals": it["signals"], "status": "rascunho", "origin": "ia", "batch_id": batch_id,
        "created_by": user_id,
        # Briefing de produção (roteiro e direção da arte), nas colunas da migração 000090.
        **({"script": it["script"]} if it.get("script") else {}),
        **({"visual_idea": it["visual_idea"]} if it.get("visual_idea") else {}),
    } for it in items]
    try:
        await sb_insert_many(ITEMS_TABLE, rows)
    except Exception as error:  # banco sem a migração 000090: salva sem roteiro/arte (o briefing curto fica em signals)
        if not re.search(r"script|visual_idea", str(error)):
            raise
        await sb_insert_many(ITEMS_TABLE, [{k: v for k, v in row.items() if k not in ("script", "visual_idea")} for row in rows])

    notes = list(warnings)
    if not best.get("posts_analyzed"):
        notes.append("Sem histórico de posts: dias e horários seguem o padrão de mercado.")
    if not profile.get("pillars"):
        notes.append("Perfil de marca sem pilares: preencha o perfil para pautas mais específicas.")
    if not trends:
        notes.append("Assuntos em alta indisponíveis agora; calendário gerado sem tendências.")
    return {"month": month.isoformat(), "batch_id": batch_id, "created": len(rows),
            "kept": len(kept), "items": await list_items(client_id, month), "observacoes": notes}


async def _fix_repetitions(items: List[Dict[str, Any]], *, recent: List[Dict[str, Any]], slots: List[Dict[str, Any]],
                           profile: Dict[str, Any], business: Dict[str, Any], top: List[Dict[str, Any]],
                           trends: List[Dict[str, Any]], seasonal: List[Dict[str, Any]], month: date,
                           signals: Dict[str, Any], guard_context: str, leak_terms: List[str]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Confere repetição no código; refaz uma vez só as pautas repetidas. O que continuar repetido sai marcado para revisão."""
    plain = lambda it: {"title": it["title"], "hook": it.get("hook"), "caption_draft": it.get("caption_draft")}  # noqa: E731
    reps = find_repetitions([plain(it) for it in items], recent)
    notes: List[str] = []
    if reps:
        redo_slots = [items[i]["slot"] for i in reps]
        keep = [{"title": it["title"], "hook": it.get("hook")} for i, it in enumerate(items) if i not in reps]
        try:
            raw = await call_llm(build_prompt(slots=redo_slots, profile=profile, business=business, top=top, trends=trends,
                                              seasonal=seasonal, month=month, signals=signals, recent=recent, avoid=keep))
            fixed, _ = validate_items(raw, slots=redo_slots, profile=profile, trends=trends, guard_context=guard_context, leak_terms=leak_terms)
            by_slot = {f["slot"]["slot_id"]: f for f in fixed}
            items = [by_slot.get(it["slot"]["slot_id"], it) if i in reps else it for i, it in enumerate(items)]
            notes.append(f"{len(by_slot)} pauta(s) repetida(s) foram refeitas pela IA.")
        except StudioError:
            notes.append("Não foi possível refazer as pautas repetidas agora; elas ficaram marcadas para revisão.")
        reps = find_repetitions([plain(it) for it in items], recent)
    for i, reasons in reps.items():
        items[i]["signals"] = {**items[i]["signals"], "repetido": reasons[:3]}
        notes.append(f"{items[i]['slot']['date']}: {reasons[0]}; revisar.")
    return items, notes


SCRIPT_HINTS = {
    "reels": "Cenas numeradas (o que aparece e o que se fala), gancho nos 3 primeiros segundos, CTA no fim.",
    "video": "Cenas numeradas (o que aparece e o que se fala), gancho no início, CTA no fim.",
    "carrossel": "Texto de cada slide numerado (Slide 1 = capa com o gancho, último com CTA).",
    "stories": "Telas numeradas com o texto e a interação (enquete, caixa, link).",
    "imagem": "O texto que vai na arte (título e, se fizer sentido, uma linha de apoio).",
}


EDITABLE = ("scheduled_at", "channel", "format", "pillar", "title", "hook", "caption_draft", "rationale", "status", "review_note", "art_url", "collaborators", "product_tags", "reels_options", "creative_direction",
            "script", "visual_idea", "briefing")

# Briefing da peça editado pela equipe ("Editar peça"): só estes campos, com tamanho fixo. Vai para signals.briefing.
BRIEFING_TEXT_LIMITS = {"angle": 60, "summary": 1500, "objective": 1500, "key_message": 1500, "tone": 600, "target_audience": 1500}
BRIEFING_LIST_FIELDS = ("deliverables", "tech_requirements")


def clean_piece_briefing(value: Any) -> Dict[str, Any]:
    """Campos conhecidos do briefing; texto vazio = apagar o campo (vira None, tirado no merge)."""
    data = value if isinstance(value, dict) else {}
    out: Dict[str, Any] = {}
    for key, limit in BRIEFING_TEXT_LIMITS.items():
        if key in data:
            text = str(data.get(key) or "").strip()[:limit]
            out[key] = text or None
    for key in BRIEFING_LIST_FIELDS:
        if key in data:
            items = [str(x).strip()[:300] for x in (data.get(key) or []) if str(x or "").strip()][:20]
            out[key] = items or None
    return out


async def _merge_briefing(client_id: str, item_id: str, briefing: Dict[str, Any]) -> Dict[str, Any]:
    """Junta a edição ao signals atual sem perder as outras chaves (sinais da IA, matriz, etc.)."""
    rows = await sb_select(ITEMS_TABLE, select="signals", limit=1,
                           filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}", "deleted_at": "is.null"})
    if not rows:
        raise StudioError("ITEM_NOT_FOUND")
    signals = dict(rows[0].get("signals") or {}) if isinstance(rows[0].get("signals"), dict) else {}
    current = dict(signals.get("briefing") or {}) if isinstance(signals.get("briefing"), dict) else {}
    for key, value in briefing.items():
        if value is None:
            current.pop(key, None)
        else:
            current[key] = value
    signals["briefing"] = current
    return signals

# Direcionamento Criativo da peça (migração 000140): orientação de produção escrita pela equipe (com ou sem IA).
CREATIVE_DIRECTION_LIMITS = {"concept": 300, "texts": 3000, "references": 2000, "instructions": 3000}
_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def clean_creative_direction(value: Any) -> Dict[str, Any]:
    """Só os campos conhecidos, com tamanho fixo. Texto vazio sai; {} limpa o direcionamento.
    ``brief_id`` = briefing existente escolhido como referência (não é copiado: a tarefa lê do briefing)."""
    data = value if isinstance(value, dict) else {}
    out: Dict[str, Any] = {}
    for key, limit in CREATIVE_DIRECTION_LIMITS.items():
        text = str(data.get(key) or "").replace("\r\n", "\n").strip()[:limit]
        if text:
            out[key] = text
    brief_id = str(data.get("brief_id") or "").strip()
    if brief_id and _UUID.match(brief_id):
        out["brief_id"] = brief_id.lower()
    return out


ART_URL_MAX_LENGTH = 4000


def clean_art_url(value: Any, *, client_id: Optional[str] = None) -> Optional[str]:
    """Link(s) da arte (Canva, Google Drive ou outro https). Vazio limpa o campo; http, javascript: etc. são recusados."""
    # Um link por linha = um slide do carrossel, na ordem (até 12). Primeiro link é a capa.
    links = [part.strip() for part in re.split(r"[\s]+", str(value or "")) if part.strip()]
    if not links:
        return None
    if len(links) > 12 or any(not re.match(r"^https://\S+$", link) for link in links):
        raise StudioError("ART_URL_INVALID")
    if client_id is not None:
        from .storage_identity import media_reference_allowed
        if any(not media_reference_allowed(link, client_id) for link in links):
            raise StudioError("ART_URL_INVALID")
    text = "\n".join(links)
    if len(text) > ART_URL_MAX_LENGTH:  # migração 000072 (antes 1000): cabe carrossel de arquivos enviados pelo modal
        raise StudioError("ART_URL_INVALID")
    return text


def _same_instant(a: Any, b: Any) -> bool:
    try:
        return datetime.fromisoformat(str(a).replace("Z", "+00:00")) == datetime.fromisoformat(str(b).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return False


async def _schedule_changed(client_id: str, item_id: str, clean: Dict[str, Any]) -> bool:
    """O agendamento confirmado só cai quando a data/hora ou a plataforma MUDAM de verdade (ou a pauta sai de
    aprovado). A tela manda a data em todo "Salvar": trocar a música ou a capa não pode desagendar o post."""
    if clean.get("status", "aprovado") != "aprovado":
        return True
    if "scheduled_at" not in clean and "channel" not in clean:
        return False
    try:
        rows = await sb_select(ITEMS_TABLE, select="scheduled_at,channel", limit=1,
                               filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}"})
    except Exception:  # noqa: BLE001 — na dúvida, desagenda (comportamento antigo, mais seguro)
        return True
    current = rows[0] if rows else {}
    if "scheduled_at" in clean and not _same_instant(current.get("scheduled_at"), clean["scheduled_at"]):
        return True
    return "channel" in clean and str(current.get("channel") or "instagram") != clean["channel"]


async def update_item(client_id: str, item_id: str, patch: Dict[str, Any], *, user_id: str,
                      expected_review_revision: Optional[str] = None) -> Dict[str, Any]:
    clean = {k: v for k, v in patch.items() if k in EDITABLE and v is not None}
    if "art_url" in clean:
        clean["art_url"] = clean_art_url(clean["art_url"], client_id=client_id)
    if "collaborators" in clean:
        from .ig_publish import clean_collaborators
        clean["collaborators"] = clean_collaborators(clean["collaborators"])
    if "product_tags" in clean:
        from .ig_shop import clean_product_tags
        clean["product_tags"] = clean_product_tags(clean["product_tags"])
    if "reels_options" in clean:
        from .ig_reels import clean_reels_options
        clean["reels_options"] = clean_reels_options(clean["reels_options"], client_id=client_id)
    if "creative_direction" in clean:
        clean["creative_direction"] = clean_creative_direction(clean["creative_direction"])
    for key, limit in (("script", 6000), ("visual_idea", 3000)):
        if key in clean:
            clean[key] = str(clean[key] or "").strip()[:limit] or None
    if "status" in clean:
        if clean["status"] not in STATUSES:
            raise StudioError("STATUS_INVALID")
        if clean["status"] in {"aprovado", "rejeitado"}:
            clean["reviewed_by"] = user_id
            clean["reviewed_at"] = datetime.now(timezone.utc).isoformat()
        if clean["status"] == "publicado":
            clean["published_at"] = datetime.now(timezone.utc).isoformat()
    if "format" in clean and clean["format"] not in FORMATS:
        raise StudioError("FORMAT_INVALID")
    if "channel" in clean and clean["channel"] not in CHANNELS:
        raise StudioError("CHANNEL_INVALID")
    if "scheduled_at" in clean:
        when = datetime.fromisoformat(str(clean["scheduled_at"]).replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=SAO_PAULO)
        clean["scheduled_at"] = when.isoformat()
        clean["month"] = when.astimezone(SAO_PAULO).date().replace(day=1).isoformat()
    if "briefing" in clean:
        edit = clean_piece_briefing(clean.pop("briefing"))
        if edit:
            clean["signals"] = await _merge_briefing(client_id, item_id, edit)
    if not clean:
        raise StudioError("EMPTY_PATCH")
    before = None
    filters = {"client_id": f"eq.{client_id}", "id": f"eq.{item_id}", "deleted_at": "is.null"}
    if expected_review_revision is not None:
        # Only the batch review shortcut uses this optimistic guard. The
        # individual editor and its existing status flow remain unchanged.
        if clean != {"status": "em_revisao"}:
            raise StudioError("STATUS_INVALID")
        found = await sb_select(ITEMS_TABLE, select="*", limit=1, filters=filters)
        before = found[0] if found else None
        if not before or not before.get("updated_at") or not _same_instant(before["updated_at"], expected_review_revision):
            raise StudioError("ITEM_REVIEW_CHANGED")
        if (before.get("status") not in ("rascunho", "rejeitado")
                or before.get("publish_status") in ("publicando", "publicado")
                or before.get("published_at")
                or not str(before.get("title") or "").strip()):
            raise StudioError("ITEM_REVIEW_NOT_READY")
        # em_revisao with an open final-approval link belongs to the client
        # stage. Never revive an existing client link via the internal CTA.
        open_requests = await sb_select("studio_approval_requests", select="id", limit=1,
            filters={"client_id": f"eq.{client_id}", "status": "eq.aberto",
                     "expires_at": f"gte.{datetime.now(timezone.utc).isoformat()}",
                     "item_ids": f"cs.{{{item_id}}}"})
        if open_requests:
            raise StudioError("ITEM_REVIEW_NOT_READY")
        filters.update({"status": f"eq.{before['status']}", "updated_at": f"eq.{before['updated_at']}"})
    elif "status" in clean:
        # Estado anterior só serve para o aviso de "ajuste concluído"; falhar aqui nunca bloqueia a edição.
        try:
            found = await sb_select(ITEMS_TABLE, select="id,title,status,reviewed_by,reviewed_at", limit=1,
                                    filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}"})
            before = found[0] if found else None
        except Exception as exc:  # noqa: BLE001
            print(f"[studio_calendar] estado_anterior_indisponivel {type(exc).__name__}")
    if await _schedule_changed(client_id, item_id, clean):
        # Data ou plataforma mudou, ou saiu de "aprovado": o agendamento confirmado não vale mais.
        try:
            rows = await sb_update(ITEMS_TABLE, filters=filters, patch={**clean, "schedule_confirmed_at": None, "schedule_confirmed_by": None,
                                                                    **({} if clean.get("status") == "publicado" else {"publish_status": None, "publish_error": None})})
        except Exception:  # noqa: BLE001 — antes da migração 000068 as colunas não existem
            rows = await sb_update(ITEMS_TABLE, filters=filters, patch=clean)
    else:
        rows = await sb_update(ITEMS_TABLE, filters=filters, patch=clean)
    if not rows:
        raise StudioError("ITEM_REVIEW_CHANGED" if expected_review_revision is not None else "ITEM_NOT_FOUND")
    if before:
        from .automation_triggers import on_item_status_change
        # The new internal batch must not notify the client before internal review.
        if expected_review_revision is None:
            await on_item_status_change(client_id, before, rows[0])
        if before.get("status") != rows[0].get("status"):
            # Calendário e Tarefas no mesmo fluxo: ajuste vira tarefa, e a tarefa acompanha o post.
            from .studio_tasks import sync_calendar_item
            note = str(rows[0].get("review_note") or "")
            by_client = note.startswith("Cliente (")
            await sync_calendar_item(client_id, rows[0], comment=note.split("): ", 1)[-1] if by_client else (note or None),
                                     actor_name=note[9:note.find(")")] if by_client and ")" in note else None, by_client=by_client)
    return rows[0]


async def confirm_schedule(client_id: str, item_id: str, *, user_id: str, now: bool = False) -> Dict[str, Any]:
    """Equipe valida o agendamento de um post que o cliente aprovou, na data/horário sugeridos (ou ajustados).
    now=True: publica agora (o horário vira agora e o job dos próximos 5 min publica).
    Antes de agendar, confere se a arte publica sozinha (link do Canva, pasta do Drive, formato x arte)."""
    rows = await sb_select(ITEMS_TABLE, select="*", limit=1,
                           filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}", "deleted_at": "is.null"})
    if not rows:
        raise StudioError("ITEM_NOT_FOUND")
    item = rows[0]
    if item.get("status") != "aprovado":
        raise StudioError("SCHEDULE_NEEDS_APPROVAL")
    if str(item.get("channel") or "instagram") in AUTO_PUBLISH_CHANNELS:
        # Só confere a arte de quem publica sozinho; nas outras plataformas a equipe publica à mão.
        from .ig_publish import media_for
        _plan, problem = media_for(item)
        if problem:
            from .ig_publish import story_manual_instruction, _media_plan
            # Interação nativa é manual, mas a mídia ainda precisa ser válida antes de agendar.
            if not story_manual_instruction(item) or _media_plan(item)[0] is None:
                raise StudioError("SCHEDULE_ART_INVALID", problem)
    patch: Dict[str, Any] = {"schedule_confirmed_at": datetime.now(timezone.utc).isoformat(), "schedule_confirmed_by": user_id}
    if now:
        moment = datetime.now(timezone.utc)
        patch["scheduled_at"] = moment.isoformat()
        patch["month"] = moment.astimezone(SAO_PAULO).date().replace(day=1).isoformat()
    else:
        when = datetime.fromisoformat(str(item["scheduled_at"]).replace("Z", "+00:00"))
        if when <= datetime.now(timezone.utc):
            raise StudioError("SCHEDULE_IN_PAST")
    updated = await sb_update(ITEMS_TABLE, filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}",
                                                    "status": "eq.aprovado", "deleted_at": "is.null"},
                              patch=patch)
    if not updated:
        raise StudioError("SCHEDULE_NEEDS_APPROVAL")
    return updated[0]


MULTI_PLATFORM_FORMATS = {
    "instagram": {"reels", "carrossel", "imagem", "stories"},
    "facebook": {"imagem", "video", "carrossel", "stories"},
    "linkedin": {"imagem", "carrossel", "video"},
    "tiktok": {"video"}, "youtube": {"video"}, "pinterest": {"imagem", "carrossel", "video"},
}


async def create_destinations(client_id: str, data: Dict[str, Any], *, user_id: str) -> List[Dict[str, Any]]:
    destinations = data.get("destinations") or []
    if not destinations:
        return [await create_item(client_id, data, user_id=user_id)]
    channels = [data["channel"], *(destination["channel"] for destination in destinations)]
    if len(set(channels)) != len(channels):
        raise StudioError("CHANNEL_INVALID")
    group = str(data["publication_group_id"])
    rows = []
    for channel, override in zip(channels, [{}, *destinations]):
        target = {**data, **{key: value for key, value in override.items() if value is not None}, "channel": channel}
        if target["format"] not in MULTI_PLATFORM_FORMATS[channel]:
            raise StudioError("FORMAT_INVALID")
        if channel != "instagram":
            for key in ("collaborators", "product_tags", "reels_options"):
                target.pop(key, None)
        rows.append({**_item_row(client_id, target, user_id=user_id), "publication_group_id": group})
    from .ig_supabase import sb_rpc
    return await sb_rpc("create_studio_publication_group", {"p_client_id": client_id, "p_rows": rows})


def _item_row(client_id: str, data: Dict[str, Any], *, user_id: str, origin: str = "manual",
                      matrix_opportunity_id: Optional[str] = None) -> Dict[str, Any]:
    when = datetime.fromisoformat(str(data["scheduled_at"]).replace("Z", "+00:00"))
    if when.tzinfo is None:
        when = when.replace(tzinfo=SAO_PAULO)
    if data.get("format") not in FORMATS:
        raise StudioError("FORMAT_INVALID")
    channel = data.get("channel") or "instagram"
    if channel not in CHANNELS:
        raise StudioError("CHANNEL_INVALID")
    row = {
        "client_id": client_id, "month": when.astimezone(SAO_PAULO).date().replace(day=1).isoformat(),
        "scheduled_at": when.isoformat(), "channel": channel, "format": data["format"],
        "pillar": data.get("pillar"), "title": data["title"], "hook": data.get("hook"),
        "caption_draft": data.get("caption_draft"), "rationale": data.get("rationale"),
        "status": "rascunho", "origin": origin, "created_by": user_id,
        "art_url": clean_art_url(data.get("art_url"), client_id=client_id),
    }
    if matrix_opportunity_id:
        row["matrix_opportunity_id"] = matrix_opportunity_id
        if origin == "matriz" and isinstance(data.get("matrix_guard"), list):
            issues = [{"type": str(g.get("type") or "")[:80], "text": str(g.get("text") or "")[:400],
                       "fix": str(g.get("fix") or "")[:600]} for g in data["matrix_guard"][:6] if isinstance(g, dict) and g.get("fix")]
            if issues:
                row["signals"] = {"fora_da_marca": issues}
    # Conteúdo criado na Matriz (migração 000090): só manda quando existe, para não exigir a coluna sem uso.
    for key, limit in (("script", 4000), ("visual_idea", 2000)):
        if data.get(key):
            row[key] = str(data[key]).strip()[:limit]
    if data.get("collaborators"):
        from .ig_publish import clean_collaborators
        row["collaborators"] = clean_collaborators(data["collaborators"])
    if data.get("product_tags"):
        from .ig_shop import clean_product_tags
        row["product_tags"] = clean_product_tags(data["product_tags"])
    if data.get("reels_options"):
        from .ig_reels import clean_reels_options
        options = clean_reels_options(data["reels_options"], client_id=client_id)
        if options:  # só manda a coluna (migração 000131) quando a tela escolheu algo
            row["reels_options"] = options
    if data.get("creative_direction"):
        direction = clean_creative_direction(data["creative_direction"])
        if direction:  # só manda a coluna (migração 000140) quando a equipe escreveu algo
            row["creative_direction"] = direction
    return row


async def create_item(client_id: str, data: Dict[str, Any], *, user_id: str, origin: str = "manual",
                      matrix_opportunity_id: Optional[str] = None) -> Dict[str, Any]:
    row = _item_row(client_id, data, user_id=user_id, origin=origin, matrix_opportunity_id=matrix_opportunity_id)
    rows = await sb_insert_many(ITEMS_TABLE, [row], returning="representation")
    if not rows:
        raise StudioError("CREATE_FAILED")
    return rows[0] if isinstance(rows, list) else row


async def delete_item(client_id: str, item_id: str) -> None:
    rows = await sb_delete(ITEMS_TABLE, filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}"})
    if not rows:
        raise StudioError("ITEM_NOT_FOUND")


async def delete_approval_item(client_id: str, item_id: str, *, user_id: str, actor_name: str) -> None:
    """Retira uma pauta pendente das aprovações sem apagar seu histórico ou arquivos.

    A checagem e a atualização repetem tenant, estado e ausência de exclusão para que uma aprovação
    concorrente nunca seja apagada por um clique antigo da fila.
    """
    rows = await sb_select(ITEMS_TABLE, select="id,status,deleted_at", limit=1,
                           filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}", "deleted_at": "is.null"})
    if not rows:
        raise StudioError("ITEM_NOT_FOUND")
    if rows[0].get("status") != "em_revisao":
        raise StudioError("ITEM_NOT_PENDING")
    removed = await sb_update(ITEMS_TABLE,
                              filters={"client_id": f"eq.{client_id}", "id": f"eq.{item_id}",
                                       "status": "eq.em_revisao", "deleted_at": "is.null"},
                              patch={"deleted_at": datetime.now(timezone.utc).isoformat(), "deleted_by": user_id})
    if not removed:
        raise StudioError("ITEM_NOT_PENDING")
    from .studio_history import record
    await record(client_id, item_id, "excluiu o conteúdo da fila de aprovação",
                 actor_name=actor_name, actor_id=user_id, side="mugo")
