"""Streamable HTTP MCP server with Bearer auth, /health, tools, resources, and prompts."""

from __future__ import annotations

import hmac
import json
from dataclasses import asdict
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent
from starlette.responses import JSONResponse

from .config import Settings
from .index import MemoryIndex
from .models import VALID_MEMORY_TYPES, MemoryType, Visibility
from .security import detect_secret, validate_memory_input
from .skills_extension import SkillsExtension
from .skills_loader import load_skills
from .vault import MarkdownVault
from .web_ui import EXPLORER_URI, build_memory_detail, load_explorer_html

SERVER_INSTRUCTIONS = """\
You are connected to the user's central Second Brain (Markdown + FTS5).
1. At the start of a project task, call `get_project_context(project)` or `recall(query, project)`.
2. Use `list_memories(project, memory_type)` to browse recent memories or all preferences.
3. Call `read_memory(memory_id)` to inspect full details of relevant hits.
4. Keep every note short and atomic (10-30 lines). Never dump raw logs, full source files, or chat transcripts.
5. Save important architectural decisions, non-obvious bugfixes, reusable patterns/specs/workflows (`pattern`), and user preferences with `remember(...)`.
   Use consistent lowercase English kebab-case `tags` alongside 5-8 bilingual `keywords` (in the user's language + English synonyms) so searches work seamlessly across languages.
6. Use `update_memory(memory_id, ...)` to refine/append/reclassify an existing note, and `supersede_memory(old_id, ...)` when a new decision replaces an older one (avoid duplicates).
7. Never store secrets, passwords, API keys, or tokens.
8. For full playbooks, read MCP resources under `skill://second-brain/<name>/SKILL.md`.\
"""


def _compact_dict(data: dict[str, Any]) -> dict[str, Any]:
    """Drop None and empty list fields to save context tokens without losing info."""
    return {k: v for k, v in data.items() if v is not None and v != []}


def create_mcp_server(settings: Settings) -> tuple[MCPServer, MemoryIndex]:
    """Build and configure the MCPServer instance and its backing MemoryIndex."""
    vault = MarkdownVault(settings.vault_dir)
    index = MemoryIndex(
        vault=vault,
        db_path=settings.db_path,
        min_score=settings.min_score,
        sync_cooldown_sec=1.5,
    )
    index.sync_vault()

    skills = load_skills(settings.skills_dir)
    skills_by_name = {s.name: s for s in skills}

    mcp = MCPServer(
        name="second-brain",
        instructions=SERVER_INSTRUCTIONS,
        version="0.2.0",
        extensions=[SkillsExtension(settings.skills_dir)],
    )

    @mcp.tool()
    def get_project_context(
        project: str,
        limit: int = 12,
        budget_chars: int = 6000,
    ) -> dict[str, Any]:
        """Load active decisions, patterns, project summary, and global preferences within a character budget."""
        items = index.get_project_context(project=project, limit=max(1, min(limit, 30)))
        budget = max(500, min(budget_chars, 32000))
        kept: list[dict[str, Any]] = []
        used = 0
        for item in items:
            compact = _compact_dict(asdict(item))
            item_len = len(json.dumps(compact, ensure_ascii=False))
            if kept and (used + item_len) > budget:
                break
            kept.append(compact)
            used += item_len

        result: dict[str, Any] = {
            "project": project,
            "count": len(kept),
            "memories": kept,
        }
        omitted = len(items) - len(kept)
        if omitted > 0:
            result["omitted"] = omitted
        return result

    @mcp.tool()
    def recall(
        query: str,
        project: str | None = None,
        memory_type: str | None = None,
        tags: list[str] | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Search memories using multilingual Unicode-normalized weighted BM25 and 1-hop graph links."""
        if memory_type and memory_type not in VALID_MEMORY_TYPES:
            return {"error": f"Invalid memory_type '{memory_type}'. Valid: {', '.join(VALID_MEMORY_TYPES)}"}
        results = index.recall(
            query=query,
            project=project,
            memory_type=memory_type,
            tags=tags,
            limit=max(1, min(limit, 20)),
        )
        return {
            "query": query,
            "project": project,
            "count": len(results),
            "results": [_compact_dict(asdict(r)) for r in results],
        }

    @mcp.tool()
    def read_memory(
        memory_id: str,
        max_chars: int = 8000,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Read the Markdown content and metadata of a specific memory (supports offset/max_chars for long notes)."""
        rec = index.read_memory(memory_id)
        if rec is None or rec.visibility == "private":
            return {"found": False, "memory_id": memory_id}

        start = max(0, offset)
        cap = max(200, min(max_chars, 100000))
        full_body = rec.body
        body_slice = full_body[start : start + cap]
        truncated = (start + cap) < len(full_body)

        mem_payload: dict[str, Any] = _compact_dict(
            {
                "id": rec.id,
                "title": rec.title,
                "type": rec.memory_type,
                "project": rec.project,
                "status": rec.status,
                "supersedes": rec.supersedes,
                "summary": rec.summary,
                "tags": rec.tags,
                "keywords": rec.keywords,
                "links": rec.links,
                "created_at": rec.created_at,
                "updated_at": rec.updated_at,
                "body": body_slice,
            }
        )
        if truncated:
            mem_payload["truncated"] = True
            mem_payload["next_offset"] = start + cap
            mem_payload["total_chars"] = len(full_body)
        return {"found": True, "memory": mem_payload}

    @mcp.tool()
    def remember(
        title: str,
        content: str,
        memory_type: str = "note",
        summary: str = "",
        project: str | None = None,
        tags: list[str] | None = None,
        keywords: list[str] | None = None,
        links: list[str] | None = None,
        visibility: str = "shared",
        allow_duplicate: bool = False,
    ) -> dict[str, Any]:
        """Save a new memory (decision, bugfix, pattern, preference, project, note) to Markdown & index."""
        size_err = validate_memory_input(
            title=title,
            content=content,
            summary=summary,
            tags=tags,
            keywords=keywords,
            links=links,
        )
        if size_err:
            return {"saved": False, "error": size_err}
        secret_kind = detect_secret(title, summary, content)
        if secret_kind:
            return {
                "saved": False,
                "error": f"Refused to save: detected potential {secret_kind}. Never store credentials.",
            }

        mtype: MemoryType = memory_type if memory_type in VALID_MEMORY_TYPES else "note"  # type: ignore[assignment]
        vis: Visibility = visibility if visibility in ("shared", "private") else "shared"  # type: ignore[assignment]

        if not allow_duplicate and vis != "private":
            dup = index.find_duplicate(title=title, project=project, memory_type=mtype)
            if dup is not None:
                return {
                    "saved": False,
                    "duplicate_of": dup.id,
                    "duplicate_title": dup.title,
                    "error": (
                        f"An active memory with the same title already exists ('{dup.id}'). "
                        "Use update_memory or supersede_memory instead, or pass allow_duplicate=True."
                    ),
                }

        rec = index.remember(
            title=title,
            content=content,
            memory_type=mtype,
            summary=summary,
            project=project,
            tags=tags,
            keywords=keywords,
            links=links,
            visibility=vis,
        )
        return {
            "saved": True,
            "id": rec.id,
            "type": rec.memory_type,
            "project": rec.project,
        }

    @mcp.tool()
    def list_memories(
        project: str | None = None,
        memory_type: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        """List recent active memories with optional project or memory_type filter."""
        if memory_type and memory_type not in VALID_MEMORY_TYPES:
            return {"error": f"Invalid memory_type '{memory_type}'. Valid: {', '.join(VALID_MEMORY_TYPES)}"}
        items = index.list_memories(
            project=project,
            memory_type=memory_type,
            limit=max(1, min(limit, 50)),
        )
        return {
            "project": project,
            "memory_type": memory_type,
            "count": len(items),
            "memories": [_compact_dict(asdict(item)) for item in items],
        }

    @mcp.tool()
    def update_memory(
        memory_id: str,
        title: str | None = None,
        content: str | None = None,
        append_content: str | None = None,
        summary: str | None = None,
        memory_type: str | None = None,
        project: str | None = None,
        tags: list[str] | None = None,
        keywords: list[str] | None = None,
        links: list[str] | None = None,
    ) -> dict[str, Any]:
        """Update an existing memory in-place (metadata, memory_type, project, body, or append_content)."""
        if memory_type is not None and memory_type not in VALID_MEMORY_TYPES:
            return {
                "updated": False,
                "error": f"Invalid memory_type '{memory_type}'. Valid: {', '.join(VALID_MEMORY_TYPES)}",
            }

        existing = index.read_memory(memory_id)
        if existing is None or existing.visibility == "private":
            return {"updated": False, "error": f"Memory not found: {memory_id}"}

        combined_body = (
            f"{existing.body}\n\n{append_content.strip()}".strip()
            if (content is None and append_content is not None and append_content.strip())
            else content
        )
        size_err = validate_memory_input(
            title=title,
            content=combined_body,
            summary=summary,
            tags=tags,
            keywords=keywords,
            links=links,
        )
        if size_err:
            return {"updated": False, "error": size_err}
        secret_kind = detect_secret(title, summary, content, append_content)
        if secret_kind:
            return {
                "updated": False,
                "error": f"Refused to update: detected potential {secret_kind}. Never store credentials.",
            }

        try:
            rec = index.update_memory(
                memory_id=memory_id,
                title=title,
                content=content,
                append_content=append_content,
                summary=summary,
                memory_type=memory_type,
                project=project,
                tags=tags,
                keywords=keywords,
                links=links,
            )
        except ValueError as exc:
            return {"updated": False, "error": str(exc)}
        return {
            "updated": True,
            "id": rec.id,
            "type": rec.memory_type,
            "project": rec.project,
            "updated_at": rec.updated_at,
        }

    @mcp.tool()
    def supersede_memory(
        old_id: str,
        title: str,
        content: str,
        summary: str = "",
        tags: list[str] | None = None,
        keywords: list[str] | None = None,
    ) -> dict[str, Any]:
        """Replace an outdated memory with a new one and mark the old memory as superseded."""
        existing = index.read_memory(old_id)
        if existing is None or existing.visibility == "private":
            return {"saved": False, "error": f"Memory not found: {old_id}"}

        size_err = validate_memory_input(
            title=title,
            content=content,
            summary=summary,
            tags=tags,
            keywords=keywords,
        )
        if size_err:
            return {"saved": False, "error": size_err}
        secret_kind = detect_secret(title, summary, content)
        if secret_kind:
            return {
                "saved": False,
                "error": f"Refused to save: detected potential {secret_kind}. Never store credentials.",
            }

        try:
            new_rec = index.supersede_memory(
                old_id=old_id,
                title=title,
                content=content,
                summary=summary,
                tags=tags,
                keywords=keywords,
            )
        except ValueError as exc:
            return {"saved": False, "error": str(exc)}
        return {
            "saved": True,
            "id": new_rec.id,
            "supersedes": old_id,
            "project": new_rec.project,
        }

    @mcp.tool()
    def forget_memory(memory_id: str, reason: str = "") -> dict[str, Any]:
        """Safely archive a memory so it no longer appears in recall or project context."""
        existing = index.read_memory(memory_id)
        if existing is None or existing.visibility == "private":
            return {"archived": False, "error": f"Memory not found: {memory_id}"}
        try:
            rec = index.forget_memory(memory_id=memory_id, reason=reason)
        except ValueError as exc:
            return {"archived": False, "error": str(exc)}
        return {"archived": True, "id": rec.id, "status": rec.status}

    @mcp.tool()
    def brain_health() -> dict[str, Any]:
        """Return read-only vault health metrics: counts, missing summaries, untagged notes, broken links, and largest files."""
        return index.brain_health()

    # MCP App UI (SEP-1865): resource + entrypoint tool + app-only data tools
    @mcp.resource(
        EXPLORER_URI,
        name="second-brain-explorer",
        title="Second Brain Explorer",
        description="Interactive graph and note explorer UI for Second Brain MCP",
        mime_type="text/html;profile=mcp-app",
        meta={"ui": {"prefersBorder": False}},
    )
    def read_explorer_ui() -> str:
        return load_explorer_html()

    pane_meta = {
        "ui": {"resourceUri": EXPLORER_URI},
        "com.google.antigravity/ui": {
            "entrypoints": [
                {"type": "aux_pane", "title": "Second Brain"},
                {"type": "global", "title": "Second Brain"},
            ]
        },
    }

    @mcp.tool(
        name="open_brain_ui",
        title="Open Second Brain Explorer",
        description="Open the interactive Second Brain graph and note explorer UI.",
        meta=pane_meta,
    )
    def open_brain_ui(
        project: str | None = None,
        memory_id: str | None = None,
        include_inactive: bool = False,
    ) -> CallToolResult:
        """Open the interactive Second Brain graph and note explorer UI."""
        graph = index.get_graph(project=project, include_inactive=include_inactive)
        detail = build_memory_detail(index, memory_id) if memory_id else None
        summary_text = (
            f"Opened Second Brain Explorer "
            f"({graph['counts']['nodes']} notes, {graph['counts']['edges']} links)."
        )
        return CallToolResult(
            content=[TextContent(type="text", text=summary_text)],
            structured_content={
                "graph": graph,
                "selected_id": detail["id"] if detail else None,
                "selected_memory": detail,
                "project": project,
                "include_inactive": include_inactive,
            },
        )

    @mcp.tool(
        name="app_get_graph",
        description="App-only tool: fetch the Second Brain graph and optional search matches.",
        meta={"ui": {"visibility": ["app"]}},
    )
    def app_get_graph(
        project: str | None = None,
        include_inactive: bool = False,
        query: str | None = None,
    ) -> dict[str, Any]:
        """App-only tool for Explorer UI graph refresh and search."""
        proj = (project or "").strip() or None
        payload = index.get_graph(project=proj, include_inactive=include_inactive)
        q = (query or "").strip()
        if q:
            hits = index.recall(
                query=q,
                project=proj,
                include_superseded=include_inactive,
                limit=50,
            )
            payload["matched_ids"] = [h.id for h in hits]
        return payload

    @mcp.tool(
        name="app_read_memory",
        description="App-only tool: read a non-private memory detail and 1-hop connections.",
        meta={"ui": {"visibility": ["app"]}},
    )
    def app_read_memory(memory_id: str) -> dict[str, Any]:
        """App-only tool for Explorer UI note detail inspection."""
        detail = build_memory_detail(index, memory_id)
        if detail is None:
            return {"error": f"Memory not found: {memory_id}"}
        return detail

    # Register bundled skills as MCP Resources (plus dynamic template for newly added skills)
    for skill in skills:

        def _make_skill_reader(skill_name: str):
            def _read_skill() -> str:
                for doc in load_skills(settings.skills_dir):
                    if doc.name == skill_name:
                        return doc.content
                return f"Skill '{skill_name}' not found."

            return _read_skill

        mcp.resource(
            skill.uri,
            name=f"skill-{skill.name}",
            description=skill.description,
            mime_type="text/markdown",
        )(_make_skill_reader(skill.name))

    @mcp.resource(
        "skill://second-brain/{skill_name}/SKILL.md",
        name="dynamic-skill",
        description="Read any skill document from the server skills/ directory",
        mime_type="text/markdown",
    )
    def read_dynamic_skill(skill_name: str) -> str:
        for doc in load_skills(settings.skills_dir):
            if doc.name == skill_name:
                return doc.content
        return f"Skill '{skill_name}' not found."

    @mcp.resource(
        "brain://memory/{memory_id}",
        name="brain-memory",
        description="Read a specific memory Markdown document by ID",
        mime_type="text/markdown",
    )
    def read_memory_resource(memory_id: str) -> str:
        rec = index.read_memory(memory_id)
        if rec is None or rec.visibility == "private":
            return f"Memory '{memory_id}' not found."
        return f"# {rec.title}\n\n{rec.body}"

    for prompt_name in ("memory-workflow", "session-distill"):
        if prompt_name in skills_by_name:
            skill_doc = skills_by_name[prompt_name]

            def _make_prompt(doc_content: str):
                def _prompt() -> str:
                    return doc_content

                return _prompt

            mcp.prompt(name=prompt_name, description=skill_doc.description)(
                _make_prompt(skill_doc.content)
            )

    return mcp, index


class BearerHealthASGI:
    """ASGI wrapper adding unauthenticated /health and Bearer token auth for /mcp."""

    def __init__(self, inner_app: Any, settings: Settings, index: MemoryIndex) -> None:
        self.inner_app = inner_app
        self.settings = settings
        self.index = index

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.inner_app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()

        if path == "/health" and method == "GET":
            st = self.index.stats()
            skills_count = len(load_skills(self.settings.skills_dir))
            resp = JSONResponse(
                {
                    "status": "ok",
                    "service": "second-brain-mcp",
                    "memories": st["active"],
                    "total_memories": st["total"],
                    "skills": skills_count,
                    "embedding_provider": self.settings.embedding_provider,
                }
            )
            await resp(scope, receive, send)
            return

        if self.settings.auth_token:
            headers = {k.lower(): v for k, v in scope.get("headers", [])}
            auth_raw = headers.get(b"authorization", b"").decode("latin-1").strip()
            expected = f"Bearer {self.settings.auth_token}"
            if not hmac.compare_digest(auth_raw, expected):
                resp = JSONResponse({"error": "Unauthorized"}, status_code=401)
                await resp(scope, receive, send)
                return

        await self.inner_app(scope, receive, send)


def create_asgi_app(settings: Settings) -> tuple[BearerHealthASGI, MCPServer, MemoryIndex]:
    """Create the full ASGI app ready for uvicorn or httpx.ASGITransport testing."""
    mcp, index = create_mcp_server(settings)
    is_loopback = settings.host in ("127.0.0.1", "localhost", "::1")
    if is_loopback:
        transport_sec = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*", "testserver", "testserver:*"],
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*", "http://[::1]:*"],
        )
    else:
        transport_sec = TransportSecuritySettings(enable_dns_rebinding_protection=False)

    inner = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        transport_security=transport_sec,
        host=settings.host,
    )
    app = BearerHealthASGI(inner_app=inner, settings=settings, index=index)
    return app, mcp, index
