---
name: second-brain
description: >-
  Connects to the user's central Second Brain MCP server for persistent project
  context, architectural decisions, bugfixes, and preferences across all IDEs.
  Always invoke this when the user asks about their preferences, past decisions,
  notes, or mentions @second-brain.
---

# Central Second Brain (Mandatory MCP Tool Usage)

You are connected to the `second-brain` MCP server. **NEVER** guess or give generic advice when this skill is triggered — **ALWAYS call the `second-brain` MCP tools BEFORE answering**:

1. **Recalling preferences, decisions, or notes:**
   - When the user asks anything like *"X'i nasıl isterim?"*, *"tercihim neydi?"*, *"daha önce ne karar vermiştik?"*, or invokes `@second-brain <question>`, **immediately call `recall(query="<keywords>")`** (e.g. `recall(query="kod aciklamalari")`).
   - If the first query returns 0 results, retry with broader or English/Turkish synonyms (e.g. `tercih`, `preference`, `stil`).
   - Call `read_memory(memory_id="...")` on relevant hits and answer directly from the retrieved memory.
2. **Starting work in a project:**
   - Call `get_project_context(project="<project-name>")` or `recall(query="...", project="<project-name>")`.
3. **Saving new memories:**
   - When asked to save/remember a decision, bugfix, pattern, or preference, immediately call `remember(...)` with 5-8 bilingual Turkish + English `keywords`.
4. **Updating & Privacy:**
   - Use `supersede_memory(old_id, ...)` when replacing an older decision.
   - Never store secrets, passwords, API keys, or tokens.
