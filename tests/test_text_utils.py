from second_brain.text_utils import (
    build_fts_query,
    extract_words,
    has_word_prefix,
    normalize_tag,
    normalize_tags,
    normalize_text,
    normalize_tr,
    slugify,
    tokenize_query,
)


def test_normalize_tr_handles_turkish_characters():
    assert normalize_tr("İstanbul Şişli Öğüt Çankırı ĞÜ") == "istanbul sisli ogut cankiri gu"
    assert normalize_tr("IĞDIR ısparta") == "igdir isparta"


def test_slugify_produces_clean_ascii_slug():
    assert slugify("JWT Oturum İptali & Redis!") == "jwt-oturum-iptali-redis"
    assert slugify("???") == "memory"


def test_build_fts_query_drops_operators_and_punctuation():
    expr, tokens = build_fts_query("JWT OR (oturum-kapatma!) AND 'redis'")
    assert tokens == ["jwt", "oturum", "kapatma", "redis"]
    assert expr == '"jwt"* OR "oturum"* OR "kapatma"* OR "redis"*'


def test_normalize_text_supports_european_cyrillic_arabic_and_cjk():
    assert normalize_text("Große Straße") == "grosse strasse"
    assert normalize_text("Café Niño Søren Æther Œuvre Łódź") == "cafe nino soren aether oeuvre lodz"
    assert normalize_text("Авторизация") == "авторизация"
    assert normalize_text("مصادقة") == "مصادقة"
    assert normalize_text("인증") == "인증"
    cjk_tokens = tokenize_query("データベース認証")
    assert "認" in cjk_tokens and "証" in cjk_tokens


def test_slugify_non_latin_produces_distinct_ascii_slugs():
    s1 = slugify("データベース認証")
    s2 = slugify("Авторизация пользователей")
    assert s1.startswith("memory-") and len(s1) == len("memory-") + 8
    assert s2.startswith("memory-") and len(s2) == len("memory-") + 8
    assert s1 != s2
    assert slugify("???") == "memory"


def test_word_prefix_matching_avoids_mid_word_false_positives():
    repo_words = extract_words(normalize_text("my-repo checklist"))
    assert not has_word_prefix(repo_words, "ep")
    assert has_word_prefix(repo_words, "rep")

    ts_words = extract_words(normalize_text("Tailscale VPN mesh"))
    assert not has_word_prefix(ts_words, "ai")
    assert has_word_prefix(ts_words, "tail")


def test_tag_normalization_preserves_unicode_dots_and_deduplicates():
    assert normalize_tag("  UI_UX  ") == "ui-ux"
    assert normalize_tag("Design System") == "design-system"
    assert normalize_tag("Next.js") == "next.js"
    assert normalize_tag("İmza_Sistemi") == "imza-sistemi"
    assert normalize_tag("Türkçe Etiket") == "türkçe-etiket"
    assert normalize_tag("   ---   ") == ""
    assert normalize_tags(["Auth", "UI_UX", "ui-ux", "Next.js", "auth", "  "]) == [
        "auth",
        "ui-ux",
        "next.js",
    ]
