"""Validate the existing internal Storage URL convention without network IO.

External links are not internal files. Never use a substring of an untrusted
URL as proof of the object's project, bucket or tenant.
"""
from __future__ import annotations

import os
import re
from urllib.parse import urlsplit

_TENANT = re.compile(r"[A-Za-z0-9_-]{1,80}")
_BUCKET = re.compile(r"[A-Za-z0-9_-]{1,100}")
_FILENAME = re.compile(r"[A-Za-z0-9_-]+[.][A-Za-z0-9]+")
_PREFIXES = frozenset({"studio-library", "studio-refs"})


def tenant_segment(client_id: str) -> str | None:
    """Reject ambiguous IDs rather than silently mapping two IDs to one path."""
    return client_id if isinstance(client_id, str) and _TENANT.fullmatch(client_id) else None


def own_object_url(url: str, client_id: str, *, prefix: str) -> str | None:
    """Return the canonical public URL of an owned internal object, or None.

    Both the configured origin and the exact path structure must match. The
    legacy filename convention (including non-UUID simple filenames) remains
    valid. Only server-issued folder layouts are accepted.
    """
    safe = tenant_segment(client_id)
    bucket = (os.getenv("IG_MEDIA_BUCKET") or "ig-media").strip()
    base = (os.getenv("SUPABASE_URL") or "").rstrip("/")
    if not safe or prefix not in _PREFIXES or not _BUCKET.fullmatch(bucket):
        return None
    if not isinstance(url, str) or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        return None
    try:
        b, u = urlsplit(base), urlsplit(url)
        if (b.scheme != "https" or not b.hostname or b.username or b.password
                or b.path or b.query or b.fragment
                or u.scheme != "https" or u.netloc != b.netloc
                or u.username or u.password or u.query or u.fragment
                or "?" in url or "#" in url):
            return None
        path = f"/storage/v1/object/public/{bucket}/{prefix}/{safe}/"
        if not u.path.startswith(path):
            return None
        filename = u.path[len(path):]
        if not _FILENAME.fullmatch(filename):
            return None
        canonical = base + path + filename
        return canonical if url == canonical else None
    except (TypeError, ValueError):
        return None


# These namespaces are allocated by the Mugoverso server. A public object
# is not automatically authorized for attachment to a different company.
_TENANT_MEDIA_PREFIXES = frozenset({
    "studio-art", "studio-library", "studio-refs", "clients", "ig-publish", "creator-kits",
})
_PUBLIC_MEDIA_ROUTES = ("/storage/v1/object/public/", "/storage/v1/render/image/public/")


def media_reference_allowed(url: str, client_id: str) -> bool:
    """Keep external links intact; enforce ownership for managed storage media.

    This is a reference boundary, not a substitute for a private bucket.
    Shared creator thumbnails and other unclassified public namespaces retain
    their existing distribution semantics. Temporary/private first-party
    object URLs cannot be persisted as editorial/publication references.
    """
    try:
        base = urlsplit((os.getenv("SUPABASE_URL") or "").rstrip("/"))
        parsed = urlsplit(url)
        if not base.hostname or (parsed.hostname or "").rstrip(".") != base.hostname.rstrip("."):
            return True  # Drive, Canva, and other legitimate external links.
        # Check ambiguity before the prefix test: browsers can normalize dot
        # segments and gateways can decode escaped path components.
        if (parsed.scheme != "https" or parsed.netloc != base.netloc
                or parsed.username or parsed.password
                or any(ord(c) <= 32 or ord(c) == 127 for c in url)
                or not re.fullmatch(r"[A-Za-z0-9_./-]*", parsed.path)
                or any(part in (".", "..") for part in parsed.path.split("/"))
                or "//" in parsed.path):
            return False
        if not parsed.path.startswith("/storage/"):
            return True
        if parsed.path.endswith("/"):
            return False
        route = next((prefix for prefix in _PUBLIC_MEDIA_ROUTES if parsed.path.startswith(prefix)), None)
        if not route:
            return False
        parts = parsed.path[len(route):].split("/")
        if len(parts) < 3:
            return False
        bucket, family = parts[:2]
        media_bucket = (os.getenv("IG_MEDIA_BUCKET") or "ig-media").strip()
        safe = tenant_segment(client_id)
        if bucket == media_bucket and family in _TENANT_MEDIA_PREFIXES:
            return bool(safe and len(parts) >= 4 and parts[2] == safe)
        if bucket == "email-marketing-images" and family == "email-marketing":
            return bool(safe and len(parts) >= 4 and parts[2] == safe.encode().hex())
        if bucket == "studio-assets":
            return False
        return True
    except (TypeError, ValueError):
        return False
