"""Load Skill Markdown documents from the skills/ directory."""

from __future__ import annotations

import hashlib
from pathlib import Path

from .models import SkillDocument
from .vault import _parse_frontmatter


def load_skills(skills_dir: Path) -> list[SkillDocument]:
    """Scan skills/*/SKILL.md and return parsed SkillDocument entries."""
    if not skills_dir.exists():
        return []

    skills: list[SkillDocument] = []
    for skill_file in sorted(skills_dir.glob("*/SKILL.md")):
        try:
            raw_bytes = skill_file.read_bytes()
            raw = raw_bytes.decode("utf-8")
            meta, _ = _parse_frontmatter(raw)
            name = str(meta.get("name") or skill_file.parent.name).strip()
            description = str(meta.get("description") or "").strip()
            frontmatter: dict[str, object] = dict(meta)
            frontmatter.setdefault("name", name)
            frontmatter.setdefault("description", description)
            digest = f"sha256:{hashlib.sha256(raw_bytes).hexdigest()}"
            skills.append(
                SkillDocument(
                    name=name,
                    description=description,
                    content=raw,
                    uri=f"skill://second-brain/{name}/SKILL.md",
                    file_path=str(skill_file),
                    frontmatter=frontmatter,
                    digest=digest,
                    size=len(raw_bytes),
                )
            )
        except Exception:
            continue
    return skills
