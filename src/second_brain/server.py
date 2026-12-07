"""Streamable HTTP MCP server with Bearer auth, /health, tools, resources, and prompts."""

from __future__ import annotations

import hmac
import json
from dataclasses import asdict
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse

from .config import Settings
from .index import MemoryIndex
from .models import VALID_MEMORY_TYPES, MemoryType, Visibility
from .security import detect_secret, validate_memory_input
from .skills_extension import SkillsExtension
from .skills_loader import load_skills
from .vault import MarkdownVault

SERVER_INSTRUCTIONS = """\
You are connected to the user's central Second Brain (Markdown + FTS5).
1. At the start of a project task, call `get_project_context(project)` or `recall(query, project)`.
2. Use `list_memories(project, memory_type)` to browse recent memories or all preferences.
3. Call `read_memory(memory_id)` to inspect full details of relevant hits.
4. Save important architectural decisions, non-obvious bugfixes, reusable patterns, and user preferences with `remember(...)`.
   Always include 5-8 bilingual Turkish + English `keywords` so searches work across both languages.
5. Use `update_memory(memory_id, ...)` to refine/append to an existing note, and `supersede_memory(old_id, ...)` when a new decision replaces an older one.
6. Never store secrets, passwords, API keys, or tokens.
7. For full playbooks, read MCP resources under `skill://second-brain/<name>/SKILL.md`.\
"""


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
        version="0.1.0",
        extensions=[SkillsExtension(skills)],
    )

    @mcp.tool()
    def get_project_context(project: str, limit: int = 12) -> dict[str, Any]:
        """Load active decisions, patterns, project summary, and global preferences for a project."""
        items = index.get_project_context(project=project, limit=max(1, min(limit, 30)))
        return {
            "project": project,
            "count": len(items),
            "memories": [asdict(item) for item in items],
        }

    @mcp.tool()
    def recall(
        query: str,
        project: str | None = None,
        memory_type: str | None = None,
        tags: list[str] | None = None,
        limit: int = 5,
    ) -> dict[str, Any]:
        """Search memories using Turkish-normalized weighted BM25 and 1-hop graph links."""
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
            "results": [asdict(r) for r in results],
        }

    @mcp.tool()
    def read_memory(memory_id: str) -> dict[str, Any]:
        """Read the full Markdown content and metadata of a specific memory by ID."""
        rec = index.read_memory(memory_id)
        if rec is None or rec.visibility == "private":
            return {"found": False, "memory_id": memory_id}
        return {
            "found": True,
            "memory": {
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
                "body": rec.body,
            },
        }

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
            "memories": [asdict(item) for item in items],
        }

    @mcp.tool()
    def update_memory(
        memory_id: str,
        title: str | None = None,
        content: str | None = None,
        append_content: str | None = None,
        summary: str | None = None,
        tags: list[str] | None = None,
        keywords: list[str] | None = None,
        links: list[str] | None = None,
    ) -> dict[str, Any]:
        """Update an existing memory in-place (metadata, body, or append_content)."""
        existing = index.read_memory(memory_id)
        if existing is None or existing.visibility == "private":
            return {"updated": False, "error": f"Memory not found: {memory_id}"}

        size_err = validate_memory_input(
            title=title,
            content=content,
            append_content=append_content,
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
                tags=tags,
                keywords=keywords,
                links=links,
            )
        except ValueError as exc:
            return {"updated": False, "error": str(exc)}
        return {
            "updated": True,
            "id": rec.id,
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

    # Register bundled skills as MCP Resources (works in Antigravity, VS Code, OpenCode)
    for skill in skills:

        def _make_skill_reader(doc_content: str):
            def _read_skill() -> str:
                return doc_content

            return _read_skill

        mcp.resource(
            skill.uri,
            name=f"skill-{skill.name}",
            description=skill.description,
            mime_type="text/markdown",
        )(_make_skill_reader(skill.content))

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
