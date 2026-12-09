from __future__ import annotations
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock, patch
from PIL import Image
from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
from tools.system.home import HomeTool


def _img():
    return Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))


def _ctx(shortcuts=None):
    ctx = MagicMock()
    ctx.nav = MagicMock()
    from flint.core.prefs import Prefs
    prefs = Prefs(**(shortcuts or {}))
    # Registry stub: returns tool whose .name matches tool_id
    def get_tool(tool_id):
        t = MagicMock()
        t.id = tool_id
        t.name = tool_id.replace("_", " ").title()
        return t
    ctx.registry = MagicMock()
    ctx.registry.get.side_effect = lambda tid: get_tool(tid)
    return ctx, prefs


def _tool(ctx=None, prefs=None, menu_screen=None):
    if ctx is None:
        ctx, prefs = _ctx()
    if prefs is None:
        from flint.core.prefs import Prefs
        prefs = Prefs()
    t = HomeTool(menu_screen=menu_screen or MagicMock())
    with patch("tools.system.home.PrefsStore.load", return_value=prefs):
        t.init(ctx)
    return t, ctx


def test_init_returns_fast():
    import time
    ctx, prefs = _ctx()
    t = HomeTool(menu_screen=MagicMock())
    start = time.monotonic()
    with patch("tools.system.home.PrefsStore.load", return_value=prefs):
        t.init(ctx)
    assert (time.monotonic() - start) < 0.016


def test_hidden_attribute():
    assert HomeTool.hidden is True


def test_render_does_not_crash():
    t, ctx = _tool()
    img = _img()
    draw = ScaledDraw(img)
    t.render(draw, img)


def test_ok_pushes_menu_screen():
    menu = MagicMock()
    t, ctx = _tool(menu_screen=menu)
    t.on_key(ctx, "OK")
    ctx.nav.push.assert_called_once_with(menu)


def test_back_is_noop():
    t, ctx = _tool()
    result = t.on_key(ctx, "BACK")
    assert result is None
    ctx.nav.push.assert_not_called()


def test_up_pushes_tool_screen():
    t, ctx = _tool()
    t.on_key(ctx, "UP")
    ctx.nav.push.assert_called_once()


def test_help_painter_is_callable():
    # Help is now delivered via help_painter; ToolScreen handles F1 interception.
    t, ctx = _tool()
    assert callable(t.help_painter)


def test_long_back_returns_quit():
    t, ctx = _tool()
    result = t.on_key(ctx, "LONG_BACK")
    assert result == "QUIT"


def test_deinit_is_idempotent():
    t, ctx = _tool()
    t.deinit(ctx)
    t.deinit(ctx)  # must not raise


def test_render_shows_version_above_footer():
    from flint.ui.key_hints import HINT_H

    def _region(version: str) -> bytes:
        t, _ctx = _tool()
        img = _img()
        with patch("flint.config.VERSION", version):
            t.render(ScaledDraw(img), img)
        return img.crop((DISPLAY_WIDTH // 2, DISPLAY_HEIGHT - HINT_H - 14, DISPLAY_WIDTH, DISPLAY_HEIGHT - HINT_H)).tobytes()

    assert _region("1.2.3") != _region("9.9.9")
