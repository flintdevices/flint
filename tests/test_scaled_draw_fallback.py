"""ScaledDraw must route CJK text to the fallback font too (issue #202).

ScaledDraw is the RenderTarget used by every tool's real render() call (via
flint.display.config._default_font / flint.display.theme._load_font_px).
Without this wiring, every tool screen -- not just pixie widgets -- would
still show tofu for CJK text.
"""
import os

os.environ.setdefault("FLINT_MOCK_HAL", "1")

from PIL import Image

from flint.display.config import ScaledDraw
from pixie import font as pixie_font

_FONTS_DIR = os.path.join(os.path.dirname(__file__), "..", "flint", "assets", "fonts")
_JBM_REGULAR = os.path.join(_FONTS_DIR, "JetBrainsMono-Regular.ttf")
_JBM_BOLD = os.path.join(_FONTS_DIR, "JetBrainsMono-Bold.ttf")  # stand-in CJK font


def setup_function():
    pixie_font.configure()


def teardown_function():
    pixie_font.configure()


def test_scaled_draw_text_does_not_raise_without_fallback_configured():
    img = Image.new("RGB", (320, 170))
    d = ScaledDraw(img, scale=1)
    d.text((0, 0), "无线网络", fill=(255, 255, 255))


def test_scaled_draw_routes_cjk_runs_to_the_fallback_font(monkeypatch):
    pixie_font.configure(ttf=_JBM_REGULAR, fallback_ttf=_JBM_BOLD)
    primary = pixie_font.load_font(12)

    img = Image.new("RGB", (320, 170))
    d = ScaledDraw(img, scale=1)
    calls = []
    monkeypatch.setattr(d._draw, "text", lambda xy, text, fill=None, font=None, **kw: calls.append((text, font)))

    d.text((0, 0), "SSID 无线", fill=(255, 255, 255), font=primary)

    assert [c[0] for c in calls] == ["SSID ", "无线"]
    assert calls[0][1] is primary
    assert calls[1][1] is not primary  # the fallback font, scaled (or not) separately


def test_scaled_draw_scales_the_fallback_font_at_hidpi(monkeypatch):
    pixie_font.configure(ttf=_JBM_REGULAR, fallback_ttf=_JBM_BOLD)
    primary = pixie_font.load_font(12)

    img = Image.new("RGB", (640, 340))
    d = ScaledDraw(img, scale=2)
    calls = []
    monkeypatch.setattr(d._draw, "text", lambda xy, text, fill=None, font=None, **kw: calls.append((xy, text, font)))

    d.text((0, 0), "无线", fill=(255, 255, 255), font=primary)

    assert len(calls) == 1
    _, _, used_font = calls[0]
    assert used_font.size == 24  # 12px * scale 2, same as the primary font would scale to
