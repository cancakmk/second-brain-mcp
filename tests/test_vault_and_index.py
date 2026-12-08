from pathlib import Path

from second_brain.index import MemoryIndex
from second_brain.vault import MarkdownVault


def _make_index(tmp_path: Path) -> MemoryIndex:
    vault = MarkdownVault(tmp_path / "vault")
    return MemoryIndex(vault=vault, db_path=tmp_path / "data" / "brain.db", min_score=0.10)


def test_turkish_query_matches_english_memory_via_keywords(tmp_path: Path):
    idx = _make_index(tmp_path)
    idx.remember(
        title="JWT session revocation with Redis",
        content="Store revoked JTIs in Redis with TTL matching token expiry.",
        memory_type="decision",
        project="shop-api",
        tags=["auth", "redis"],
        keywords=["oturum kapatma", "logout", "token iptal", "jwt"],
    )

    hits = idx.recall("oturum kapatma", project="shop-api")
    assert len(hits) == 1
    assert hits[0].title == "JWT session revocation with Redis"


def test_project_isolation_prevents_cross_project_leakage(tmp_path: Path):
    idx = _make_index(tmp_path)
    idx.remember(
        title="Alpha billing provider",
        content="Use Stripe for Alpha billing.",
        memory_type="decision",
        project="alpha",
        keywords=["billing", "fatura", "stripe"],
    )
    idx.remember(
        title="Beta billing provider",
        content="Use Iyzico for Beta billing.",
        memory_type="decision",
        project="beta",
        keywords=["billing", "fatura", "iyzico"],
    )

    alpha_hits = idx.recall("billing fatura", project="alpha")
    assert [h.title for h in alpha_hits] == ["Alpha billing provider"]


def test_supersede_hides_old_decision_and_links_new(tmp_path: Path):
    idx = _make_index(tmp_path)
    old = idx.remember(
        title="Use SQLite for queue",
        content="Initial queue uses SQLite.",
        memory_type="decision",
        project="worker",
        keywords=["queue", "kuyruk", "sqlite"],
    )
    new = idx.supersede_memory(
        old_id=old.id,
        title="Use Redis Streams for queue",
        content="Switched queue from SQLite to Redis Streams for concurrency.",
        keywords=["queue", "kuyruk", "redis"],
    )

    hits = idx.recall("queue kuyruk", project="worker")
    assert [h.id for h in hits] == [new.id]
    assert old.id in hits[0].related_ids


def test_private_memories_never_leak_and_abstention_filters_noise(tmp_path: Path):
    idx = _make_index(tmp_path)
    idx.remember(
        title="Secret personal diary",
        content="Private personal note about salary.",
        memory_type="note",
        visibility="private",
        keywords=["salary", "maas"],
    )
    idx.remember(
        title="Docker build cache tip",
        content="Enable BuildKit for faster layer caching.",
        memory_type="pattern",
        keywords=["docker", "buildkit", "cache"],
    )

    assert idx.recall("salary maas") == []
    assert idx.recall("quantum photosynthesis astrophysics") == []
    assert idx.get_project_context("any-project") == []


def test_list_memories_filters_by_type_and_project(tmp_path: Path):
    idx = _make_index(tmp_path)
    idx.remember(
        title="Always use ruff",
        content="Format with ruff.",
        memory_type="preference",
        keywords=["ruff", "format"],
    )
    idx.remember(
        title="API uses FastAPI",
        content="Use FastAPI for REST.",
        memory_type="decision",
        project="backend",
        keywords=["fastapi", "api"],
    )
    idx.remember(
        title="Hidden private note",
        content="Secret.",
        memory_type="preference",
        visibility="private",
        keywords=["secret"],
    )

    prefs = idx.list_memories(memory_type="preference")
    assert [p.title for p in prefs] == ["Always use ruff"]

    backend_items = idx.list_memories(project="backend")
    assert [b.title for b in backend_items] == ["API uses FastAPI"]


def test_update_memory_and_auto_sync_on_manual_markdown_edit(tmp_path: Path):
    idx = _make_index(tmp_path)
    rec = idx.remember(
        title="Cache strategy",
        content="Use in-memory LRU cache.",
        memory_type="pattern",
        keywords=["cache", "lru"],
    )

    updated = idx.update_memory(
        rec.id,
        append_content="Also set TTL to 300 seconds.",
        keywords=["cache", "lru", "ttl", "onbellek"],
    )
    assert "TTL to 300 seconds" in updated.body

    hits = idx.recall("onbellek ttl")
    assert [h.id for h in hits] == [rec.id]

    # Simulate manual edit in Obsidian without calling sync_vault()
    md_path = Path(updated.file_path)
    raw = md_path.read_text(encoding="utf-8")
    md_path.write_text(raw + "\nObsidian manual addition: memcached fallback.\n", encoding="utf-8")

    manual_hits = idx.recall("memcached fallback")
    assert [h.id for h in manual_hits] == [rec.id]


def test_hygiene_report_and_prune_inactive(tmp_path: Path):
    idx = _make_index(tmp_path)
    active = idx.remember(title="Active rule", content="Keep forever.", memory_type="decision")
    old = idx.remember(title="Old bug", content="Old workaround.", memory_type="bugfix")
    idx.forget_memory(old.id, reason="no longer relevant")

    # Backdate the archived note's updated_at so it qualifies for pruning
    old_path = Path(idx.read_memory(old.id).file_path)
    old_raw = old_path.read_text(encoding="utf-8")
    old_rec = idx.read_memory(old.id)
    old_path.write_text(
        old_raw.replace(old_rec.updated_at, "2024-01-01T00:00:00Z"),
        encoding="utf-8",
    )
    idx.sync_vault()

    report = idx.hygiene_report()
    assert report["counts"]["active"] == 1
    assert report["counts"]["archived"] == 1
    assert report["total_bytes"] > 0

    dry = idx.prune_inactive(older_than_days=30, dry_run=True)
    assert dry["matched"] == 1
    assert dry["moved"] == 0
    assert old_path.exists()

    applied = idx.prune_inactive(older_than_days=30, dry_run=False)
    assert applied["moved"] == 1
    assert not old_path.exists()
    assert (tmp_path / "vault" / ".archive" / old_path.name).exists()
    # Active note is untouched and still searchable
    assert idx.read_memory(active.id) is not None
    assert idx.read_memory(old.id) is None


def test_multilingual_recall_across_european_cyrillic_arabic_and_cjk(tmp_path: Path):
    idx = _make_index(tmp_path)
    idx.remember(
        title="Große Straße Geocoding",
        content="Normalize German eszett for street address lookups.",
        memory_type="decision",
        keywords=["straße", "geocoding"],
    )
    idx.remember(
        title="Авторизация Redis",
        content="Хранить сессии в Redis с TTL.",
        memory_type="decision",
        keywords=["авторизация", "сессия"],
    )
    idx.remember(
        title="データベース認証",
        content="Postgres接続にTLSクライアント証明書を使う。",
        memory_type="decision",
        keywords=["データベース", "認証", "postgres"],
    )
    idx.remember(
        title="사용자 인증 정책",
        content="Access token 만료 시간은 15분으로 제한한다.",
        memory_type="decision",
        keywords=["사용자", "인증", "토큰"],
    )
    idx.remember(
        title="مصادقة المستخدم",
        content="استخدام رموز JWT قصيرة العمر مع التحديث الآمن.",
        memory_type="decision",
        keywords=["مصادقة", "جلسة"],
    )

    assert idx.recall("Grosse Strasse")[0].title == "Große Straße Geocoding"
    assert idx.recall("авторизация")[0].title == "Авторизация Redis"
    assert idx.recall("認証")[0].title == "データベース認証"
    assert idx.recall("사용자 인증")[0].title == "사용자 인증 정책"
    assert idx.recall("مصادقة")[0].title == "مصادقة المستخدم"
