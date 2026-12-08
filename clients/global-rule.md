# Second Brain (Always-On Memory Rule)

You are connected to the user's persistent `second-brain` MCP server. **Even when the user does NOT mention `second-brain` or MCP by name:**

1. **Before answering questions about preferences, style, past decisions, bugfixes, or project history** (e.g. *"how do I prefer X?"*, *"what did we decide?"*, or the equivalent in the user's language), **IMMEDIATELY call `recall(query="...")`** (or `list_memories(...)` / `get_project_context(project="...")`). Never guess from general knowledge first.
2. If the first `recall` returns 0 hits, retry once with broader keywords or synonyms (including English + the user's language, e.g. `preference`, `style`, `decision`). Call `read_memory(memory_id="...")` on relevant hits.
3. **When starting a project task**, call `get_project_context(project="<repo-or-project-name>")`.
4. **When saving lasting preferences, architectural decisions, patterns, or non-obvious bugfixes**, keep notes short and atomic (10–30 lines; no raw logs or full files) with 5–8 multilingual `keywords` (English + the user's language if non-English). Use `update_memory` to refine existing notes and `supersede_memory` when replacing an older decision. Never store secrets, passwords, API keys, or tokens.
