"""Marcos de pedido para o executor existente de fluxos comerciais."""
from datetime import timedelta
from hashlib import sha256
from urllib.parse import quote, urlsplit
import json

from . import email_marketing
from .ig_supabase import sb_select
from .sales_by_origin import _paged

EMAIL_CONSENT_KINDS = ("remarketing_entrega", "avaliacao_entrega")
KINDS = ("compra_paga", "rastreio", *EMAIL_CONSENT_KINDS)


def tracking_link(value):
    if not isinstance(value, str):
        return ""
    try:
        url = urlsplit(value)
    except ValueError:
        return ""
    return value if url.scheme == "https" and url.hostname and not url.username and not url.password else ""


def shopify_shipments(payload, deliveries=None):
    for row in payload.get("fulfillments") or []:
        if row.get("status") != "success" or not row.get("id"):
            continue
        urls = row.get("tracking_urls") or [row.get("tracking_url")]
        for url in filter(None, map(tracking_link, urls)):
            yield (str(row["id"]), url, row.get("updated_at"), (deliveries or {}).get(str(row["id"])) or row.get("delivered_at"))


def wake_shipments(products):
    for product in products:
        for row in product.get("rastreamentos") or []:
            link = tracking_link(row.get("urlRastreamento"))
            if link and row.get("dataEnviado"):
                yield (str(row.get("rastreamento") or link), link, row.get("dataAtualizacao") or row["dataEnviado"], row.get("dataEntrega"))


async def candidates(client_id, provider, contacts, flows, now):
    from .commercial_flows import _dt

    since = (now - timedelta(days=max(f["delay_days"] for f in flows) + 3)).isoformat()
    by_email = {c["email"]: c for c in contacts}
    filters = {"client_id": f"eq.{client_id}"}
    payments = {}
    delivered_by_shop = {}
    wake = None
    if provider == "shopify":
        orders, _ = await _paged("shopify_orders", select="shop_domain,shopify_order_id,name,email,cancelled_at,financial_status,fulfillment_status,raw_payload",
                                 filters={**filters, "updated_at_shopify": f"gte.{since}"}, order="updated_at_shopify.desc,shopify_order_id.asc")
        if any(f["kind"] == "compra_paga" for f in flows):
            events, _ = await _paged("shopify_webhook_events", select="shop_domain,payload_json,received_at", filters={
                **filters, "topic": "eq.orders/paid", "status": "eq.processed", "received_at": f"gte.{since}"},
                order="received_at.asc,id.asc")
            for event in events:
                payload = event.get("payload_json") or {}
                payments.setdefault((event["shop_domain"], str(payload.get("id"))), payload.get("updated_at") or event["received_at"])
        if any(f["kind"] in EMAIL_CONSENT_KINDS for f in flows):
            events, _ = await _paged("shopify_webhook_events", select="shop_domain,payload_json", filters={
                **filters, "topic": "eq.fulfillment_events/create", "status": "eq.processed", "received_at": f"gte.{since}"},
                order="received_at.asc,id.asc")
            for event in events:
                payload = event.get("payload_json") or {}
                if payload.get("status") == "delivered" and payload.get("fulfillment_id") and _dt(payload.get("happened_at")):
                    delivered_by_shop.setdefault(event["shop_domain"], {})[str(payload["fulfillment_id"])] = payload["happened_at"]
    elif provider == "fbits":
        orders, _ = await _paged("fbits_orders", select="order_id,customer_id,approved_at,is_valid,raw,order_date,status_name",
                                 filters={**filters, "source_updated_at": f"gte.{since}"}, order="source_updated_at.desc,order_id.asc")
        rows, _ = await _paged("fbits_customers", select="fbits_customer_id,email", filters=filters, order="fbits_customer_id.asc")
        emails = {str(row["fbits_customer_id"]): row.get("email") for row in rows}
        if any(f["kind"] != "compra_paga" for f in flows):
            from .fbits_connections import load_fbits_connection, get_connection, require_fbits_not_in_cooldown
            from .fbits_client import FbitsClient
            connection = await load_fbits_connection(client_id)
            if connection and not connection.get("disconnected_at") and connection.get("status") != "disconnected":
                require_fbits_not_in_cooldown(connection, now)
                full = await get_connection(client_id, connection["id"], include_token=True)
                token = json.loads(full.get("_token") or "{}").get("token")
                if token:
                    wake = FbitsClient(token)
    else:
        return {}

    out = {flow["kind"]: [] for flow in flows}
    wake_budget = 30
    for row in orders:
        if provider == "shopify":
            if row.get("cancelled_at") or row.get("financial_status") not in {"paid", "partially_refunded"}:
                continue
            raw = row.get("raw_payload") or {}
            order = row["shopify_order_id"]
            identity = f"{row['shop_domain']}/{order}"
            email = row.get("email")
            paid = payments.get((row["shop_domain"], str(order)))
            shipments = list(shopify_shipments(raw, delivered_by_shop.get(row["shop_domain"]))) if row.get("financial_status") == "paid" else []
        else:
            if row.get("is_valid") is not True or not row.get("approved_at"):
                continue
            order = row["order_id"]
            identity = str(order)
            email = emails.get(str(row.get("customer_id")))
            paid = row["approved_at"]
            shipments = []
        contact = by_email.get(email_marketing.valid_email(email))
        if not contact:
            continue
        if wake and provider == "fbits" and wake_budget:
            wake_budget -= 1
            from .fbits_client import FbitsApiError
            try:
                shipment_rows = await wake.order_tracking(quote(str(order), safe=""))
            except FbitsApiError as exc:
                if exc.status_code == 404:
                    shipment_rows = []
                elif exc.status_code in (401, 403, 429):
                    wake = None
                    shipment_rows = []
                else:
                    raise
            shipments = list(wake_shipments(shipment_rows))
        fully_shipped = (row.get("fulfillment_status") == "fulfilled" and all(
            item.get("status") in {"cancelled", "failure", "error"} or any(shipment[0] == str(item.get("id")) for shipment in shipments)
            for item in raw.get("fulfillments") or [])
            if provider == "shopify" else str(row.get("status_name") or "").strip().casefold() in {"entregue", "pedido entregue"})
        for flow in flows:
            kind = flow["kind"]
            milestones = []
            if kind == "compra_paga":
                milestones = [(identity, "", paid)]
            elif kind == "rastreio":
                milestones = [(f"{identity}/{shipment}/{url}", url, sent) for shipment, url, sent, _ in shipments]
            elif fully_shipped and shipments and all(_dt(delivered) for _, _, _, delivered in shipments):
                delivery = max(_dt(delivered) for _, _, _, delivered in shipments)
                last_order = _dt(contact.get("last_order_at"))
                order_date = _dt((row.get("raw_payload") or {}).get("created_at") or row.get("order_date"))
                if kind == "avaliacao_entrega" or (order_date and (not last_order or last_order <= order_date)):
                    milestones = [(identity, "", delivery.isoformat())]
            for key, url, value in milestones:
                at = _dt(value)
                activated = _dt(flow.get("updated_at"))
                if not at or not activated or at < activated:
                    continue
                due = at + timedelta(days=flow["delay_days"])
                if due <= now < due + timedelta(days=3):
                    ref = sha256(f"{provider}/{key}".encode()).hexdigest()[:32]
                    out[kind].append(({**contact, "pedido": str(row.get("name") or order), "link_rastreio": url}, ref))
    return out
