import json
from pathlib import Path

from starlette.testclient import TestClient

from second_brain import cli
from second_brain.config import Settings
from second_brain.security import MAX_CONTENT_BYTES, MAX_TITLE_CHARS
from second_brain.server import create_asgi_app


def _make_settings(tmp_path: Path, host: str = "127.0.0.1") -> Settings:
    skills_dir = tmp_path / "skills"
    skills_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        vault_dir=tmp_path / "vault",
        db_path=tmp_path / "data" / "brain.db",
        skills_dir=skills_dir,
        host=host,
        port=8765,
        auth_token="test-token",
        min_score=0.10,
    )


def _parse_mcp(resp) -> dict:
    ctype = resp.headers.get("content-type", "")
    if "application/json" in ctype:
        return resp.json()
    for line in resp.text.splitlines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload:
                return json.loads(payload)
    raise AssertionError(f"Unparseable MCP response: {resp.status_code} {resp.text}")


def _init_session(client: TestClient) -> dict[str, str]:
    headers = {
        "Authorization": "Bearer test-token",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }
    resp = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2026-07-28",
                "capabilities": {},
                "clientInfo": {"name": "pytest-sec", "version": "1.0"},
            },
        },
    )
    assert resp.status_code == 200
    sid = resp.headers.get("mcp-session-id")
    if sid:
        headers["mcp-session-id"] = sid
    client.post("/mcp", headers=headers, json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    return headers


def _call_tool(client: TestClient, headers: dict[str, str], req_id: int, name: str, args: dict) -> dict:
    resp = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        },
    )
    assert resp.status_code == 200
    payload = _parse_mcp(resp)["result"]
    return json.loads(payload["content"][0]["text"])


def test_secret_detection_blocks_remember_update_and_supersede(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app, _, _ = create_asgi_app(settings)

    secrets = [
        "ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890",
        "AIzaSyDaGmWKa4JsXZ-HjGw7ISLn_3namBGt688",
        "sk-proj-abcdefghijklmnopqrstuvwxyz123456",
        "-----BEGIN PRIVATE KEY-----\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC\n-----END PRIVATE KEY-----",
    ]

    with TestClient(app) as client:
        headers = _init_session(client)
        for idx, secret in enumerate(secrets, start=10):
            res = _call_tool(
                client,
                headers,
                idx,
                "remember",
                {"title": "Creds note", "content": f"token={secret}"},
            )
            assert res["saved"] is False
            assert secret not in res["error"]

        # Create clean note, then ensure update_memory & supersede_memory also block secrets
        ok = _call_tool(
            client,
            headers,
            20,
            "remember",
            {"title": "Clean architecture note", "content": "Use WAL mode."},
        )
        assert ok["saved"] is True
        assert "file_path" not in ok
        mem_id = ok["id"]

        upd = _call_tool(
            client,
            headers,
            21,
            "update_memory",
            {"memory_id": mem_id, "append_content": f"leaked {secrets[0]}"},
        )
        assert upd["updated"] is False
        assert secrets[0] not in upd["error"]

        sup = _call_tool(
            client,
            headers,
            22,
            "supersede_memory",
            {"old_id": mem_id, "title": "New", "content": f"leaked {secrets[1]}"},
        )
        assert sup["saved"] is False
        assert secrets[1] not in sup["error"]


def test_private_memory_write_and_read_isolation_and_no_file_path(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app, _, _ = create_asgi_app(settings)

    with TestClient(app) as client:
        headers = _init_session(client)
        priv = _call_tool(
            client,
            headers,
            10,
            "remember",
            {
                "title": "Private salary note",
                "content": "Sensitive note.",
                "visibility": "private",
                "project": "hr",
            },
        )
        assert priv["saved"] is True
        priv_id = priv["id"]

        assert _call_tool(client, headers, 11, "read_memory", {"memory_id": priv_id})["found"] is False
        assert _call_tool(client, headers, 12, "recall", {"query": "salary", "project": "hr"})["count"] == 0
        assert _call_tool(client, headers, 13, "list_memories", {"project": "hr"})["count"] == 0
        assert _call_tool(client, headers, 14, "get_project_context", {"project": "hr"})["count"] == 0

        upd = _call_tool(client, headers, 15, "update_memory", {"memory_id": priv_id, "content": "tampered"})
        assert upd["updated"] is False

        sup = _call_tool(
            client,
            headers,
            16,
            "supersede_memory",
            {"old_id": priv_id, "title": "Replaced", "content": "tampered"},
        )
        assert sup["saved"] is False

        fgt = _call_tool(client, headers, 17, "forget_memory", {"memory_id": priv_id})
        assert fgt["archived"] is False


def test_input_size_limits_enforced(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app, _, _ = create_asgi_app(settings)

    with TestClient(app) as client:
        headers = _init_session(client)
        big_title = _call_tool(
            client,
            headers,
            10,
            "remember",
            {"title": "A" * (MAX_TITLE_CHARS + 1), "content": "ok"},
        )
        assert big_title["saved"] is False

        big_body = _call_tool(
            client,
            headers,
            11,
            "remember",
            {"title": "Too big", "content": "x" * (MAX_CONTENT_BYTES + 1)},
        )
        assert big_body["saved"] is False

        # Combined append size cap in update_memory
        base = _call_tool(
            client,
            headers,
            12,
            "remember",
            {"title": "Large base note", "content": "a" * (MAX_CONTENT_BYTES - 100)},
        )
        assert base["saved"] is True
        over = _call_tool(
            client,
            headers,
            13,
            "update_memory",
            {"memory_id": base["id"], "append_content": "b" * 200},
        )
        assert over["updated"] is False


def test_duplicate_remember_is_blocked_unless_allowed(tmp_path: Path):
    settings = _make_settings(tmp_path)
    app, _, _ = create_asgi_app(settings)

    with TestClient(app) as client:
        headers = _init_session(client)
        first = _call_tool(
            client,
            headers,
            10,
            "remember",
            {"title": "Redis cache rule", "content": "Use TTL 300s.", "project": "api"},
        )
        assert first["saved"] is True

        dup = _call_tool(
            client,
            headers,
            11,
            "remember",
            {"title": "redis cache rule", "content": "Another note.", "project": "api"},
        )
        assert dup["saved"] is False
        assert dup["duplicate_of"] == first["id"]

        forced = _call_tool(
            client,
            headers,
            12,
            "remember",
            {
                "title": "redis cache rule",
                "content": "Intentional separate note.",
                "project": "api",
                "allow_duplicate": True,
            },
        )
        assert forced["saved"] is True


def test_loopback_dns_rebinding_protection_rejects_foreign_host(tmp_path: Path):
    settings = _make_settings(tmp_path, host="127.0.0.1")
    app, _, _ = create_asgi_app(settings)

    with TestClient(app) as client:
        resp = client.post(
            "/mcp",
            headers={
                "Host": "evil.example.com",
                "Authorization": "Bearer test-token",
                "Accept": "application/json, text/event-stream",
                "Content-Type": "application/json",
            },
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize"},
        )
        assert resp.status_code == 421


def test_cli_refuses_non_loopback_http_without_auth_token(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("BRAIN_VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setenv("BRAIN_DB_PATH", str(tmp_path / "data" / "brain.db"))
    monkeypatch.setenv("BRAIN_SKILLS_DIR", str(tmp_path / "skills"))
    monkeypatch.setenv("BRAIN_AUTH_TOKEN", "")
    rc = cli.main(["serve", "--host", "0.0.0.0"])
    assert rc == 2
