from second_brain.text_utils import build_fts_query, normalize_tr, slugify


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
