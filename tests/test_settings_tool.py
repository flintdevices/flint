from __future__ import annotations
from unittest.mock import MagicMock, patch
from tools.system.settings import SettingsTool


def _tool(theme: str = "dark-cyan", menu_mode: str = "carousel", beep_enabled: bool = True) -> SettingsTool:
    from flint.core.prefs import Prefs
    tool = SettingsTool()
    with patch(
        "tools.system.settings.PrefsStore.load",
        return_value=Prefs(theme=theme, menu_mode=menu_mode, beep_enabled=beep_enabled),
    ):
        tool.init(MagicMock())
    return tool


def test_initial_theme_value():
    tool = _tool(theme="dark-green", menu_mode="list")
    assert tool._theme == "dark-green"


def test_initial_menu_value():
    tool = _tool(theme="dark-green", menu_mode="list")
    assert tool._menu_mode == "list"


def test_right_cycles_theme():
    tool = _tool(theme="dark-cyan")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._theme == "dark-green"


def test_right_cycles_through_flipper():
    tool = _tool(theme="light")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._theme == "flipper"


def test_right_cycles_theme_wraps():
    tool = _tool(theme="flipper")
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._theme == "dark-cyan"


def test_left_cycles_theme_back():
    tool = _tool(theme="dark-cyan")
    tool.on_key(MagicMock(), "LEFT")
    assert tool._theme == "flipper"


def test_right_on_menu_row_cycles_mode():
    tool = _tool(menu_mode="carousel")
    tool.on_key(MagicMock(), "DOWN")  # move to MENU row
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._menu_mode == "list"


def test_back_saves_and_returns_reload():
    tool = _tool(theme="dark-green", menu_mode="list")
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        result = tool.on_key(MagicMock(), "BACK")
    mock_save.assert_called_once()
    assert result == "RELOAD"


def test_back_saves_current_values():
    from flint.core.prefs import Prefs
    tool = _tool(theme="dark-cyan", menu_mode="carousel")
    tool.on_key(MagicMock(), "RIGHT")   # theme → dark-green
    tool.on_key(MagicMock(), "DOWN")    # move to menu_mode
    tool.on_key(MagicMock(), "RIGHT")   # menu_mode → list
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(MagicMock(), "BACK")
    mock_save.assert_called_once_with(Prefs(theme="dark-green", menu_mode="list"))


def test_initial_beep_value():
    tool = _tool(beep_enabled=False)
    assert tool._beep_enabled is False


def test_right_on_beep_row_toggles_off():
    tool = _tool(beep_enabled=True)
    tool.on_key(MagicMock(), "DOWN")  # MENU row
    tool.on_key(MagicMock(), "DOWN")  # BEEP row
    tool.on_key(MagicMock(), "RIGHT")
    assert tool._beep_enabled is False


def test_back_saves_beep_enabled():
    from flint.core.prefs import Prefs
    tool = _tool(theme="dark-cyan", menu_mode="carousel", beep_enabled=True)
    tool.on_key(MagicMock(), "DOWN")
    tool.on_key(MagicMock(), "DOWN")
    tool.on_key(MagicMock(), "RIGHT")  # beep → off
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(MagicMock(), "BACK")
    mock_save.assert_called_once_with(Prefs(theme="dark-cyan", menu_mode="carousel", beep_enabled=False))


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    tool = _tool()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def _tool_with_registry(shortcuts=None):
    from flint.core.prefs import Prefs
    from unittest.mock import MagicMock, patch

    tool = SettingsTool()
    ctx = MagicMock()

    # Minimal registry stub with two tools
    fake_tools = [MagicMock(id="sysmon", name="Sys Monitor"), MagicMock(id="settings", name="Settings")]
    ctx.registry.all.return_value = fake_tools

    prefs_kwargs = dict(theme="dark-cyan", menu_mode="carousel",
                        shortcut_up="settings", shortcut_down="file_manager",
                        shortcut_left="codegotchi", shortcut_right="sysmon")
    if shortcuts:
        prefs_kwargs.update(shortcuts)

    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(**prefs_kwargs)):
        tool.init(ctx)
    return tool, ctx


def test_settings_loads_shortcut_up():
    tool, _ = _tool_with_registry()
    assert tool._shortcut_up == "settings"


def test_settings_back_saves_shortcuts():
    from flint.core.prefs import Prefs
    from unittest.mock import patch
    tool, ctx = _tool_with_registry()
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(ctx, "BACK")
    saved: Prefs = mock_save.call_args[0][0]
    assert saved.shortcut_up == "settings"
    assert saved.shortcut_right == "sysmon"


def test_back_preserves_prefs_that_settings_does_not_edit():
    """Regression: BACK used to rebuild Prefs from 7 fields and reset the rest."""
    from flint.core.prefs import Prefs

    stored = Prefs(show_home=False, monitor_source="onboard", language="pt_BR")
    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=stored):
        tool.init(MagicMock())
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(MagicMock(), "BACK")
    saved = mock_save.call_args.args[0]
    assert saved.show_home is False
    assert saved.monitor_source == "onboard"
    assert saved.language == "pt_BR"


def test_class_attributes_stay_plain_english():
    assert SettingsTool.name == "Settings"
    assert SettingsTool.category == "System"


def test_settings_rows_are_translated(use_language):
    use_language(
        "pt_BR",
        {"Theme": "Tema", "Menu": "Menu", "Beep": "Bipe", "Shortcut ▲": "Atalho ▲"},
    )
    tool = _tool()
    labels = [item.label for item in tool._screen._items]
    assert labels[:3] == ["Tema", "Menu", "Bipe"]
    assert labels[4] == "Atalho ▲"


def _lang_tool(language="en"):
    from flint.core.prefs import Prefs
    tool = SettingsTool()
    with patch("tools.system.settings.PrefsStore.load", return_value=Prefs(language=language)):
        tool.init(MagicMock())
    return tool


def _language_item(tool):
    return next(i for i in tool._screen._items if i.label == "Language")


def test_language_row_shows_native_names(use_language):
    use_language("pt_BR", {})
    tool = _lang_tool("pt_BR")
    item = _language_item(tool)
    assert item.choices == ["English", "Português (BR)"]
    assert item.value == "Português (BR)"


def test_language_row_is_not_translated(use_language):
    use_language("pt_BR", {})
    tool = _lang_tool("pt_BR")
    assert "English" in _language_item(tool).choices


def test_back_saves_selected_language_code(use_language):
    use_language("pt_BR", {})
    tool = _lang_tool("en")
    for _ in range(3):
        tool.on_key(MagicMock(), "DOWN")  # LANGUAGE row
    tool.on_key(MagicMock(), "RIGHT")
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        assert tool.on_key(MagicMock(), "BACK") == "RELOAD"
    assert mock_save.call_args.args[0].language == "pt_BR"


def test_unavailable_stored_language_is_kept():
    tool = _lang_tool("xx")
    with patch("tools.system.settings.PrefsStore.save") as mock_save:
        tool.on_key(MagicMock(), "BACK")
    assert mock_save.call_args.args[0].language == "xx"
