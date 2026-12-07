"""Input validation, size limits, and secret detection for Second Brain MCP."""

from __future__ import annotations

import re

MAX_TITLE_CHARS = 500
MAX_SUMMARY_CHARS = 1_000
MAX_CONTENT_BYTES = 100 * 1024  # 100 KB
MAX_LIST_ITEMS = 50

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Private key block",
        re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----"),
    ),
    (
        "GitHub token",
        re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b|\bgithub_pat_[A-Za-z0-9_]{30,}\b"),
    ),
    (
        "API key (sk-*)",
        re.compile(r"\bsk-(?:proj-|ant-|live-|test-)?[A-Za-z0-9_-]{24,}\b"),
    ),
    (
        "Google API key",
        re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ),
    (
        "AWS Access Key ID",
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    ),
    (
        "Slack token",
        re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
    ),
    (
        "Bearer token",
        re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{32,}\b"),
    ),
)


def detect_secret(*texts: str | None) -> str | None:
    """Return a human-readable secret category if any input looks like a credential."""
    for text in texts:
        if not text:
            continue
        for label, pattern in _SECRET_PATTERNS:
            if pattern.search(text):
                return label
    return None


def validate_memory_input(
    *,
    title: str | None = None,
    content: str | None = None,
    append_content: str | None = None,
    summary: str | None = None,
    tags: list[str] | None = None,
    keywords: list[str] | None = None,
    links: list[str] | None = None,
) -> str | None:
    """Validate field lengths and byte sizes. Returns an error message or None."""
    if title is not None and len(title) > MAX_TITLE_CHARS:
        return f"Title exceeds maximum length ({MAX_TITLE_CHARS} chars)."
    if summary is not None and len(summary) > MAX_SUMMARY_CHARS:
        return f"Summary exceeds maximum length ({MAX_SUMMARY_CHARS} chars)."
    if content is not None and len(content.encode("utf-8")) > MAX_CONTENT_BYTES:
        return f"Content exceeds maximum size ({MAX_CONTENT_BYTES // 1024} KB)."
    if append_content is not None and len(append_content.encode("utf-8")) > MAX_CONTENT_BYTES:
        return f"Appended content exceeds maximum size ({MAX_CONTENT_BYTES // 1024} KB)."
    for field_name, items in (("tags", tags), ("keywords", keywords), ("links", links)):
        if items is not None and len(items) > MAX_LIST_ITEMS:
            return f"Field '{field_name}' exceeds maximum count ({MAX_LIST_ITEMS} items)."
    return None
