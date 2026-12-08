"""Lifecycle eligibility rules. No sending or database side effects."""
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo


def registration_ref(contact, now, activated_at):
    """Only new, explicitly dated registrations with no purchases."""
    if contact.get("orders") != 0:
        return None
    try:
        created = datetime.fromisoformat(str(contact.get("registered_at")).replace("Z", "+00:00"))
        if any(x.tzinfo is None for x in (created, now, activated_at)):
            return None
        if activated_at <= created <= now < created + timedelta(days=1):
            return "registration"
    except (ValueError, TypeError, AttributeError):
        pass
    return None


def birthday_ref(contact, now, activated_at, timezone_name="America/Sao_Paulo"):
    """One reference per calendar year, on the actual birthday after 10 AM."""
    try:
        if now.tzinfo is None or activated_at.tzinfo is None or now < activated_at:
            return None
        local = now.astimezone(ZoneInfo(timezone_name))
        birthday = date.fromisoformat(str(contact.get("birth_date")))
        if birthday > local.date():
            return None
        if (birthday.month, birthday.day) == (local.month, local.day) and local.hour >= 10:
            return f"birthday-{local.year}"
    except (ValueError, TypeError, AttributeError, KeyError):
        pass
    return None
