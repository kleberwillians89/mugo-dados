"""Controle de consumo de produção: RPCs atômicas ``intel_reserve``/``intel_settle`` (migration 000186).

Qualquer falha ao falar com o banco = bloqueado (nunca chamar fornecedor sem reserva registrada).
"""
from __future__ import annotations

from typing import Any, Optional

from .budget import DENY_UNAVAILABLE, Decision, Reservation


class SupabaseBudget:
    async def reserve(self, *, provider: str, units: int, client_id: Optional[str], feature: str,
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
