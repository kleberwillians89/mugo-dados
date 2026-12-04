"""MCI v1: deterministic, internal read-only recommendation preview.

No network, storage, model call, task or execution. Consumers must supply a
fresh, server-authorized single-tenant/single-user snapshot; never trust input
from a browser or expose this service until the authorization review is done.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from typing import Any, Literal, Mapping, Sequence

from .source_capabilities import SOURCES
from .mci_detectors import Observation, evaluate
from .mci_operational_context import OperationalContext

CONTRACT_VERSION = 1
MAX_AGE = timedelta(hours=2)
Kind = Literal["alert", "pending", "recommendation"]


@dataclass(frozen=True)
class Rule:
    kind: Kind
    source: str
    title: str
    explanation: str
    route: str
    priority: int
    critical: bool = False
    needs_observed_data: bool = True


# Reuse the existing detector outputs, not the old message text or action
# payload (which may contain confidential values or a send operation).
RULES = {
    "custo_subindo": Rule("recommendation", "paid_media", "Revise o custo da campanha",
                         "A regra existente sinalizou aumento do custo por resultado. Confira os dados antes de decidir qualquer ajuste.", "media", 80),
    "aprovacao_parada": Rule("pending", "calendar_work_history", "Confira aprovações pendentes",
                             "Há um aviso de aprovação em atraso.", "final_approval", 70),
    "publicacao_falhou": Rule("alert", "calendar_work_history", "Confira uma publicação com falha",
                              "O monitoramento existente registrou uma falha de publicação.", "calendar", 100, True),
    "data_com_rascunho:posts": Rule("pending", "calendar_work_history", "Revise os conteúdos próximos",
                                   "Há um aviso de conteúdo agendado ainda em rascunho ou ajuste.", "calendar", 50),
    "data_com_rascunho:email": Rule("pending", "email_marketing", "Revise o e-mail programado",
                                   "Há um aviso de e-mail próximo da data de envio ainda em rascunho.", "email_marketing", 50),
    "conta_sem_saldo": Rule("alert", "paid_media", "Confira a conta de anúncios",
                            "O monitoramento existente registrou uma restrição na conta de anúncios.", "media", 95, True, False),
}
PROVIDERS = {
    "meta_ads": "paid_media", "google_ads": "paid_media",
    "instagram": "social_media", "facebook": "social_media",
    "tiktok": "social_media", "pinterest": "social_media",
    "shopify": "ecommerce", "fbits": "ecommerce", "ga4": "sales_attribution",
}


def _rule(kind: str, key: str) -> Rule | None:
    prefix, separator, ref = key.partition(":")
    if not separator or prefix != kind or not ref:
        return None
    if kind == "data_com_rascunho":
        return RULES.get("data_com_rascunho:posts" if ref == "posts" else
                         "data_com_rascunho:email" if ref.startswith("email:") and len(ref) > 6 else "")
    if kind == "integracao_caida":
        source = PROVIDERS.get(ref)
        return Rule("alert", source, "Confira a integração",
                    "O monitoramento registrou um problema na conexão. Confira a integração antes de interpretar os dados.", "integrations", 60,
                    needs_observed_data=False) if source else None
    return RULES.get(kind)


def _time(value: Any) -> datetime | None:
    try:
        result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return result.astimezone(timezone.utc) if result.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def _digest(*values: Any) -> str:
    return sha256(json.dumps(values, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _available(source: Mapping[str, Any], rule: Rule) -> bool:
    commercial = source.get("commercial", {}).get("state")
    expected = "not_catalogued" if SOURCES[rule.source].module is None else "available"
    if commercial != expected or source.get("permissions", {}).get("view") is not True:
        return False
    if source.get("capabilities", {}).get("consult", {}).get("state") != "available":
        return False
    if rule.needs_observed_data:
        if source.get("data", {}).get("availability") != "observed":
            return False
        if source.get("capabilities", {}).get("recommend", {}).get("state") != "candidate":
            return False
    return True


@dataclass(frozen=True)
class AuthorizedSnapshot:
    """Trusted backend-only input, not a grant of access.

    inventory is the PR #724 result for this exact principal. notices are only
    the rows individually cleared for that principal by the caller (including
    record-level visibility). allowed_routes is a server-verified destination
    scope, not frontend canView. observed timestamps are server supplied.
    Neither inventory nor this contract establishes authorization on its own.
    """
    client_id: str
    user_id: str
    inventory: Mapping[str, Any]
    notices: Sequence[Mapping[str, Any]]
    allowed_routes: frozenset[str]
    inventory_checked_at: datetime
    context_version: str | None = None
    dismissals: Sequence[Mapping[str, Any]] = ()
    observations: tuple[Observation, ...] = ()
    operational_context: OperationalContext | None = None


def preview(snapshot: AuthorizedSnapshot, *, now: datetime, limit: int = 3) -> dict[str, Any]:
    """Pure preview; not a public response or a persistence/approval contract."""
    if not snapshot.client_id or not snapshot.user_id or now.tzinfo is None:
        raise ValueError("Explicit tenant, user and timezone required")
    if not 1 <= limit <= 100:
        raise ValueError("Invalid limit")
    inventory = snapshot.inventory
    if inventory.get("client_id") != snapshot.client_id or inventory.get("contract_version") != 1:
        raise ValueError("Inventory contract or tenant mismatch")
    if snapshot.inventory_checked_at.tzinfo is None:
        raise ValueError("Inventory timestamp must be timezone-aware")
    age = now - snapshot.inventory_checked_at
    if age < timedelta(0) or age > MAX_AGE:
        return {"contract_version": CONTRACT_VERSION, "status": "unavailable", "items": [], "total": None}
    sources: dict[str, Mapping[str, Any]] = {}
    for source in inventory.get("sources", []):
        key = source.get("source")
        if key not in SOURCES:
            continue
        if key in sources:
            raise ValueError("Duplicate inventory source")
        sources[key] = source
    brand = sources.get("brand_context", {})
    context_version = snapshot.context_version if (
        brand.get("permissions", {}).get("view") is True
        and brand.get("commercial", {}).get("state") == "not_catalogued"
        and brand.get("capabilities", {}).get("consult", {}).get("state") == "available"
        and brand.get("data", {}).get("availability") == "observed"
    ) else None
    hidden: dict[str, int] = {}
    for row in snapshot.dismissals:
        if row.get("client_id") != snapshot.client_id or row.get("user_id") != snapshot.user_id:
            continue
        level = row.get("level")
        key = row.get("notice_key")
        if isinstance(key, str) and type(level) is int and level >= 1:
            hidden[key] = max(level, hidden.get(key, 0))
    selected: dict[str, dict[str, Any]] = {}
    for row in snapshot.notices:
        if row.get("client_id") != snapshot.client_id or row.get("resolved_at") is not None:
            continue
        key, kind, level = row.get("key"), row.get("kind"), row.get("level")
        if not isinstance(key, str) or not isinstance(kind, str) or len(key) > 160 or type(level) is not int or level < 1:
            continue
        rule = _rule(kind, key)
        seen = _time(row.get("last_seen_at"))
        if (rule is None or seen is None or seen > now or now - seen >= MAX_AGE
                or rule.route not in snapshot.allowed_routes or rule.source not in sources
                or not _available(sources[rule.source], rule) or hidden.get(key, 0) >= level):
            continue
        identity = _digest("mci-notice", snapshot.client_id, key)
        # The detector facts are trusted backend data. Never return the raw data.
        # Refreshing last_seen_at alone must not trigger a new interpretation.
        try:
            revision = _digest(identity, kind, level, row.get("data"), context_version)
        except (ValueError, TypeError):
            continue
        item = {
            "id": identity, "client_id": snapshot.client_id, "kind": rule.kind, "state": "suggested",
            "title": rule.title, "explanation": rule.explanation, "priority": rule.priority, "critical": rule.critical,
            "severity": level, "observed_at": seen.isoformat(), "expires_at": (seen + MAX_AGE).isoformat(),
            "sources": [rule.source], "context_version": context_version,
            "interpretation": "deterministic_rule", "evidence": [{"source": rule.source, "type": "existing_notice",
                         "reference": key, "observed_at": seen.isoformat(), "quality": "signal_only"}],
            "action": {"type": "review", "route": rule.route, "requires_authorization": True},
            "execution": "not_authorized", "proposal": None,
        }
        # Stable across identical reevaluations; version changes with evidence
        # or context, not with page visits.
        item["version"] = revision
        old = selected.get(identity)
        if old is None or (item["observed_at"], level, revision) > (old["observed_at"], old["severity"], old["version"]):
            selected[identity] = item
    detector_status = []
    descriptions = {
        "queda_pedidos": ("Revise a redução de pedidos", "A comparação de períodos completos indica redução de pedidos reconhecidos. Investigue as causas antes de agir.", 75),
        "alta_pedidos": ("Investigue o crescimento de pedidos", "A comparação de períodos completos indica crescimento de pedidos reconhecidos. Avalie fatores que podem ter contribuído.", 55),
        "recompra_inativa": ("Avalie uma ação de recompra", "Há compradores recorrentes sem nova compra dentro do ciclo validado para este canal. Confira compras em outros canais e as permissões de contato.", 65),
        "sem_conversao": ("Investigue resultados reportados da campanha", "O período completo registra investimento e nenhum resultado reportado para o objetivo validado. Isso não prova ausência de vendas nem falha técnica. Avalie a oferta, o público e a jornada.", 65),
        "custo_conversao_alto": ("Revise o custo por conversão", "O custo por resultado reportado aumentou em períodos comparáveis. Avalie o objetivo, a oferta e o contexto antes de ajustar a campanha.", 80),
    }
    # One observation per detector/provider/resource. Conflicting snapshots must
    # never yield simultaneous contradictory recommendations. Do not fall back
    # to older evidence if the newest snapshot is incomplete.
    groups = {}
    for observation in snapshot.observations:
        if observation.client_id != snapshot.client_id or observation.user_id != snapshot.user_id:
            continue
        key = (observation.detector, observation.provider, observation.resource)
        groups.setdefault(key, []).append(observation)
    for group in groups.values():
        if any(o.checked_at.tzinfo is None for o in group):
            continue
        latest_at = max(o.checked_at for o in group)
        latest = [o for o in group if o.checked_at == latest_at]
        observation = latest[0]
        status, candidate = evaluate(observation, client_id=snapshot.client_id,
            user_id=snapshot.user_id, inventory=inventory, routes=snapshot.allowed_routes, now=now, operational_context=snapshot.operational_context)
        # Denied observations never disclose source or resource metadata.
        if status == "scope_denied":
            continue
        if any(o != observation for o in latest):
            status, candidate = "conflicting_input", None
        detector_status.append({"detector": observation.detector, "status": status})
        if not candidate:
            continue
        kind = candidate["kind"]
        identity = _digest("mci-detector", snapshot.client_id, kind, candidate["provider"], candidate["resource"])
        level = candidate["severity"]
        if hidden.get(identity, 0) >= level:
            continue
        title, explanation, priority = descriptions[kind]
        facts = candidate["facts"]
        if kind in {"sem_conversao", "custo_conversao_alto"}:
            # No repair diagnosis, even when a technical test is absent or fails.
            # The specialist may inspect the separate technical evidence.
            explanation += " A análise especializada deve distinguir mensuração de desempenho comercial."
        revision = _digest(identity, candidate["definition"], candidate["start"], candidate["end"], facts, context_version, candidate["operational_revision"])
        item = {"id": identity, "client_id": snapshot.client_id, "kind": "recommendation",
            "state": "suggested", "title": title, "explanation": explanation, "priority": priority,
            "critical": False, "severity": level, "observed_at": candidate["observed_at"],
            "expires_at": (observation.checked_at + MAX_AGE).isoformat(),
            "sources": candidate["sources"], "context_version": context_version,
            "interpretation": "deterministic_rule", "version": revision,
            "evidence": [{"source": candidate["sources"][0], "provider": candidate["provider"],
                "type": "detector_comparison", "reference": identity, "observed_at": candidate["observed_at"],
                "quality": "verified_window", "start": candidate["start"], "end": candidate["end"]}],
            "action": {"type": "review", "route": candidate["route"], "requires_authorization": True},
            "execution": "not_authorized", "proposal": None}
        old = selected.get(identity)
        if old is None or (item["observed_at"], level, revision) > (old["observed_at"], old["severity"], old["version"]):
            selected[identity] = item

    items = sorted(selected.values(), key=lambda item: (-int(item["critical"]), -item["priority"],
                                                        -item["severity"], item["id"]))
    return {"contract_version": CONTRACT_VERSION, "status": "preview", "items": items[:limit], "total": len(items), **({"detector_status": sorted(detector_status, key=lambda x: (x["detector"], x["status"]))} if snapshot.observations else {})}
