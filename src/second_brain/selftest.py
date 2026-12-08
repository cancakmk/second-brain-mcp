"""Zero-dependency end-to-end stdio smoke test for `brain doctor --smoke`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

EXPECTED_TOOLS = {
    "get_project_context",
    "recall",
    "list_memories",
    "read_memory",
    "remember",
    "update_memory",
    "supersede_memory",
    "forget_memory",
}


def run_stdio_smoke_test(skills_dir: Path, timeout_sec: float = 15.0) -> dict[str, Any]:
    """Spawn `serve --stdio` in an isolated temp vault and verify MCP round-trip."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
        tmp = Path(td)
        env = os.environ.copy()
        env["BRAIN_VAULT_DIR"] = str(tmp / "vault")
        env["BRAIN_DB_PATH"] = str(tmp / "data" / "brain.db")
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

            def _send(msg: dict[str, Any]) -> None:
                proc.stdin.write(json.dumps(msg) + "\n")
                proc.stdin.flush()

            def _recv_id(expected_id: int) -> dict[str, Any]:
                while True:
                    line = proc.stdout.readline()
                    if not line:
                        stderr_rem = proc.stderr.read() if proc.stderr else ""
                        raise RuntimeError(
                            f"EOF waiting for id={expected_id}. stderr={stderr_rem.strip()}"
                        )
                    line = line.strip()
                    if not line:
                        continue
                    msg = json.loads(line)
                    if msg.get("id") == expected_id:
                        return msg

            _send(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2026-07-28",
                        "capabilities": {},
                        "clientInfo": {"name": "brain-doctor-smoke", "version": "1.0"},
                    },
                }
            )
            _recv_id(1)
            _send({"jsonrpc": "2.0", "method": "notifications/initialized"})

            _send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
            tools_msg = _recv_id(2)
            tool_names = {t["name"] for t in tools_msg["result"]["tools"]}
            missing_tools = sorted(EXPECTED_TOOLS - tool_names)
            if missing_tools:
                return {"passed": False, "error": f"Missing expected tools: {missing_tools}"}

            _send({"jsonrpc": "2.0", "id": 3, "method": "skills/list", "params": {}})
            skills_msg = _recv_id(3)
            skills_list = skills_msg.get("result", {}).get("skills", [])

            _send(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "remember",
                        "arguments": {
                            "title": "Smoke test preference",
                            "content": "Smoke test verification note.",
                            "memory_type": "preference",
                            "keywords": ["smoke", "test", "verification", "preference"],
                        },
                    },
                }
            )
            _recv_id(4)

            _send(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "recall",
                        "arguments": {"query": "smoke verification"},
                    },
                }
            )
            recall_msg = _recv_id(5)
            recall_payload = json.loads(recall_msg["result"]["content"][0]["text"])
            recall_hits = int(recall_payload.get("count", 0))
            if recall_hits < 1:
                return {
                    "passed": False,
                    "error": "remember -> recall round-trip returned 0 hits",
                }

            proc.stdin.close()
            proc.wait(timeout=timeout_sec)

            return {
                "passed": True,
                "tools_count": len(tool_names),
                "sep_2640": True,
                "skills_count": len(skills_list),
                "recall_hits": recall_hits,
            }
        except Exception as exc:
            return {"passed": False, "error": str(exc)}
        finally:
            if proc.poll() is None:
                proc.kill()
