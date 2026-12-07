---
name: memory-workflow
description: >-
  Standard operating workflow for using the central Second Brain MCP across
  Antigravity, VS Code, and OpenCode. Use at the start of project tasks, before
  architectural decisions, and after solving non-obvious bugs.
---

# Second Brain Memory Workflow

You have access to the user's central Second Brain via MCP (`second-brain`).
Follow these rules consistently so knowledge stays accurate across all IDEs and devices.

## 1. Before Starting Work
- If working inside a known project, call `get_project_context(project="<repo-or-project-name>")`.
- For specific questions or debugging, call `recall(query="...", project="...")`.
- Only call `read_memory(memory_id="...")` on results that look directly relevant.

## 2. When to Save Memories (`remember`)
Save concise, atomic memories (**ideal 10–30 lines**; never dump raw logs, full source files, or chat transcripts):
- **decision**: Architectural choices, library selections, trade-offs, and why alternatives were rejected.
- **bugfix**: Non-obvious root causes and fixes that could recur.
- **pattern**: Reusable code conventions, deployment steps, or project-specific idioms.
- **preference**: User workflow, language, tooling, or style preferences (`project=None`).
- **project**: High-level project overview and key entrypoints.

### Bilingual Keyword Rule (Critical)
Because search uses Turkish-normalized BM25 without heavy embeddings, **always provide 5-8 bilingual Turkish + English `keywords`** in `remember(...)`:
- Example: `keywords=["oturum kapatma", "logout", "jwt", "token iptal", "revocation", "redis", "session"]`

## 3. Updating & Archiving
- When a new decision replaces an older one, call `supersede_memory(old_id=..., ...)` instead of creating a duplicate.
- When a note is wrong or obsolete, call `forget_memory(memory_id=..., reason="...")`.

## 4. Security & Privacy
- **NEVER** store passwords, API keys, Bearer tokens, `.env` secrets, or private credentials.
- Use `visibility="private"` if the user explicitly asks to keep a note out of automatic shared recall.
