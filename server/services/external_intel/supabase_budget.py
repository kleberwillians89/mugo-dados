"""Controle de consumo de produção: RPCs atômicas ``intel_reserve``/``intel_settle`` (migration 000186).

Qualquer falha ao falar com o banco = bloqueado (nunca chamar fornecedor sem reserva registrada).
"""
from __future__ import annotations

import time
from typing import Any, Dict, Optional

from .budget import DENY_LIMIT_UNKNOWN, DENY_UNAVAILABLE, Decision, Reservation

SYNC_EVERY = 6 * 3600


class SupabaseBudget:
    def __init__(self) -> None:
        self._synced: Dict[str, float] = {}

    async def reserve(self, *, provider: str, units: int, client_id: Optional[str], feature: str,
                      need: str, query_hash: str) -> Decision:
        decision = await self._reserve(provider=provider, units=units, client_id=client_id, feature=feature,
                                       need=need, query_hash=query_hash)
        # Franquia ainda não conhecida: pergunta ao fornecedor (consulta de conta, não gasta busca) e tenta 1x.
        if decision.reason == DENY_LIMIT_UNKNOWN and time.monotonic() - self._synced.get(provider, -SYNC_EVERY) >= SYNC_EVERY:
            self._synced[provider] = time.monotonic()
            from .store import sync_provider
            if await sync_provider(provider):
                decision = await self._reserve(provider=provider, units=units, client_id=client_id, feature=feature,
                                               need=need, query_hash=query_hash)
        return decision

    async def _reserve(self, *, provider: str, units: int, client_id: Optional[str], feature: str,
                       need: str, query_hash: str) -> Decision:
        from ..ig_supabase import sb_rpc
        try:
            result: Any = await sb_rpc("intel_reserve", {
                "p_provider": provider, "p_client_id": client_id, "p_units": int(units),
                "p_feature": feature, "p_need": need, "p_query_hash": query_hash,
            })
        except Exception as exc:  # noqa: BLE001
            print(f"[external_intel][budget] reserve_failed provider={provider} error_type={type(exc).__name__}")
            return Decision(None, DENY_UNAVAILABLE)
        if isinstance(result, list):
            result = result[0] if result else {}
        if not isinstance(result, dict) or not result.get("ok") or not result.get("id"):
            reason = (result or {}).get("reason") if isinstance(result, dict) else None
            return Decision(None, str(reason or DENY_UNAVAILABLE))
        return Decision(Reservation(str(result["id"]), provider, int(units), client_id, feature))

    async def settle(self, reservation: Reservation, *, units_used: int, ok: bool,
                     error_code: Optional[str] = None) -> None:
        from ..ig_supabase import sb_rpc
        try:
            await sb_rpc("intel_settle", {"p_id": reservation.id, "p_units_used": max(0, int(units_used)),
                                          "p_ok": bool(ok), "p_error_code": error_code})
        except Exception as exc:  # noqa: BLE001 — reserva aberta expira sozinha em 15 min (conservador)
            print(f"[external_intel][budget] settle_failed provider={reservation.provider} error_type={type(exc).__name__}")
