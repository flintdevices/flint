import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from pixie.render_target import MockRenderTarget
from pixie.screens.detail_screen import DetailField, DetailScreen
from pixie.theme_provider import MockThemeProvider


def _make(fields=None):
    if fields is None:
        fields = [
            DetailField(key="ip", label="IP", value="192.168.1.1"),
            DetailField(key="host", label="Hostname", value="router.local"),
            DetailField(key="latency", label="Latency", value="1.2ms", accent=True),
        ]
    return DetailScreen(title="Host Details", fields=fields, module_name="Details")


def _render(screen):
    img = Image.new("RGB", (320, 170))
    draw = MockRenderTarget(320, 170)
    screen.render(draw, img, MockThemeProvider())


def test_module_name():
    assert _make().module_name == "Details"


def test_render_does_not_crash():
    _render(_make())


def test_back_returns_back():
    assert _make().on_key("BACK") == "BACK"


def test_down_scrolls():
    screen = _make()
    screen.on_key("DOWN")
    assert screen._scroll_offset == 1


def test_up_clamps_at_zero():
    screen = _make()
    screen.on_key("UP")
    assert screen._scroll_offset == 0


def test_down_clamps_at_last_field():
    screen = _make()
    for _ in range(10):
        screen.on_key("DOWN")
    assert screen._scroll_offset == len(screen._fields) - 1


def test_render_empty_fields_does_not_crash():
    _render(DetailScreen(title="Empty", fields=[]))


def test_accent_field_render_does_not_crash():
    fields = [DetailField(key="s", label="Status", value="UP", accent=True)]
    _render(DetailScreen(title="T", fields=fields))


# ---------------------------------------------------------------------------
# set_fields(): live-updating detail views (NFC tag details keep refreshing)
# ---------------------------------------------------------------------------

def test_set_fields_replaces_the_rows():
    screen = _make()
    screen.set_fields([DetailField(key="a", label="A", value="1")])
    assert [f.key for f in screen._fields] == ["a"]


def test_set_fields_keeps_the_scroll_position_when_still_valid():
    screen = _make()
    screen.on_key("DOWN")
    screen.set_fields([DetailField(key=str(i), label="L", value="v") for i in range(5)])
    assert screen._scroll_offset == 1


def test_set_fields_clamps_the_scroll_position_when_rows_disappear():
    screen = _make([DetailField(key=str(i), label="L", value="v") for i in range(10)])
    for _ in range(8):
        screen.on_key("DOWN")
    screen.set_fields([DetailField(key="only", label="L", value="v")])
    assert screen._scroll_offset == 0


# ---------------------------------------------------------------------------
# key_hints: optional custom footer, default unchanged
# ---------------------------------------------------------------------------

def _captured_hints(monkeypatch, screen):
    import pixie.screens.detail_screen as mod
    seen = []
    monkeypatch.setattr(mod, "render_key_hints", lambda draw, img, hints, **kw: seen.append(list(hints)))
    _render(screen)
    return seen[-1]


def test_default_footer_is_unchanged(monkeypatch):
    assert _captured_hints(monkeypatch, _make()) == [("▲▼", "Scroll"), ("BACK", "Back")]


def test_custom_footer_hints_are_rendered(monkeypatch):
    hints = [("OK", "Save"), ("▲▼", "Scroll"), ("BACK", "Back")]
    screen = DetailScreen(title="T", fields=[], key_hints=hints)
    assert _captured_hints(monkeypatch, screen) == hints
