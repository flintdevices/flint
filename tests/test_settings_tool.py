from __future__ import annotations
from unittest.mock import MagicMock, patch
from tools.system.settings import SettingsTool


def _tool(theme: str = "dark-cyan", menu_mode: str = "carousel") -> SettingsTool:
    from flint.core.prefs import Prefs
    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(theme=theme, menu_mode=menu_mode)):
        tool.init(MagicMock())
    return tool


def test_initial_values():
    tool = _tool(theme="dark-green", menu_mode="list")
    assert tool._prefs.theme == "dark-green"
    assert tool._prefs.menu_mode == "list"


def test_down_moves_focus():
    tool = _tool()
    tool.on_key(MagicMock(), "DOWN")
    assert tool._focus.index == 1


def test_right_cycles_theme():
    tool = _tool(theme="dark-cyan")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "dark-green"


def test_right_cycles_through_flipper():
    tool = _tool(theme="light")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "flipper"


def test_right_cycles_theme_wraps():
    tool = _tool(theme="flipper")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.theme == "dark-cyan"


def test_left_cycles_theme_back():
    tool = _tool(theme="dark-cyan")
    tool.on_key(MagicMock(), "LEFT")
    assert tool._prefs.theme == "flipper"


def test_right_on_menu_row_cycles_mode():
    tool = _tool(menu_mode="carousel")
    tool.on_key(MagicMock(), "DOWN")  # move to MENU row
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._prefs.menu_mode == "list"


def test_ok_saves_and_returns_reload():
    tool = _tool()
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        result = tool.on_key(MagicMock(), "OK")
    mock_save.assert_called_once()
    assert result == "RELOAD"


def test_back_returns_back_without_saving():
    tool = _tool()
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        result = tool.on_key(MagicMock(), "BACK")
    mock_save.assert_not_called()
    assert result == "BACK"


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    tool = _tool()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise


def test_render_uses_flipper_theme_colors():
    """render() must not crash and must use theme.bg for background fill."""
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.core.prefs import Prefs
    from unittest.mock import MagicMock, patch

    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(theme="flipper")):
        ctx = MagicMock()
        ctx.theme = Prefs(theme="flipper").resolve_theme()
        tool.init(ctx)

    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    tool.render(draw, img, ctx.theme)

    from flint.display.theme import FLIPPER_BG, FLIPPER_STATUS
    # (0,0) is covered by the header (status_bg); check a pixel below the header for bg
    assert img.getpixel((0, 0)) == FLIPPER_STATUS  # header area
    assert img.getpixel((0, 20)) == FLIPPER_BG     # background area below header
