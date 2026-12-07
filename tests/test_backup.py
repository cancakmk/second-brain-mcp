import subprocess
from pathlib import Path

from second_brain.backup import init_vault_backup, run_vault_backup
from second_brain.config import Settings


def test_vault_backup_init_commit_clean_and_push(tmp_path: Path):
    bare_remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(bare_remote)], check=True, capture_output=True)

    vault_dir = tmp_path / "vault"
    vault_dir.mkdir(parents=True)

    # Running backup before init returns not_initialized
    pre = run_vault_backup(vault_dir)
    assert pre["status"] == "not_initialized"

    info = init_vault_backup(vault_dir, remote_url=str(bare_remote))
    assert info["initialized"] is True
    assert info["remote_configured"] is True

    # Configure local git identity for isolated test repo
    subprocess.run(["git", "-C", str(vault_dir), "config", "user.name", "Test User"], check=True)
    subprocess.run(["git", "-C", str(vault_dir), "config", "user.email", "test@example.com"], check=True)

    (vault_dir / "notes").mkdir()
    (vault_dir / "notes" / "hello.md").write_text("# Hello\n", encoding="utf-8")

    res = run_vault_backup(vault_dir, push=True)
    assert res["status"] == "ok"
    assert res["committed"] is True
    assert res["pushed"] is True

    # Running again with no changes reports clean
    res2 = run_vault_backup(vault_dir, push=True)
    assert res2["status"] == "clean"
    assert res2["committed"] is False


def test_settings_reads_backup_repo_from_dotenv_with_env_precedence(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("BRAIN_BACKUP_REPO", raising=False)
    (tmp_path / ".env").write_text(
        '# comment\nBRAIN_BACKUP_REPO="git@github.com:user/vault.git"\n',
        encoding="utf-8",
    )
    s = Settings.from_env(base_dir=tmp_path)
    assert s.backup_repo == "git@github.com:user/vault.git"

    monkeypatch.setenv("BRAIN_BACKUP_REPO", "git@github.com:user/override.git")
    s2 = Settings.from_env(base_dir=tmp_path)
    assert s2.backup_repo == "git@github.com:user/override.git"
