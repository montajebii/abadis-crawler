"""Tests for crawler.parser."""
from pathlib import Path

from crawler.parser import WordParser, normalize_canonical

FIXTURE = Path(__file__).parent / "fixtures" / "sample_word.html"
MAPPING = Path(__file__).parent.parent / "config" / "source_mapping.json"


def test_normalize_canonical_whitespace():
    assert normalize_canonical("  سلام  ") == "سلام"
    assert normalize_canonical("سلام   دنیا") == "سلام دنیا"


def test_normalize_canonical_arabic_to_persian():
    assert normalize_canonical("علي") == "علی"
    assert normalize_canonical("كتاب") == "کتاب"


def test_normalize_canonical_preserves_zwnj():
    assert "\u200c" in normalize_canonical("می\u200cرود")


def test_parse_word_page():
    html = FIXTURE.read_text(encoding="utf-8")
    parser = WordParser(MAPPING)
    result = parser.parse(html)

    assert result is not None
    assert result.display_form == "رابعا"
    assert result.canonical == "رابعا"
    assert result.pronunciation == "rAbe~an"
    assert result.english_mean == "fourthly"

    keys = {s.source_key for s in result.sections}
    assert "dehkhoda" in keys
    assert "moeen" in keys
    assert "amid" in keys
    assert "parsi" in keys

    for s in result.sections:
        assert s.source_title != "پیشنهاد کاربران"

    by_key = {s.source_key: s for s in result.sections}
    assert "چهارم" in by_key["amid"].content_text
    assert "مرتبه چهارم" in by_key["dehkhoda"].content_text


def test_parse_returns_none_for_non_word_page():
    parser = WordParser(MAPPING)
    html = "<html><body><p>not a word page</p></body></html>"
    assert parser.parse(html) is None


# ── MED-08: selector hardening ──────────────────────────────


def _fixture_html() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def test_parse_falls_back_when_boxmain_class_renamed():
    parser = WordParser(MAPPING)
    html = _fixture_html().replace("lun boxBd boxMain", "lun boxBd")
    result = parser.parse(html)
    assert result is not None
    assert result.display_form == "رابعا"
    assert {s.source_key for s in result.sections} >= {"dehkhoda", "moeen"}


def test_parse_falls_back_when_boxwrd_wrapper_missing():
    parser = WordParser(MAPPING)
    html = _fixture_html().replace("<div id='boxWrd'>", "").replace(
        "</h1>\n    <div class='boxLtr'>/rAbe~an/</div>\n  </div>",
        "</h1>\n    <div class='boxLtr'>/rAbe~an/</div>",
    )
    assert "boxWrd" not in html
    result = parser.parse(html)
    assert result is not None
    assert result.display_form == "رابعا"
    assert result.pronunciation == "rAbe~an"


def test_parse_accepts_data_t_attribute():
    parser = WordParser(MAPPING)
    html = _fixture_html().replace("t='فرهنگ معین'", "data-t='فرهنگ معین'")
    result = parser.parse(html)
    assert result is not None
    by_key = {s.source_key: s for s in result.sections}
    assert "moeen" in by_key
    assert by_key["moeen"].source_title == "فرهنگ معین"


def test_parse_falls_back_to_section_heading():
    parser = WordParser(MAPPING)
    html = _fixture_html().replace(" t='فرهنگ عمید'", "")
    result = parser.parse(html)
    assert result is not None
    by_key = {s.source_key: s for s in result.sections}
    assert "amid" in by_key


def test_parse_warns_on_titled_section_without_content(caplog):
    parser = WordParser(MAPPING)
    extra = (
        "<div class='lun' t='فرهنگ معین'>"
        "<div class='boxHd'><h2>فرهنگ معین</h2></div>"
        "</div>"
    )
    html = _fixture_html().replace("</main>", extra + "</main>")
    with caplog.at_level("WARNING", logger="parser"):
        result = parser.parse(html)
    assert result is not None
    assert "No extractable content for section 'فرهنگ معین'" in caplog.text


def test_parse_english_mean_falls_back_to_box_text():
    parser = WordParser(MAPPING)
    html = _fixture_html().replace(
        "<l w='fourthly'>fourthly</l>", "fourthly"
    )
    result = parser.parse(html)
    assert result is not None
    assert result.english_mean == "fourthly"
