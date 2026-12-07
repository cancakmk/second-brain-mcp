"""Private Git backup helpers for the Markdown vault."""

from __future__ import annotations

import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VAULT_GITIGNORE = """\
.DS_Store
Thumbs.db
.obsidian/workspace*.json
"""


def _git(vault_dir: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(vault_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def init_vault_backup(vault_dir: Path, remote_url: str = "") -> dict[str, Any]:
    """Initialize a Git repository inside vault_dir for private vault backups."""
    vault_dir.mkdir(parents=True, exist_ok=True)
    initialized = False
    if not (vault_dir / ".git").exists():
        res = _git(vault_dir, "init")
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or "git init failed")
        initialized = True

    gi_path = vault_dir / ".gitignore"
    if not gi_path.exists():
        gi_path.write_text(VAULT_GITIGNORE, encoding="utf-8")

    remote_set = False
    if remote_url.strip():
        check = _git(vault_dir, "remote", "get-url", "origin")
        if check.returncode == 0:
            res = _git(vault_dir, "remote", "set-url", "origin", remote_url.strip())
        else:
            res = _git(vault_dir, "remote", "add", "origin", remote_url.strip())
        if res.returncode != 0:
            raise RuntimeError(res.stderr.strip() or "git remote failed")
        remote_set = True

    return {
        "vault_dir": str(vault_dir),
        "initialized": initialized,
        "remote_configured": remote_set,
    }


def run_vault_backup(vault_dir: Path, *, push: bool = True) -> dict[str, Any]:
    """Commit any vault changes and optionally push to the configured origin remote."""
    if not (vault_dir / ".git").exists():
        return {
            "status": "not_initialized",
            "error": "Vault is not a Git repository yet. Run: brain backup --init <private-repo-url>",
            "committed": False,
            "pushed": False,
        }

    status = _git(vault_dir, "status", "--porcelain")
    if status.returncode != 0:
        return {
            "status": "error",
            "error": status.stderr.strip(),
            "committed": False,
            "pushed": False,
        }

    changes = [line for line in status.stdout.splitlines() if line.strip()]
    committed = False
    if changes:
        add_res = _git(vault_dir, "add", "-A")
        if add_res.returncode != 0:
            return {"status": "error", "error": add_res.stderr.strip(), "committed": False, "pushed": False}

        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        msg = f"backup: {ts} ({len(changes)} changes)"
        commit_res = _git(vault_dir, "commit", "-m", msg)
        if commit_res.returncode != 0:
            return {
                "status": "error",
                "error": commit_res.stderr.strip() or commit_res.stdout.strip(),
                "committed": False,
                "pushed": False,
            }
        committed = True

    pushed = False
    push_error = ""
    if push:
        remote_check = _git(vault_dir, "remote", "get-url", "origin")
        if remote_check.returncode == 0:
            push_res = _git(vault_dir, "push", "-u", "origin", "HEAD")
            if push_res.returncode == 0:
                pushed = True
            else:
                push_error = push_res.stderr.strip() or push_res.stdout.strip()

    result: dict[str, Any] = {
        "status": "ok" if committed else "clean",
        "changes": len(changes),
        "committed": committed,
        "pushed": pushed,
    }
    if push_error:
        result["push_error"] = push_error
    return result


def sync_vault_git(
    vault_dir: Path,
    *,
    pull: bool = True,
    push: bool = True,
) -> dict[str, Any]:
    """Two-way Git sync (commit local -> pull --rebase -> push) for multi-device vaults."""
    if not (vault_dir / ".git").exists():
        return {
            "status": "not_initialized",
            "error": "Vault is not a Git repository yet. Set BRAIN_BACKUP_REPO in .env or run: brain backup --init <url>",
            "committed": False,
            "pulled": False,
            "pushed": False,
        }

    # 1. Commit local changes first so pull --rebase stays safe for new/untracked .md files
    local = run_vault_backup(vault_dir, push=False)
    if local.get("status") == "error":
        return {**local, "pulled": False, "pushed": False}
    committed = bool(local.get("committed"))

    remote_check = _git(vault_dir, "remote", "get-url", "origin")
    has_remote = remote_check.returncode == 0

    # 2. Pull with rebase from origin if remote exists and has a matching branch
    pulled = False
    pull_error = ""
    if pull and has_remote:
        branch_res = _git(vault_dir, "rev-parse", "--abbrev-ref", "HEAD")
        branch = branch_res.stdout.strip() if branch_res.returncode == 0 else "main"
        ls_remote = _git(vault_dir, "ls-remote", "--heads", "origin", branch)
        if ls_remote.returncode == 0 and ls_remote.stdout.strip():
            pull_res = _git(vault_dir, "pull", "--rebase", "origin", branch)
            if pull_res.returncode == 0:
                pulled = True
            else:
                _git(vault_dir, "rebase", "--abort")
                return {
                    "status": "conflict",
                    "error": pull_res.stderr.strip() or pull_res.stdout.strip(),
                    "committed": committed,
                    "pulled": False,
                    "pushed": False,
                }
        elif ls_remote.returncode != 0:
            pull_error = ls_remote.stderr.strip() or ls_remote.stdout.strip()

    # 3. Push to origin
    pushed = False
    push_error = ""
    if push and has_remote:
        push_res = _git(vault_dir, "push", "-u", "origin", "HEAD")
        if push_res.returncode == 0:
            pushed = True
        else:
            push_error = push_res.stderr.strip() or push_res.stdout.strip()

    out: dict[str, Any] = {
        "status": "ok" if (committed or pulled or pushed) else "clean",
        "committed": committed,
        "pulled": pulled,
        "pushed": pushed,
    }
    if pull_error:
        out["pull_error"] = pull_error
    if push_error:
        out["push_error"] = push_error
    return out
