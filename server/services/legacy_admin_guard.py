"""Preflight for legacy administration before any Auth or multi-step write.

The database fence is the final authority for memberships and permissions.
This preflight avoids Auth side effects and gives a clear error even if the
HTTP commercial pilot flag is absent. It is not an activation procedure.
"""
from fastapi import HTTPException

from .tenant_commercial_config import get_configuration


async def require_legacy_admin_write(client_id: str) -> None:
    try:
        state = await get_configuration(client_id)
        if state.get("client_id") != client_id or type(state.get("membership_guard_enabled")) is not bool:
            raise ValueError("invalid_membership_guard")
    except Exception:
        raise HTTPException(503, "Não foi possível verificar a configuração administrativa da empresa.") from None
    if state["membership_guard_enabled"]:
        raise HTTPException(409, "Esta empresa utiliza a administração independente. A operação antiga está bloqueada; use o fluxo revisado ou solicite suporte à Mugô.")
