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
_TAG_SEP_RE = re.compile(r"[\s_]+")
_TAG_DISALLOWED_RE = re.compile(r"[^\w.\-]+", re.UNICODE)
_MULTI_HYPHEN_RE = re.compile(r"-+")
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


def extract_words(normalized_text: str) -> set[str]:
    """Split normalized text on non-word/whitespace boundaries into a word set."""
    if not normalized_text:
        return set()
    return {w for w in _NON_WORD_RE.sub(" ", normalized_text).split() if w}


def has_word_prefix(words: set[str], token: str) -> bool:
    """Return True if any word in `words` starts with `token` (matching FTS5 prefix semantics)."""
    return any(w.startswith(token) for w in words)


def normalize_tag(tag: str) -> str:
    """Normalize a tag to lowercase kebab-case preserving Unicode letters, digits, dots, and hyphens."""
    if not tag:
        return ""
    cleaned = tag.strip().replace("İ", "i").lower()
    cleaned = _TAG_SEP_RE.sub("-", cleaned)
    cleaned = _TAG_DISALLOWED_RE.sub("", cleaned)
    cleaned = _MULTI_HYPHEN_RE.sub("-", cleaned).strip("-")
    return cleaned


def normalize_tags(tags: list[str] | None) -> list[str]:
    """Normalize and deduplicate tags while preserving first-seen order."""
    if not tags:
        return []
    result: list[str] = []
    seen: set[str] = set()
    for raw in tags:
        norm = normalize_tag(str(raw))
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result
