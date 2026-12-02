"""Deduplicação de resultados externos entre fornecedores e rodadas."""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any, Dict, Iterable, List

from .safety import canonical_url


def fold(text: Any) -> str:
    value = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def url_key(url: str) -> str:
    return hashlib.sha256(canonical_url(url).encode()).hexdigest()[:40]


def title_key(title: Any) -> str:
    words = fold(title).split()
    return " ".join(words[:12]) if len(words) >= 4 else ""


def merge(*groups: Iterable[Dict[str, Any]], limit: int = 50) -> List[Dict[str, Any]]:
    """Mantém o primeiro de cada URL canônica/título; completa campos vazios com o duplicado (sem inventar)."""
    out: List[Dict[str, Any]] = []
    by_url: Dict[str, Dict[str, Any]] = {}
    by_title: Dict[str, Dict[str, Any]] = {}
    for group in groups:
        for item in group or []:
            if not isinstance(item, dict) or not item.get("url"):
                continue
            ukey = url_key(item["url"])
            tkey = title_key(item.get("title"))
            existing = by_url.get(ukey) or (by_title.get(tkey) if tkey else None)
            if existing is not None:
                for field in ("author", "published_at", "snippet", "content", "source_name"):
                    if not existing.get(field) and item.get(field):
                        existing[field] = item[field]
                continue
            row = dict(item)
            row["url_hash"] = ukey
            out.append(row)
            by_url[ukey] = row
            if tkey:
                by_title[tkey] = row
            if len(out) >= limit:
                return out
    return out
