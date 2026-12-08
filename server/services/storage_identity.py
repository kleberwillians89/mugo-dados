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
