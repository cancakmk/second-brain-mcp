"""Configuration management for Second Brain MCP."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    """Application settings loaded from environment variables."""

    vault_dir: Path
    db_path: Path
    skills_dir: Path
    host: str = "127.0.0.1"
    port: int = 8765
    auth_token: str = ""
    embedding_provider: str = "none"
    min_score: float = 0.15

    @classmethod
    def from_env(cls, base_dir: Path | None = None) -> Settings:
        """Build settings from environment variables with sensible defaults."""
        if base_dir is not None:
            root = base_dir
        elif (Path.cwd() / "vault").exists():
            root = Path.cwd()
        else:
            root = Path.home() / ".second-brain"

        vault_raw = os.getenv("BRAIN_VAULT_DIR", str(root / "vault"))
        db_raw = os.getenv("BRAIN_DB_PATH", str(root / "data" / "brain.db"))
        skills_raw = os.getenv("BRAIN_SKILLS_DIR", str(root / "skills"))

        return cls(
            vault_dir=Path(vault_raw).expanduser().resolve(),
            db_path=Path(db_raw).expanduser().resolve(),
            skills_dir=Path(skills_raw).expanduser().resolve(),
            host=os.getenv("BRAIN_HOST", "127.0.0.1"),
            port=int(os.getenv("BRAIN_PORT", "8765")),
            auth_token=os.getenv("BRAIN_AUTH_TOKEN", "").strip(),
            embedding_provider=os.getenv("BRAIN_EMBEDDING_PROVIDER", "none").strip().lower(),
            min_score=float(os.getenv("BRAIN_MIN_SCORE", "0.15")),
        )
