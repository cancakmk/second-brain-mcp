from pathlib import Path

from mcp.types import CallToolResult
from starlette.testclient import TestClient

from second_brain.config import Settings
from second_brain.index import MemoryIndex
from second_brain.server import create_mcp_server
from second_brain.vault import MarkdownVault
from second_brain.web_ui import EXPLORER_URI, create_ui_app


def _make_settings(tmp_path: Path) -> Settings:
    skills_dir = tmp_path / "skills"
    (skills_dir / "memory-workflow").mkdir(parents=True)
    (skills_dir / "memory-workflow" / "SKILL.md").write_text(
        "---\nname: memory-workflow\ndescription: Workflow\n---\n\n# Workflow\n",
        encoding="utf-8",
    )
    return Settings(
        vault_dir=tmp_path / "vault",
        db_path=tmp_path / "data" / "brain.db",
        skills_dir=skills_dir,
        min_score=0.10,
    )


def test_get_graph_includes_links_supersedes_and_excludes_private(tmp_path: Path):
    vault = MarkdownVault(tmp_path / "vault")
    idx = MemoryIndex(vault=vault, db_path=tmp_path / "data" / "brain.db", min_score=0.10)

    old = idx.remember(
        title="Use SQLite Queue",
        content="Old queue choice.",
        memory_type="decision",
        project="api",
        keywords=["queue", "sqlite"],
    )
    new = idx.supersede_memory(
        old_id=old.id,
        title="Use Redis Streams",
        content="Switched to Redis Streams.",
        keywords=["queue", "redis"],
    )
    pattern = idx.remember(
        title="Redis Retry Pattern",
        content="See [[%s]] for queue setup." % new.id,
        memory_type="pattern",
        project="api",
        links=[new.id],
        keywords=["redis", "retry"],
    )
    idx.remember(
        title="Private Key Note",
        content="Should never show up.",
        memory_type="note",
        visibility="private",
        keywords=["private"],
    )

    active_graph = idx.get_graph(project="api", include_inactive=False)
    active_ids = {n["id"] for n in active_graph["nodes"]}
    assert new.id in active_ids
    assert pattern.id in active_ids
    assert old.id not in active_ids
    assert all(n["title"] != "Private Key Note" for n in active_graph["nodes"])
    assert any(
        e["source"] == pattern.id and e["target"] == new.id and e["kind"] == "link"
        for e in active_graph["edges"]
    )

    full_graph = idx.get_graph(project="api", include_inactive=True)
    full_ids = {n["id"] for n in full_graph["nodes"]}
    assert old.id in full_ids
    assert any(
        e["source"] == new.id and e["target"] == old.id and e["kind"] == "supersedes"
        for e in full_graph["edges"]
    )


def test_mcp_app_ui_resource_and_tools(tmp_path: Path):
    settings = _make_settings(tmp_path)
    mcp, idx = create_mcp_server(settings)

    note = idx.remember(
        title="Auth Token Policy",
        content="Use short-lived JWTs.",
        memory_type="decision",
        project="auth",
        keywords=["jwt", "auth"],
    )
    priv = idx.remember(
        title="Private Diary",
        content="Hidden note.",
        memory_type="note",
        visibility="private",
        keywords=["diary"],
    )

    # Verify ui:// resource registration & MIME type
    res_obj = mcp._resource_manager._resources.get(EXPLORER_URI)
    assert res_obj is not None
    assert res_obj.mime_type == "text/html;profile=mcp-app"
    html = res_obj.fn()
    assert "<!doctype html>" in html.lower()
    assert "Second Brain Explorer" in html

    # Verify open_brain_ui tool metadata & empty {} launch
    open_tool = mcp._tool_manager.get_tool("open_brain_ui")
    assert open_tool is not None
    assert open_tool.meta["ui"]["resourceUri"] == EXPLORER_URI
    entrypoints = open_tool.meta["com.google.antigravity/ui"]["entrypoints"]
    assert {ep["type"] for ep in entrypoints} == {"aux_pane", "global"}

    call_res = open_tool.fn()
    assert isinstance(call_res, CallToolResult)
    assert call_res.structured_content is not None
    assert call_res.structured_content["graph"]["counts"]["nodes"] == 1

    # Verify app-only tools visibility & privacy isolation
    app_graph_tool = mcp._tool_manager.get_tool("app_get_graph")
    app_read_tool = mcp._tool_manager.get_tool("app_read_memory")
    assert app_graph_tool is not None and app_graph_tool.meta == {"ui": {"visibility": ["app"]}}
    assert app_read_tool is not None and app_read_tool.meta == {"ui": {"visibility": ["app"]}}

    graph_data = app_graph_tool.fn(query="jwt")
    assert note.id in graph_data["matched_ids"]

    detail = app_read_tool.fn(memory_id=note.id)
    assert detail["title"] == "Auth Token Policy"
    assert "file_path" not in detail

    priv_detail = app_read_tool.fn(memory_id=priv.id)
    assert "error" in priv_detail


def test_standalone_web_ui_endpoints(tmp_path: Path):
    vault = MarkdownVault(tmp_path / "vault")
    idx = MemoryIndex(vault=vault, db_path=tmp_path / "data" / "brain.db", min_score=0.10)

    a = idx.remember(
        title="Cache Architecture",
        content="Use Redis for hot reads.",
        memory_type="decision",
        project="core",
        keywords=["cache", "redis"],
    )
    b = idx.remember(
        title="Cache Invalidation",
        content=f"Related to [[{a.id}]].",
        memory_type="pattern",
        project="core",
        links=[a.id],
        keywords=["cache", "invalidation"],
    )
    priv = idx.remember(
        title="Private Salary Note",
        content="Confidential.",
        memory_type="note",
        visibility="private",
        keywords=["salary"],
    )

    client = TestClient(create_ui_app(idx))

    home = client.get("/")
    assert home.status_code == 200
    assert "text/html" in home.headers["content-type"]
    assert "Second Brain Explorer" in home.text

    graph = client.get("/api/graph", params={"project": "core", "query": "redis"})
    assert graph.status_code == 200
    gdata = graph.json()
    assert gdata["counts"]["nodes"] == 2
    assert a.id in gdata["matched_ids"]

    detail = client.get(f"/api/memory/{b.id}")
    assert detail.status_code == 200
    ddata = detail.json()
    assert "file_path" not in ddata
    assert any(r["id"] == a.id for r in ddata["related"])

    assert client.get(f"/api/memory/{priv.id}").status_code == 404
    assert client.get("/api/memory/does-not-exist").status_code == 404
