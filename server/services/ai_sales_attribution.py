"""Read-only comparison using attribution evidence already stored with orders."""
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Any

PLATFORMS = {
    "chatgpt": {"chatgpt", "chatgpt.com", "chat.openai.com"},
    "perplexity": {"perplexity", "perplexity.ai"},
    "copilot": {"microsoft_copilot", "copilot.microsoft.com"},
    "gemini": {"gemini", "gemini.google.com"},
    "claude": {"claude", "claude.ai"},
}
PAID_MEDIA = {"cpc", "ppc", "paid", "paid_search", "paid_ai", "paid_social"}
ORGANIC_MEDIA = {"organic", "organic_ai"}


def _token(value: Any) -> str:
    return str(value or "").strip().lower().removeprefix("www.")


def _platform(value: Any) -> str | None:
    token = _token(value)
    return next((key for key, aliases in PLATFORMS.items() if token in aliases), None)


def classify_ai_origin(order: Mapping[str, Any], *, commerce_provider: str) -> tuple[str | None, str, str, str]:
    """Platform, traffic, evidence and reason. Evidence describes linkage, not causality."""
    attribution = _token(order.get("attribution_source"))
    source = _platform(order.get("utm_source"))
    referrer = _platform(order.get("referrer_domain"))
    native = _platform(order.get("origin_detail")) if attribution in {"platform", "declared"} else None
    platforms = {item for item in (source, referrer, native) if item}
    if len(platforms) > 1 or (platforms and attribution == "click_id"):
        return None, "undetermined", "unidentified", "conflicting_signals"
    if not platforms:
        return None, "undetermined", "unidentified", "no_ai_signal"

    platform = platforms.pop()
    medium = _token(order.get("utm_medium"))
    traffic = "undetermined"
    if source and attribution in {"utm", "ga4"}:
        if medium in PAID_MEDIA:
            traffic = "paid"
        elif medium in ORGANIC_MEDIA:
            traffic = "organic"
    if native and attribution == "platform":
        # Shopify origin_detail is source_name. Wake also uses origin_detail for
        # the customer's contact origin, whose collection method is unknown.
        if commerce_provider == "shopify":
            return platform, traffic, "verified", "shopify_order_source"
        return platform, traffic, "estimated", "wake_origin_detail"
    if attribution == "declared":
        return platform, traffic, "declared", "declared_origin"
    if source and attribution == "ga4":
        return platform, traffic, "estimated", "ga4_transaction_attribution"
    return platform, traffic, "estimated", "utm" if source else "referrer"


def compare_ai_origins(orders: Iterable[Mapping[str, Any]], id_field: str, *, commerce_provider: str) -> dict[str, Any]:
    groups: Counter[tuple] = Counter()
    seen: set[str] = set()
    duplicates = missing_identity = 0
    for order in orders:
        order_id = str(order.get(id_field) or "").strip()
        if not order_id:
            missing_identity += 1
            continue
        if order_id in seen:
            duplicates += 1
            continue
        seen.add(order_id)
        current = str(order.get("origin_channel") or "unknown")
        groups[(current, *classify_ai_origin(order, commerce_provider=commerce_provider))] += 1
    return {
        "unique_orders": len(seen),
        "duplicates_ignored": duplicates,
        "missing_identity_excluded": missing_identity,
        "groups": [
            {"current_channel": current, "platform": platform, "traffic": traffic,
             "evidence": evidence, "reason": reason, "orders": count}
            for (current, platform, traffic, evidence, reason), count in sorted(
                groups.items(), key=lambda item: tuple(part or "" for part in item[0]),
            )
        ],
    }
