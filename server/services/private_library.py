"""Private PDF originals: existing bucket, existing library records.

New PDF writes are private by default. An explicit deployment override can
restrict rollout or disable new private writes; existing reads remain private.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict
from urllib.parse import parse_qs, urlsplit

import httpx

from .storage_identity import tenant_segment
from .studio_calendar import StudioError

BUCKET = "studio-assets"
TTL_SECONDS = 3600
MIME = "application/pdf"
_NAME = re.compile(r"[A-Za-z0-9_-]+\.pdf")


def upload_enabled(client_id: str, content_type: str) -> bool:
    # Unset means every valid tenant. An explicit empty setting is the
    # existing rollback switch, not an implicit public fallback on error.
    selected = {x.strip() for x in os.getenv("PRIVATE_LIBRARY_PDF_TENANTS", "*").split(",") if x.strip()}
    return bool(tenant_segment(client_id) and content_type.lower() == MIME
                and (selected == {"*"} or client_id in selected))


def _base() -> str:
    base = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    try:
        p = urlsplit(base)
        if p.scheme == "https" and p.hostname and not (p.username or p.password or p.path or p.query or p.fragment):
            return base
    except ValueError:
        pass
    raise StudioError("STORAGE_NOT_CONFIGURED")


def _headers() -> dict[str, str]:
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or ""
    if not key:
        raise StudioError("STORAGE_NOT_CONFIGURED")
    return {"Authorization": f"Bearer {key}", "apikey": key}


def private_path(url: str, client_id: str) -> str | None:
    """Exact, stable reference; never accept arbitrary paths or signed URLs."""
    tenant = tenant_segment(client_id)
    if not tenant or not isinstance(url, str):
        return None
    try:
        base = _base()
    except StudioError:
        return None
    prefix = f"{base}/storage/v1/object/authenticated/{BUCKET}/studio-library/{tenant}/"
    if not url.startswith(prefix):
        return None
    name = url[len(prefix):]
    if not _NAME.fullmatch(name):
        return None
    return f"studio-library/{tenant}/{name}"


def reference_url(client_id: str, name: str) -> str:
    tenant = tenant_segment(client_id)
    if not tenant or not _NAME.fullmatch(name):
        raise StudioError("LIBRARY_URL_INVALID")
    return f"{_base()}/storage/v1/object/authenticated/{BUCKET}/studio-library/{tenant}/{name}"


def is_private_reference(url: Any) -> bool:
    """Classify even invalid/foreign references so they cannot fall back to public."""
    if not isinstance(url, str):
        return False
    try:
        return urlsplit(url).path.startswith(f"/storage/v1/object/authenticated/{BUCKET}/")
    except ValueError:
        return False


def is_private_signed_link(url: Any) -> bool:
    """A temporary bearer URL must not become a permanent library link."""
    if not isinstance(url, str):
        return False
    try:
        return urlsplit(url).path.startswith(f"/storage/v1/object/sign/{BUCKET}/")
    except ValueError:
        return False


def _signed_url(value: Any, path: str) -> str:
    # Storage returns /object/sign/... relative to /storage/v1, or an
    # absolute URL. Enforce exact origin/path and only a single token.
    base = _base()
    if not isinstance(value, str):
        raise StudioError("LIBRARY_READ_FAILED")
    if value.startswith("/object/sign/"):
        value = base + "/storage/v1" + value
    try:
        u, b = urlsplit(value), urlsplit(base)
        if (u.scheme != "https" or u.netloc != b.netloc or u.username or u.password
                or u.path != f"/storage/v1/object/sign/{BUCKET}/{path}"
                or u.fragment or any(ord(c) <= 32 for c in value)):
            raise ValueError("invalid signed reference")
        query = parse_qs(u.query, strict_parsing=True)
        if set(query) != {"token"} or len(query["token"]) != 1 or not query["token"][0]:
            raise ValueError("invalid token")
    except (ValueError, TypeError):
        raise StudioError("LIBRARY_READ_FAILED") from None
    return value


async def sign_read(client_id: str, reference: str) -> str:
    path = private_path(reference, client_id)
    if not path:
        raise StudioError("LIBRARY_URL_INVALID")
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as http:
            response = await http.post(
                f"{_base()}/storage/v1/object/sign/{BUCKET}/{path}",
                headers=_headers(), json={"expiresIn": TTL_SECONDS},
            )
            if response.status_code != 200:
                raise StudioError("LIBRARY_READ_FAILED")
            return _signed_url(response.json().get("signedURL"), path)
    except (httpx.HTTPError, ValueError, AttributeError):
        raise StudioError("LIBRARY_READ_FAILED") from None


def _row_path(client_id: str, row: Dict[str, Any]) -> str | None:
    url = row.get("url")
    if not is_private_reference(url):
        return None
    path = private_path(url, client_id)
    if (not path or row.get("client_id") != client_id or row.get("kind") != "arquivo"
            or str(row.get("mime_type") or "").lower() != MIME):
        raise StudioError("LIBRARY_URL_INVALID")
    return path


async def sign_many(client_id: str, references: list[str]) -> dict[str, str]:
    """Batch authorized references, verifying every returned path and result."""
    paths = {}
    for reference in references:
        path = private_path(reference, client_id)
        if not path:
            raise StudioError("LIBRARY_URL_INVALID")
        paths[path] = reference
    if not paths:
        return {}
    result = {}
    keys = list(paths)
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as http:
            for offset in range(0, len(keys), 100):
                chunk = keys[offset:offset+100]
                response = await http.post(
                    f"{_base()}/storage/v1/object/sign/{BUCKET}", headers=_headers(),
                    json={"expiresIn": TTL_SECONDS, "paths": chunk},
                )
                if response.status_code != 200:
                    raise StudioError("LIBRARY_READ_FAILED")
                seen = set()
                for row in response.json():
                    path = row.get("path")
                    if path not in chunk or path in seen or row.get("error"):
                        raise StudioError("LIBRARY_READ_FAILED")
                    seen.add(path)
                    result[paths[path]] = _signed_url(row.get("signedURL"), path)
                if seen != set(chunk):
                    raise StudioError("LIBRARY_READ_FAILED")
        return result
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        raise StudioError("LIBRARY_READ_FAILED") from None


async def browser_items(client_id: str, rows: list[Dict[str, Any]]) -> list[Dict[str, Any]]:
    """Serialize only registered, already-authorized rows; never caller URLs."""
    private = [row["url"] for row in rows if _row_path(client_id, row)]
    signed = await sign_many(client_id, private) if private else {}
    return [{**row, "url": signed[row["url"]], "private_file": True}
            if _row_path(client_id, row) else row for row in rows]


async def browser_item(client_id: str, row: Dict[str, Any]) -> Dict[str, Any]:
    return (await browser_items(client_id, [row]))[0]


def download_headers(client_id: str, reference: str) -> dict[str, str]:
    if not private_path(reference, client_id):
        raise StudioError("LIBRARY_URL_INVALID")
    return _headers()
