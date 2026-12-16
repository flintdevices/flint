"""Issue #204: switching to a CJK language re-points the Noto TTC face and
pre-warms it off the render thread, instead of paying the cold-open cost
(~165 ms on cpz) on the first frame that draws CJK text.
"""
import os
import threading
import time

os.environ.setdefault("FLINT_MOCK_HAL", "1")

from flint.core import i18n
from flint.display import theme as flint_theme
from pixie import font as pixie_font


def setup_function():
    pixie_font.configure()


def teardown_function():
    pixie_font.configure()
    i18n.set_language("en")


def test_no_cjk_font_on_host_is_a_no_op(monkeypatch):
    """Emulator / an image without fonts-noto-cjk: nothing to re-point or warm."""
    monkeypatch.setattr(flint_theme, "_CJK_FALLBACK_TTF", None)
    configure_calls = []
    monkeypatch.setattr(pixie_font, "configure", lambda **kw: configure_calls.append(kw))
    i18n.set_language("ko")
    assert configure_calls == []


def test_switching_to_ko_configures_the_korean_ttc_face(monkeypatch):
    monkeypatch.setattr(flint_theme, "_CJK_FALLBACK_TTF", "/noto-cjk.ttc")
    configure_calls = []
    monkeypatch.setattr(pixie_font, "configure", lambda **kw: configure_calls.append(kw))
    monkeypatch.setattr(threading, "Thread", lambda target, daemon: type("T", (), {"start": lambda self: None})())
    i18n.set_language("ko")
    assert configure_calls[-1]["fallback_ttf"] == "/noto-cjk.ttc"
    assert configure_calls[-1]["fallback_ttf_index"] == pixie_font.cjk_face_index("ko")


def test_switching_to_ko_prewarms_the_fallback_font_in_a_background_thread(monkeypatch):
    fonts_dir = os.path.join(os.path.dirname(__file__), "..", "flint", "assets", "fonts")
    stand_in_cjk_ttf = os.path.join(fonts_dir, "JetBrainsMono-Bold.ttf")
    monkeypatch.setattr(flint_theme, "_CJK_FALLBACK_TTF", stand_in_cjk_ttf)

    i18n.set_language("ko")

    # The pre-warm thread races the test; give it a moment to finish, same
    # as any other "started a worker thread" assertion in this codebase.
    for _ in range(50):
        if pixie_font._fallback_cache:
            break
        time.sleep(0.01)
    assert pixie_font._fallback_cache, "load_fallback_font() was never called by the pre-warm thread"


def test_switching_to_an_unmapped_language_does_not_prewarm(monkeypatch):
    monkeypatch.setattr(flint_theme, "_CJK_FALLBACK_TTF", "/noto-cjk.ttc")
    monkeypatch.setattr(pixie_font, "configure", lambda **kw: None)
    started = []
    monkeypatch.setattr(
        threading, "Thread",
        lambda target, daemon: type("T", (), {"start": lambda self: started.append(True)})(),
    )
    i18n.set_language("fr")
    assert started == []
