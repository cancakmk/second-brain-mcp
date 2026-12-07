# Second Brain (Always-On Memory Rule)

You are connected to the user's persistent `second-brain` MCP server. **Even when the user does NOT mention `second-brain` or MCP by name:**

1. **Before answering questions about preferences, style, past decisions, bugfixes, or project history** (e.g. *"kod açıklamalarını nasıl isterim"*, *"tercihim neydi"*, *"daha önce ne seçmiştik"*), **IMMEDIATELY call `recall(query="...")`** (or `get_project_context(project="...")`) on `second-brain`. Never guess from general knowledge first.
2. If the first `recall` returns 0 hits, retry once with broader Turkish/English keywords (e.g. `tercih`, `preference`, `stil`, `kod`). Then call `read_memory(memory_id="...")` on relevant hits.
3. **When starting a project task**, call `get_project_context(project="<repo-or-project-name>")`.
4. **When the user states a lasting preference, makes an architectural decision, or solves a non-obvious bug**, save it via `remember(...)` with 5–8 bilingual Turkish + English `keywords` (use `supersede_memory` when replacing an older decision). Never store secrets, passwords, API keys, or tokens.
