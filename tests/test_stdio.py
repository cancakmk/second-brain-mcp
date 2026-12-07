import json
import os
import subprocess
import sys
from pathlib import Path


def test_stdio_roundtrip(tmp_path: Path):
    skills_dir = tmp_path / "skills"
    (skills_dir / "memory-workflow").mkdir(parents=True)
    (skills_dir / "memory-workflow" / "SKILL.md").write_text(
        "---\nname: memory-workflow\ndescription: Stdio workflow\n---\n\n# Workflow\n",
        encoding="utf-8",
    )

    env = os.environ.copy()
    env["BRAIN_VAULT_DIR"] = str(tmp_path / "vault")
    env["BRAIN_DB_PATH"] = str(tmp_path / "data" / "brain.db")
    env["BRAIN_SKILLS_DIR"] = str(skills_dir)

    proc = subprocess.Popen(
        [sys.executable, "-m", "second_brain.cli", "serve", "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        messages = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {},
                    "clientInfo": {"name": "pytest-stdio", "version": "1.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        payload = "\n".join(json.dumps(m) for m in messages) + "\n"
        stdout_data, stderr_data = proc.communicate(input=payload, timeout=15)

        lines = [json.loads(line) for line in stdout_data.splitlines() if line.strip()]
        by_id = {msg.get("id"): msg for msg in lines if "id" in msg}

        assert 1 in by_id, f"Missing initialize response. stderr={stderr_data}"
        assert 2 in by_id, f"Missing tools/list response. stderr={stderr_data}"
        tool_names = {t["name"] for t in by_id[2]["result"]["tools"]}
        assert {
            "get_project_context",
            "recall",
            "read_memory",
            "remember",
            "list_memories",
            "update_memory",
            "supersede_memory",
            "forget_memory",
        }.issubset(tool_names)
    finally:
        if proc.poll() is None:
            proc.kill()


def test_run_stdio_smoke_test(tmp_path: Path):
    from second_brain.selftest import run_stdio_smoke_test

    skills_dir = tmp_path / "skills"
    (skills_dir / "memory-workflow").mkdir(parents=True)
    (skills_dir / "memory-workflow" / "SKILL.md").write_text(
        "---\nname: memory-workflow\ndescription: Smoke workflow\n---\n\n# Workflow\n",
        encoding="utf-8",
    )
    res = run_stdio_smoke_test(skills_dir)
    assert res["passed"] is True
    assert res["tools_count"] >= 8
    assert res["sep_2640"] is True
    assert res["skills_count"] == 1
    assert res["recall_hits"] >= 1
