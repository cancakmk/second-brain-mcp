import json
from pathlib import Path

import httpx
import pytest
from starlette.testclient import TestClient

from second_brain.config import Settings
from second_brain.server import create_asgi_app


def _make_settings(tmp_path: Path) -> Settings:
    skills_dir = tmp_path / "skills"
    (skills_dir / "memory-workflow").mkdir(parents=True)
    (skills_dir / "memory-workflow" / "SKILL.md").write_text(
        "---\nname: memory-workflow\ndescription: Test workflow\n---\n\n# Workflow\nUse recall first.\n",
        encoding="utf-8",
    )
    return Settings(
        vault_dir=tmp_path / "vault",
        db_path=tmp_path / "data" / "brain.db",
        skills_dir=skills_dir,
        host="127.0.0.1",
        port=8765,
        auth_token="super-secret-token",
        min_score=0.10,
    )


def _parse_mcp_response(resp: httpx.Response) -> dict:
    ctype = resp.headers.get("content-type", "")
    if "application/json" in ctype:
        return resp.json()
    for line in resp.text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload:
                return json.loads(payload)
    raise AssertionError(f"Could not parse MCP response: {resp.status_code} {resp.text}")


def test_health_and_bearer_auth_and_mcp_roundtrip(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app, mcp, _ = create_asgi_app(settings)
    assert "io.modelcontextprotocol/skills" in mcp._lowlevel_server.extensions
    assert "io.modelcontextprotocol/skills" in (mcp._lowlevel_server.get_capabilities().extensions or {})

    with TestClient(app) as client:
        # 1. /health is public
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok"
        assert health.json()["skills"] == 1

        # 2. /mcp rejects missing or invalid Bearer token
        unauth = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        assert unauth.status_code == 401
        bad_auth = client.post(
            "/mcp",
            headers={"Authorization": "Bearer wrong"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert bad_auth.status_code == 401

        # 3. Full MCP initialize -> tools/list -> resources/list -> remember -> recall -> read_memory
        headers = {
            "Authorization": "Bearer super-secret-token",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        init_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2026-07-28",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest", "version": "1.0"},
                },
            },
        )
        assert init_resp.status_code == 200
        session_id = init_resp.headers.get("mcp-session-id")
        if session_id:
            headers["mcp-session-id"] = session_id

        client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )

        tools_resp = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        )
        assert tools_resp.status_code == 200
        tool_names = {t["name"] for t in _parse_mcp_response(tools_resp)["result"]["tools"]}
        assert {
            "get_project_context",
            "recall",
            "read_memory",
            "remember",
            "list_memories",
            "update_memory",
            "supersede_memory",
            "forget_memory",
            "brain_health",
        }.issubset(tool_names)

        res_resp = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 3, "method": "resources/list"},
        )
        assert res_resp.status_code == 200
        res_uris = {r["uri"] for r in _parse_mcp_response(res_resp)["result"]["resources"]}
        assert "skill://second-brain/memory-workflow/SKILL.md" in res_uris

        # SEP-2640: skills/list, skills/get, error -32602 on unknown URI, and resources/read
        skills_list_resp = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 30, "method": "skills/list", "params": {}},
        )
        assert skills_list_resp.status_code == 200
        skills_list_result = _parse_mcp_response(skills_list_resp)["result"]
        assert skills_list_result["resultType"] == "complete"
        assert len(skills_list_result["skills"]) == 1
        skill_entry = skills_list_result["skills"][0]
        assert skill_entry["uri"] == "skill://second-brain/memory-workflow/SKILL.md"
        assert skill_entry["frontmatter"]["name"] == "memory-workflow"
        assert skill_entry["resources"][0]["digest"].startswith("sha256:")
        assert skill_entry["resources"][0]["size"] > 0

        skills_get_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 31,
                "method": "skills/get",
                "params": {"uri": "skill://second-brain/memory-workflow/SKILL.md"},
            },
        )
        assert skills_get_resp.status_code == 200
        assert _parse_mcp_response(skills_get_resp)["result"]["skill"]["frontmatter"]["name"] == "memory-workflow"

        skills_bad_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 32,
                "method": "skills/get",
                "params": {"uri": "skill://second-brain/does-not-exist/SKILL.md"},
            },
        )
        assert skills_bad_resp.status_code == 200
        assert _parse_mcp_response(skills_bad_resp)["error"]["code"] == -32602

        read_skill_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 33,
                "method": "resources/read",
                "params": {"uri": "skill://second-brain/memory-workflow/SKILL.md"},
            },
        )
        assert read_skill_resp.status_code == 200
        assert "Use recall first." in _parse_mcp_response(read_skill_resp)["result"]["contents"][0]["text"]

        rem_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "remember",
                    "arguments": {
                        "title": "PostgreSQL connection pool limit",
                        "content": "Set max_connections to 20 per worker.",
                        "memory_type": "decision",
                        "project": "api",
                        "keywords": ["veritabani", "baglanti", "postgres", "pool"],
                    },
                },
            },
        )
        assert rem_resp.status_code == 200
        rem_payload = _parse_mcp_response(rem_resp)["result"]
        assert rem_payload["isError"] is False

        rec_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "recall",
                    "arguments": {"query": "veritabani baglanti", "project": "api"},
                },
            },
        )
        assert rec_resp.status_code == 200
        rec_data = json.loads(_parse_mcp_response(rec_resp)["result"]["content"][0]["text"])
        assert rec_data["count"] == 1
        mem_id = rec_data["results"][0]["id"]

        read_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "read_memory",
                    "arguments": {"memory_id": mem_id},
                },
            },
        )
        assert read_resp.status_code == 200
        read_data = json.loads(_parse_mcp_response(read_resp)["result"]["content"][0]["text"])
        assert read_data["found"] is True
        assert "max_connections to 20" in read_data["memory"]["body"]

        # Live skills/ reload: add a new skill after startup and verify skills/list + skills/get + resources/read
        new_skill_dir = settings.skills_dir / "deploy-check"
        new_skill_dir.mkdir(parents=True)
        (new_skill_dir / "SKILL.md").write_text(
            "---\nname: deploy-check\ndescription: Pre-deploy checklist\n---\n\n# Deploy\nRun tests first.\n",
            encoding="utf-8",
        )
        live_list = client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "id": 40, "method": "skills/list", "params": {}},
        )
        assert live_list.status_code == 200
        live_uris = {s["uri"] for s in _parse_mcp_response(live_list)["result"]["skills"]}
        assert "skill://second-brain/deploy-check/SKILL.md" in live_uris

        live_read = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 41,
                "method": "resources/read",
                "params": {"uri": "skill://second-brain/deploy-check/SKILL.md"},
            },
        )
        assert live_read.status_code == 200
        assert "Run tests first." in _parse_mcp_response(live_read)["result"]["contents"][0]["text"]

        # read_memory max_chars + offset lossless pagination
        long_text = ("Line of detail. " * 40).strip()
        long_rem = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 42,
                "method": "tools/call",
                "params": {
                    "name": "remember",
                    "arguments": {
                        "title": "Long migration guide",
                        "content": long_text,
                        "project": "bigproj",
                    },
                },
            },
        )
        long_id = json.loads(_parse_mcp_response(long_rem)["result"]["content"][0]["text"])["id"]
        part1 = json.loads(
            _parse_mcp_response(
                client.post(
                    "/mcp",
                    headers=headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 43,
                        "method": "tools/call",
                        "params": {
                            "name": "read_memory",
                            "arguments": {"memory_id": long_id, "max_chars": 250, "offset": 0},
                        },
                    },
                )
            )["result"]["content"][0]["text"]
        )["memory"]
        assert part1["truncated"] is True
        assert part1["next_offset"] == 250

        part2 = json.loads(
            _parse_mcp_response(
                client.post(
                    "/mcp",
                    headers=headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 44,
                        "method": "tools/call",
                        "params": {
                            "name": "read_memory",
                            "arguments": {"memory_id": long_id, "max_chars": 1000, "offset": 250},
                        },
                    },
                )
            )["result"]["content"][0]["text"]
        )["memory"]
        assert "truncated" not in part2
        assert part1["body"] + part2["body"] == long_text

        # get_project_context budget_chars cap
        for i in range(5):
            client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": 50 + i,
                    "method": "tools/call",
                    "params": {
                        "name": "remember",
                        "arguments": {
                            "title": f"Bigproj decision {i}",
                            "summary": "S" * 180,
                            "content": f"Details for decision {i}.",
                            "memory_type": "decision",
                            "project": "bigproj",
                        },
                    },
                },
            )
        ctx_res = json.loads(
            _parse_mcp_response(
                client.post(
                    "/mcp",
                    headers=headers,
                    json={
                        "jsonrpc": "2.0",
                        "id": 60,
                        "method": "tools/call",
                        "params": {
                            "name": "get_project_context",
                            "arguments": {"project": "bigproj", "budget_chars": 600},
                        },
                    },
                )
            )["result"]["content"][0]["text"]
        )
        assert ctx_res["count"] >= 1
        assert ctx_res["omitted"] >= 1
        assert "tags" not in ctx_res["memories"][0]


def test_mcp_project_context_preferences_update_reclassify_and_brain_health(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app, _, _ = create_asgi_app(settings)

    with TestClient(app) as client:
        headers = {
            "Authorization": "Bearer super-secret-token",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        }
        init_resp = client.post(
            "/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2026-07-28",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest-mcp-2", "version": "1.0"},
                },
            },
        )
        assert init_resp.status_code == 200
        sid = init_resp.headers.get("mcp-session-id")
        if sid:
            headers["mcp-session-id"] = sid
        client.post(
            "/mcp",
            headers=headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )

        def call_tool(req_id: int, name: str, arguments: dict) -> dict:
            resp = client.post(
                "/mcp",
                headers=headers,
                json={
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                },
            )
            assert resp.status_code == 200
            return json.loads(_parse_mcp_response(resp)["result"]["content"][0]["text"])

        # 1. Global preferences must survive default get_project_context even with 12 large project notes
        pref = call_tool(
            10,
            "remember",
            {
                "title": "Global coding style",
                "content": "Always keep functions focused and tested.",
                "summary": "Keep functions focused and tested.",
                "memory_type": "preference",
                "tags": ["Code_Style"],
            },
        )
        assert pref["saved"] is True

        for i in range(12):
            r = call_tool(
                20 + i,
                "remember",
                {
                    "title": f"Heavy roadmap note {i}",
                    "content": f"Detailed roadmap notes for milestone {i}.",
                    "summary": f"Summary {i}: " + ("X" * 500),
                    "memory_type": "note",
                    "project": "mega",
                    "tags": ["Roadmap Note"],
                },
            )
            assert r["saved"] is True

        ctx = call_tool(40, "get_project_context", {"project": "mega"})
        ctx_ids = [m["id"] for m in ctx["memories"]]
        assert pref["id"] in ctx_ids

        # 2. update_memory supports memory_type & project changes, clearing project, and rejects invalid type
        note = call_tool(
            50,
            "remember",
            {
                "title": "Reusable API checklist",
                "content": "Validate schemas on every boundary.",
                "memory_type": "note",
                "project": "mega",
                "tags": ["API_Checklist"],
            },
        )
        bad_upd = call_tool(
            51,
            "update_memory",
            {"memory_id": note["id"], "memory_type": "not-a-type"},
        )
        assert bad_upd["updated"] is False
        assert "Invalid memory_type" in bad_upd["error"]

        good_upd = call_tool(
            52,
            "update_memory",
            {"memory_id": note["id"], "memory_type": "pattern", "project": "shared-core"},
        )
        assert good_upd["updated"] is True
        assert good_upd["type"] == "pattern"
        assert good_upd["project"] == "shared-core"

        cleared_upd = call_tool(
            53,
            "update_memory",
            {"memory_id": note["id"], "project": ""},
        )
        assert cleared_upd["updated"] is True
        assert cleared_upd["project"] is None

        # 3. brain_health MCP tool returns expected health fields
        health = call_tool(60, "brain_health", {})
        assert health["counts_by_status"]["active"] == 14
        assert health["counts_by_type"]["preference"] == 1
        assert health["counts_by_type"]["pattern"] == 1
        assert health["counts_by_type"]["note"] == 12
        assert health["counts_by_project"]["global"] == 2
        assert health["counts_by_project"]["mega"] == 12
        assert health["missing_summary_ids"] == []
        assert health["untagged_ids"] == []
        assert health["broken_links"] == []
        assert health["total_bytes"] > 0
        assert len(health["largest_files"]) == 5
