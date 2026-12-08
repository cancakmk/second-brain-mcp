"""Multilingual Unicode text normalization, CJK segmentation, slugification, and safe FTS5 queries."""

from __future__ import annotations

import hashlib
import re
import unicodedata

# Fold Turkish dotted/dotless I and European ligatures/special letters not decomposed by NFKD.
_SPECIAL_FOLD_MAP = str.maketrans(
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
        "ß": "ss",
        "ẞ": "ss",
        "Ø": "o",
        "ø": "o",
        "Æ": "ae",
        "æ": "ae",
        "Œ": "oe",
        "œ": "oe",
        "Ł": "l",
        "ł": "l",
        "Đ": "d",
        "đ": "d",
        "Ð": "d",
        "ð": "d",
        "Þ": "th",
        "þ": "th",
    }
)

# Segment CJK Han/Kana characters into space-separated tokens (Hangul is already space-delimited).
_CJK_CHAR_RE = re.compile(r"([\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff])")
_NON_WORD_RE = re.compile(r"[^\w\s]+|_+", re.UNICODE)
_SLUG_SEP_RE = re.compile(r"[^a-z0-9]+")
_MULTI_SPACE_RE = re.compile(r"\s+")
_FTS_RESERVED = {"and", "or", "not", "near"}


def normalize_text(text: str) -> str:
    """Normalize multilingual text (Turkish/European folding, NFKD diacritic stripping, CJK spacing)."""
    if not text:
        return ""
    folded = text.translate(_SPECIAL_FOLD_MAP).casefold()
    decomposed = unicodedata.normalize("NFKD", folded)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    recomposed = unicodedata.normalize("NFC", stripped)
    segmented = _CJK_CHAR_RE.sub(r" \1 ", recomposed)
    return _MULTI_SPACE_RE.sub(" ", segmented).strip()


# Backwards-compatible alias for earlier imports.
normalize_tr = normalize_text


def slugify(text: str, max_len: int = 48) -> str:
    """Create a filesystem-safe ASCII slug, with collision-free hashes for non-Latin titles."""
    normalized = normalize_text(text)
    cleaned = _SLUG_SEP_RE.sub("-", normalized).strip("-")
    if cleaned:
        return cleaned[:max_len].strip("-") or "memory"
    if any(ch.isalnum() for ch in text):
        digest = hashlib.sha1(text.strip().encode("utf-8")).hexdigest()[:8]
        return f"memory-{digest}"
    return "memory"


def tokenize_query(query: str) -> list[str]:
    """Extract clean Unicode alphanumeric tokens suitable for FTS5 prefix matching."""
    normalized = normalize_text(query)
    cleaned = _NON_WORD_RE.sub(" ", normalized)
    tokens: list[str] = []
    seen: set[str] = set()
    for raw in cleaned.split():
        if len(raw) < 2 and not _CJK_CHAR_RE.fullmatch(raw):
            continue
        if raw in _FTS_RESERVED:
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
