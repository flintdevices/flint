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


def _tool(**extra):
    base = dict(id="demo", name="Settings", init=lambda ctx: None, deinit=lambda ctx: None)
    base.update(extra)
    return SimpleNamespace(**base)


def test_tool_screen_module_name_is_translated(use_language):
    from flint.ui.tool_screen import ToolScreen

    use_language("pt_BR", {"Settings": "Configurações"})
    assert ToolScreen(_tool(), MagicMock()).module_name == "Configurações"


def test_tool_screen_help_title_and_body_are_translated(use_language):
    from flint.ui.tool_screen import ToolScreen

    use_language("pt_BR", {"Settings": "Configurações", "# Controls\nOK  Save": "# Controles\nOK  Salvar"})
    screen = ToolScreen(_tool(help_text="# Controls\nOK  Save"), MagicMock())
    with patch("flint.ui.tool_screen.InfoPanel") as panel, \
         patch("flint.ui.tool_screen._make_text_painter") as painter:
        screen.on_key("HELP")
    assert panel.call_args.kwargs["title"] == "CONFIGURAÇÕES"
    painter.assert_called_once_with("# Controles\nOK  Salvar")


def _translate_with(mapping):
    from pixie import i18n as pixie_i18n

    pixie_i18n.set_translator(lambda s: mapping.get(s, s))


def test_carousel_exit_item_and_hints_are_translated():
    from PIL import Image, ImageDraw
    from pixie.screens.carousel_screen import CarouselItem, CarouselScreen
    from pixie.theme_provider import MockThemeProvider
    from pixie import i18n as pixie_i18n

    _translate_with({"Exit": "Sair", "Navigate": "Navegar", "Select": "Selecionar", "Exit app": "Sair do app"})
    try:
        screen = CarouselScreen(
            items=[CarouselItem(label="A")], on_select=lambda i: None, module_name="X", show_exit=True
        )
        assert screen._items[-1].label == "Sair"
        img = Image.new("RGB", (320, 170))
        with patch("pixie.screens.carousel_screen.render_key_hints") as hints:
            screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
        assert hints.call_args.kwargs["hints"] == [
            ("◄ ►", "Navegar"), ("OK", "Selecionar"), ("ESC 1s", "Sair do app")
        ]
    finally:
        pixie_i18n.set_translator(None)


def test_list_menu_exit_item_and_hints_are_translated():
    from PIL import Image, ImageDraw
    from pixie.screens.list_menu_screen import ListMenuItem, ListMenuScreen
    from pixie.theme_provider import MockThemeProvider
    from pixie import i18n as pixie_i18n

    _translate_with({"Exit": "Sair", "Scroll": "Rolar", "Open": "Abrir", "Back": "Voltar"})
    try:
        screen = ListMenuScreen(
            items=[ListMenuItem(label="A")], on_select=lambda i: None, module_name="X", show_exit=False
        )
        img = Image.new("RGB", (320, 170))
        with patch("pixie.screens.list_menu_screen.render_key_hints") as hints:
            screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
        assert hints.call_args.kwargs["hints"] == [("▲▼", "Rolar"), ("OK", "Abrir"), ("ESC", "Voltar")]
        with_exit = ListMenuScreen(
            items=[ListMenuItem(label="A")], on_select=lambda i: None, module_name="X", show_exit=True
        )
        assert with_exit._items[-1].label == "Sair"
    finally:
        pixie_i18n.set_translator(None)


def test_modal_translates_default_buttons(use_language):
    from pixie.widgets.modal import Modal

    use_language("pt_BR", {"YES": "SIM", "NO": "NÃO"})
    modal = Modal("Delete?", "x")
    assert (modal._confirm, modal._cancel) == ("SIM", "NÃO")


def test_form_footer_translates_hints(use_language):
    from pixie.screens.form_screen_base import FormRow, FormScreenBase

    use_language("pt_BR", {"Scroll": "Rolar", "Edit": "Editar", "Back": "Voltar"})
    screen = FormScreenBase(title="T", rows=[FormRow("a", "A", "string", "")], button_label=None)
    assert screen._key_hints() == [("▲▼", "Rolar"), ("◄ ►", "Editar"), ("ESC", "Voltar")]
