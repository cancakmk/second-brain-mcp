# Contributing to Second Brain MCP

Thank you for your interest in contributing! Second Brain MCP is designed to stay **lean, fast, local-first, and cross-IDE**.

## Local Development Setup

```bash
git clone https://github.com/cancakmk/second-brain-mcp.git
cd second-brain-mcp
uv sync --extra dev
```

## Running Tests & Verification

Before opening a pull request, ensure both the full test suite and the isolated `stdio` smoke test pass:

```bash
uv run pytest -v
uv run brain doctor --smoke
```

## Guidelines

- **Keep it lightweight:** Avoid heavy external databases or mandatory cloud API dependencies in the core package.
- **Markdown is the source of truth:** Any storage change must keep `vault/**/*.md` human-readable and Obsidian-compatible, with `data/brain.db` strictly derived and rebuildable.
- **Turkish + English search quality:** Preserve Turkish character folding (`İ/ı/ş/ğ/ç/ö/ü`) and bilingual keyword recall behavior.
- **Security first:** Never weaken secret scanning, `private` memory isolation, input caps, or fail-closed HTTP auth.
- **Tests required:** Include focused `pytest` coverage for new features or bugfixes.
