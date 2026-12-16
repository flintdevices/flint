"""Per-glyph font fallback (issue #202).

The primary font (JetBrains Mono) has no CJK coverage. Without a fallback,
Chinese/Korean text renders as tofu boxes. `needs_fallback`/`split_runs`
classify text by Unicode block so mixed Latin+CJK strings can be drawn with
two fonts in one call; `render_text_with_fallback` does the actual drawing.
"""
from PIL import ImageFont

from pixie import font


def setup_function():
    font.configure()  # reset to defaults


def test_needs_fallback_is_false_for_ascii():
    for ch in "Wi-Fi scan 123!?":
        assert font.needs_fallback(ch) is False


def test_needs_fallback_is_true_for_cjk_and_hangul():
    for ch in "无线网络한국어日本語":
        assert font.needs_fallback(ch) is True


def test_split_runs_single_latin_run():
    assert font.split_runs("hello") == [("hello", False)]


def test_split_runs_empty_string():
    assert font.split_runs("") == [("", False)]


def test_split_runs_mixed_text_groups_consecutive_chars():
    runs = font.split_runs("SSID: 无线网络 OK")
    assert runs == [
        ("SSID: ", False),
        ("无线网络", True),
        (" OK", False),
    ]


def test_load_fallback_font_returns_none_without_config():
    assert font.load_fallback_font(12) is None


def test_load_fallback_font_degrades_gracefully_when_file_is_missing():
    font.configure(fallback_ttf="/nonexistent-noto-cjk.ttc")
    assert font.load_fallback_font(12) is None


def test_load_fallback_font_is_cached_per_size(monkeypatch):
    calls = []

    def fake_truetype(path, size, index=0, layout_engine=None):
        calls.append((path, size))
        return object()

    monkeypatch.setattr(ImageFont, "truetype", fake_truetype)
    font.configure(fallback_ttf="/noto-cjk.ttc")
    first = font.load_fallback_font(12)
    second = font.load_fallback_font(12)
    assert first is second
    assert calls == [("/noto-cjk.ttc", 12)]


def test_configure_invalidates_the_fallback_cache(monkeypatch):
    monkeypatch.setattr(ImageFont, "truetype", lambda path, size, index=0, layout_engine=None: object())
    font.configure(fallback_ttf="/a.ttf")
    before = font.load_fallback_font(12)
    font.configure(fallback_ttf="/b.ttf")
    after = font.load_fallback_font(12)
    assert after is not before


def test_resolve_fallback_returns_none_without_fallback_configured():
    primary = font.load_font(12)
    assert font.resolve_fallback(primary) is None


def test_resolve_fallback_returns_none_for_fonts_without_a_size_attribute():
    assert font.resolve_fallback(object()) is None


class _SpyDraw:
    def __init__(self):
        self.calls: list = []

    def text(self, xy, text, fill=None, font=None, **kw):
        self.calls.append((xy, text, font))

    def textlength(self, text, font=None, **kw):
        return float(len(text) * 6)


def test_render_text_with_fallback_draws_once_for_pure_latin():
    draw = _SpyDraw()
    primary = object()
    font.render_text_with_fallback(draw, (0, 0), "hello", fill=(1, 2, 3), font=primary, fallback_font=object())
    assert len(draw.calls) == 1
    assert draw.calls[0] == ((0, 0), "hello", primary)


def test_render_text_with_fallback_draws_once_when_fallback_is_none():
    draw = _SpyDraw()
    primary = object()
    font.render_text_with_fallback(draw, (0, 0), "无线网络", fill=None, font=primary, fallback_font=None)
    assert len(draw.calls) == 1
    assert draw.calls[0][2] is primary


def test_cjk_face_index_known_languages():
    # Measured on a real NotoSansCJK-Regular.ttc in the CJK font spike (#200).
    assert font.cjk_face_index("ko") == 1
    assert font.cjk_face_index("ko_KR") == 1
    assert font.cjk_face_index("zh") == 2
    assert font.cjk_face_index("zh_CN") == 2


def test_cjk_face_index_falls_back_to_sc_for_unknown_language():
    assert font.cjk_face_index("fr") == 2
    assert font.cjk_face_index("") == 2


def test_configure_passes_the_index_through_to_truetype(monkeypatch):
    calls = []
    monkeypatch.setattr(
        ImageFont, "truetype",
        lambda path, size, index=0, layout_engine=None: calls.append((path, size, index)) or object(),
    )
    font.configure(fallback_ttf="/noto-cjk.ttc", fallback_ttf_index=font.cjk_face_index("ko"))
    font.load_fallback_font(12)
    assert calls == [("/noto-cjk.ttc", 12, 1)]


def test_render_text_with_fallback_splits_runs_and_advances_x():
    draw = _SpyDraw()
    primary = object()
    fallback = object()
    font.render_text_with_fallback(draw, (10, 20), "AB无线", fill=None, font=primary, fallback_font=fallback)
    assert draw.calls == [
        ((10, 20), "AB", primary),
        ((22, 20), "无线", fallback),
    ]
