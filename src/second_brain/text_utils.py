"""Turkish-aware text normalization, slugification, and safe FTS5 query building."""

from __future__ import annotations

import re
import unicodedata

_TR_MAP = str.maketrans(
    {
        "İ": "i",
        "I": "i",
        "ı": "i",
        "Ç": "c",
        "ç": "c",
        "Ğ": "g",
        "ğ": "g",
        "Ö": "o",
        "ö": "o",
        "Ş": "s",
        "ş": "s",
        "Ü": "u",
        "ü": "u",
    }
)

_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_SLUG_SEP_RE = re.compile(r"[^a-z0-9]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_FTS_RESERVED = {"and", "or", "not", "near"}


def normalize_tr(text: str) -> str:
    """Fold Turkish characters to ASCII equivalents and normalize whitespace."""
    if not text:
        return ""
    folded = text.translate(_TR_MAP).lower()
    decomposed = unicodedata.normalize("NFKD", folded)
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return _MULTI_SPACE_RE.sub(" ", ascii_only).strip()


def slugify(text: str, max_len: int = 48) -> str:
    """Create a filesystem-safe ASCII slug from arbitrary text."""
    normalized = normalize_tr(text)
    cleaned = _SLUG_SEP_RE.sub("-", normalized).strip("-")
    if not cleaned:
        return "memory"
    return cleaned[:max_len].strip("-") or "memory"


def tokenize_query(query: str) -> list[str]:
    """Extract clean alphanumeric tokens suitable for FTS5 prefix matching."""
    normalized = normalize_tr(query)
    cleaned = _NON_ALNUM_RE.sub(" ", normalized)
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in cleaned.split():
        if len(raw) < 2 or raw in _FTS_RESERVED:
            continue
        if raw not in seen:
            seen.add(raw)
            tokens.append(raw)
    return tokens


def build_fts_query(query: str) -> tuple[str, list[str]]:
    """Build a safe FTS5 MATCH expression and return (fts_expr, tokens).

    Uses prefix matching (`"tok"*`) joined with OR so recall can score
    both full and partial multi-term matches without ever raising FTS5 syntax errors.
    """
    tokens = tokenize_query(query)
    if not tokens:
        return "", []
    expr = " OR ".join(f'"{tok}"*' for tok in tokens)
    return expr, tokens
