import json
import os
import queue
import subprocess
import sys
import threading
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
        for msg in messages:
            proc.stdin.write(json.dumps(msg) + "\n")
        proc.stdin.flush()

        q: queue.Queue[str | None] = queue.Queue()

        def _reader() -> None:
            assert proc.stdout is not None
            for line in proc.stdout:
                q.put(line)
            q.put(None)

        threading.Thread(target=_reader, daemon=True).start()

        by_id: dict[int, dict] = {}
        while 1 not in by_id or 2 not in by_id:
            try:
                raw_line = q.get(timeout=15)
            except queue.Empty:
                break
            if raw_line is None:
                break
            stripped = raw_line.strip()
            if not stripped:
                continue
            parsed = json.loads(stripped)
            if "id" in parsed:
                by_id[parsed["id"]] = parsed

        proc.stdin.close()
        stderr_data = ""
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        if proc.stderr is not None and (1 not in by_id or 2 not in by_id):
            stderr_data = proc.stderr.read()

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
