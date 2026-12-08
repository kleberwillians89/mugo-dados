"""Tenant-scoped transport selection. No cross-provider retry."""
from __future__ import annotations

import os
from typing import Optional

from . import brand_whatsapp_templates, whatsapp_native
from .whatsapp_sources import bridge_for
from .studio_calendar import StudioError


async def select(client_id: str, number_id: Optional[str] = None) -> Optional[str]:
    """Preserve native sending; brand bridges require explicit rollout opt-in."""
    if (os.getenv("WHATSAPP_MARKETING_SEND_ENABLED") or "").strip().lower() != "true":
        print(f"[whatsapp_transport] tenant={client_id} reason=global_disabled")
        return None
    numbers = await whatsapp_native.active_number_ids(client_id)
    if numbers:
        return "native"
    if number_id:
        print(f"[whatsapp_transport] tenant={client_id} reason=configured_native_number_unavailable")
        return None
    enabled = {v.strip().lower() for v in os.getenv("WHATSAPP_BRAND_SEND_TENANTS", "").split(",") if v.strip()}
    if client_id.lower() in enabled and bridge_for(client_id):
        return "brand"
    print(f"[whatsapp_transport] tenant={client_id} reason=brand_not_enabled_or_not_connected")
    return None


async def list_templates(client_id: str, number_id: Optional[str] = None):
    provider = await select(client_id, number_id)
    if provider == "native":
        return await whatsapp_native.list_templates(client_id)
    if provider == "brand":
        return await brand_whatsapp_templates.list_templates(client_id)
    raise StudioError("WHATSAPP_TRANSPORT_UNAVAILABLE")


async def send_template(client_id: str, *, number_id: Optional[str], to: str,
                        template: str, language: str, params: list[str]) -> str:
    provider = await select(client_id, number_id)
    if provider == "native":
        result = await whatsapp_native.send_template(client_id, number_id=number_id, to=to,
                                                     template=template, language=language, params=params)
    elif provider == "brand":
        result = await brand_whatsapp_templates.send_template(client_id, to=to, template=template,
                                                               language=language, params=params)
    else:
        raise StudioError("WHATSAPP_TRANSPORT_UNAVAILABLE")
    if not isinstance(result, str) or not result:
        raise StudioError("WHATSAPP_SEND_UNCONFIRMED")
    return result
