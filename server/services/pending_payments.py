"""Pure eligibility checks for pending payment reminders; no sending side effects."""
from datetime import datetime, timedelta
import re


def shopify_pix_due(order, now, *, activated_at, delay_minutes=30):
    """Return whether a synced order is eligible for further live verification.

    Unknown gateways and missing timestamps fail closed. A caller must recheck
    the live order and payment expiration before sending any reminder.
    """
    if order.get("cancelled_at") or order.get("financial_status") != "pending":
        return False
    raw = order.get("raw_payload") or {}
    if not isinstance(raw, dict) or raw.get("cancelled_at"):
        return False
    gateways = raw.get("payment_gateway_names")
    if not isinstance(gateways, list) or not any(
        isinstance(name, str) and re.search(r"\bpix\b", name, re.I)
        for name in gateways
    ):
        return False
    try:
        created = datetime.fromisoformat(str(raw.get("created_at")).replace("Z", "+00:00"))
        if any(value.tzinfo is None for value in (created, now, activated_at)):
            return False
        if not 0 <= delay_minutes <= 1440:
            return False
        due = created + timedelta(minutes=delay_minutes)
        return created >= activated_at and due <= now < due + timedelta(hours=1)
    except (ValueError, TypeError, AttributeError, OverflowError):
        return False
