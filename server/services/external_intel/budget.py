"""Reserva de crédito antes de cada chamada externa.

Contrato (vale para qualquer backend):
  * ``reserve`` acontece ANTES da requisição e é atômico; sem reserva aprovada, não há chamada;
  * franquia desconhecida = bloqueado; nunca há excedente pago automático;
  * 20% da franquia de cada fornecedor ficam de reserva de segurança e não são usados;
  * ``settle`` confirma o consumo real (ou devolve a reserva quando a chamada não aconteceu/não cobrou).

Backend ``memory`` (homologação): franquia por ``INTEL_<FORNECEDOR>_MONTHLY_UNITS`` e contagem em
processo. O controle de produção (padrão: por empresa, global e entre processos) é o backend
``supabase``, com as RPCs ``intel_reserve``/``intel_settle`` (migration 000186).
"""
from __future__ import annotations

import asyncio
import itertools
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Dict, Optional, Protocol

from . import config

SAFETY_RESERVE_PCT = 20

DENY_LIMIT_UNKNOWN = "limit_unknown"
DENY_INSUFFICIENT = "insufficient_credits"
DENY_TENANT = "tenant_limit"
DENY_DISABLED = "provider_disabled"
DENY_UNAVAILABLE = "budget_unavailable"


@dataclass
class Reservation:
    id: str
    provider: str
    units: int
    client_id: Optional[str]
    feature: str


@dataclass
class Decision:
    reservation: Optional[Reservation]
    reason: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.reservation is not None


class BudgetGate(Protocol):
    async def reserve(self, *, provider: str, units: int, client_id: Optional[str], feature: str,
                      need: str, query_hash: str) -> Decision: ...

    async def settle(self, reservation: Reservation, *, units_used: int, ok: bool,
                     error_code: Optional[str] = None) -> None: ...


def usable_units(limit: Optional[int], reserve_pct: int = SAFETY_RESERVE_PCT) -> Optional[int]:
    """Quanto da franquia pode ser usado: franquia menos a reserva de segurança (arredondado para baixo)."""
    if limit is None or limit < 0:
        return None
    return int(math.floor(limit * (100 - max(0, min(100, reserve_pct))) / 100))


class MemoryBudget:
    """Controle por processo, para homologação. Zera no início de cada mês (UTC)."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._used: Dict[str, int] = {}
        self._month = self._current_month()
        self._ids = itertools.count(1)

    @staticmethod
    def _current_month() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    async def reserve(self, *, provider: str, units: int, client_id: Optional[str], feature: str,
                      need: str, query_hash: str) -> Decision:
        usable = usable_units(config.monthly_units(provider))
        if usable is None:
            return Decision(None, DENY_LIMIT_UNKNOWN)
        async with self._lock:
            if self._month != self._current_month():
                self._used.clear()
                self._month = self._current_month()
            used = self._used.get(provider, 0)
            if used + units > usable:
                return Decision(None, DENY_INSUFFICIENT)
            self._used[provider] = used + units
            return Decision(Reservation(f"mem-{next(self._ids)}", provider, units, client_id, feature))

    async def settle(self, reservation: Reservation, *, units_used: int, ok: bool,
                     error_code: Optional[str] = None) -> None:
        refund = max(0, reservation.units - max(0, units_used))
        if refund:
            async with self._lock:
                self._used[reservation.provider] = max(0, self._used.get(reservation.provider, 0) - refund)

    def used(self, provider: str) -> int:
        return self._used.get(provider, 0)


_gate: Optional[BudgetGate] = None


def set_gate(gate: Optional[BudgetGate]) -> None:
    global _gate
    _gate = gate


def get_gate() -> BudgetGate:
    global _gate
    if _gate is None:
        if config.budget_backend() == "supabase":
            from .supabase_budget import SupabaseBudget
            _gate = SupabaseBudget()
        else:
            _gate = MemoryBudget()
    return _gate
