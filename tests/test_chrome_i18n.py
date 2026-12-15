from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from flint.core.prefs import Prefs
from flint.shell import shell as shell_mod


def _registry():
    tool = SimpleNamespace(id="settings", name="Settings", category="System", icon=None)
    registry = MagicMock()
    registry.categories.return_value = ["System"]
    registry.all.return_value = [tool]
    return registry


def _labels(screen):
    return [item.label for item in screen._items]


def test_build_applies_the_saved_language():
    sh = shell_mod.Shell.__new__(shell_mod.Shell)
    ctx = MagicMock()
    with patch.object(shell_mod.PrefsStore, "load", return_value=Prefs(language="pt_BR", show_home=False)), \
         patch.object(shell_mod.i18n, "set_language") as set_language, \
         patch.object(shell_mod, "_build_home_carousel", return_value=MagicMock()), \
         patch.object(shell_mod, "AppShell"), \
         patch.object(shell_mod, "NavStack"):
        sh._build(ctx, MagicMock())
    set_language.assert_called_once_with("pt_BR")


def test_home_list_translates_category_labels(use_language):
    use_language("pt_BR", {"System": "Sistema"})
    screen = shell_mod._build_home_list(_registry(), MagicMock(), MagicMock(), show_exit=False)
    assert _labels(screen) == ["Sistema"]


def test_home_carousel_translates_category_labels(use_language):
    use_language("pt_BR", {"System": "Sistema"})
    screen = shell_mod._build_home_carousel(_registry(), MagicMock(), MagicMock(), show_exit=False)
    assert _labels(screen) == ["Sistema"]


def test_category_submenu_translates_title_and_tool_names(use_language):
    use_language("pt_BR", {"System": "Sistema", "Settings": "Configurações"})
    stack = MagicMock()
    screen = shell_mod._build_home_list(_registry(), stack, MagicMock(), show_exit=False)
    screen._on_select(0)
    pushed = stack.push.call_args.args[0]
    assert pushed.module_name == "Sistema"
    assert _labels(pushed)[0] == "Configurações"


def test_untranslated_menu_stays_english():
    screen = shell_mod._build_home_list(_registry(), MagicMock(), MagicMock(), show_exit=False)
    assert _labels(screen) == ["System"]
