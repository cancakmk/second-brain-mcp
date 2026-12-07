"""SEP-2640 (io.modelcontextprotocol/skills) extension for Skills over MCP."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from mcp.server.context import ServerRequestContext
from mcp.server.extension import Extension, MethodBinding
from mcp.shared.exceptions import MCPError
from mcp_types import INVALID_PARAMS, RequestParams, Result
from pydantic import BaseModel

from .models import SkillDocument
from .skills_loader import load_skills


class SkillsListParams(RequestParams):
    """Parameters for SEP-2640 `skills/list`."""

    cursor: str | None = None


class SkillsGetParams(RequestParams):
    """Parameters for SEP-2640 `skills/get`."""

    uri: str


class SkillResourceEntry(BaseModel):
    """Cryptographic manifest entry for a file belonging to a skill."""

    uri: str
    digest: str
    size: int


class SkillEntry(BaseModel):
    """SEP-2640 Skill object returned by `skills/list` and `skills/get`."""

    uri: str
    frontmatter: dict[str, Any]
    resources: list[SkillResourceEntry]


class SkillsListResult(Result):
    """Response payload for SEP-2640 `skills/list`."""

    resultType: str = "complete"
    skills: list[SkillEntry]
    ttlMs: int = 300000
    cacheScope: str = "public"


class SkillsGetResult(Result):
    """Response payload for SEP-2640 `skills/get`."""

    skill: SkillEntry
    ttlMs: int = 300000
    cacheScope: str = "public"


def _to_entry(doc: SkillDocument) -> SkillEntry:
    fm: dict[str, Any] = dict(doc.frontmatter) if doc.frontmatter else {
        "name": doc.name,
        "description": doc.description,
    }
    return SkillEntry(
        uri=doc.uri,
        frontmatter=fm,
        resources=[
            SkillResourceEntry(
                uri=doc.uri,
                digest=doc.digest,
                size=doc.size,
            )
        ],
    )


class SkillsExtension(Extension):
    """Publishes bundled skills over the SEP-2640 `io.modelcontextprotocol/skills` extension."""

    identifier = "io.modelcontextprotocol/skills"

    def __init__(self, skills_dir: Path) -> None:
        self._skills_dir = skills_dir

    def _load_entries(self) -> list[SkillEntry]:
        return [_to_entry(doc) for doc in load_skills(self._skills_dir)]

    def methods(self) -> Sequence[MethodBinding]:
        return (
            MethodBinding(
                method="skills/list",
                params_type=SkillsListParams,
                handler=self._handle_list,
            ),
            MethodBinding(
                method="skills/get",
                params_type=SkillsGetParams,
                handler=self._handle_get,
            ),
        )

    async def _handle_list(
        self,
        ctx: ServerRequestContext[Any, Any],
        params: SkillsListParams,
    ) -> SkillsListResult:
        del ctx, params
        return SkillsListResult(skills=self._load_entries())

    async def _handle_get(
        self,
        ctx: ServerRequestContext[Any, Any],
        params: SkillsGetParams,
    ) -> SkillsGetResult:
        del ctx
        by_uri = {entry.uri: entry for entry in self._load_entries()}
        entry = by_uri.get(params.uri)
        if entry is None:
            raise MCPError(code=INVALID_PARAMS, message=f"Unknown skill URI: {params.uri}")
        return SkillsGetResult(skill=entry)
