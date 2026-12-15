import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.core.registry import Registry
from flint.shell.shell import Shell


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal(), tool_id="")


@pytest.fixture
def registry():
    reg = Registry()
    reg.discover("tools")
    return reg


@pytest.fixture
def shell(ctx, registry):
    return Shell(ctx, registry)


def _expected_render_size():
    from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT, EMULATOR_SCALE, FLINT_TARGET, TARGET_EMULATOR
    scale = EMULATOR_SCALE if FLINT_TARGET == TARGET_EMULATOR else 1
    return (DISPLAY_WIDTH * scale, DISPLAY_HEIGHT * scale)


def test_render_returns_image(shell):
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == _expected_render_size()


def test_on_key_does_not_raise(shell):
    for key in ("RIGHT", "LEFT", "OK", "BACK", "UP", "DOWN"):
        shell.on_key(key)  # must not raise


def test_exit_sets_running_false(shell):
    assert shell._running is True
    shell.exit()
    assert shell._running is False


def test_navigate_into_category_and_back(shell):
    shell.on_key("RIGHT")
    shell.on_key("OK")   # enters category carousel
    shell.on_key("BACK") # pops back to home
    img = shell.render()
    assert img.size == _expected_render_size()


def test_navigate_into_tool_and_back(shell):
    shell.on_key("OK")   # enter first category
    shell.on_key("OK")   # enter first item (direct tool or Shell Tools submenu)
    shell.on_key("BACK") # back one level
    shell.on_key("BACK") # back one level
    shell.on_key("BACK") # back to home (no-op if already there)
    img = shell.render()
    assert img.size == _expected_render_size()


def test_long_back_on_home_exits_shell(shell):
    """LONG_BACK at home depth=1 must set shell._running to False."""
    assert shell._running is True
    shell.on_key("LONG_BACK")
    assert shell._running is False


def test_category_icons_module_exports_dict():
    from flint.shell.categories import CATEGORY_ICONS
    assert isinstance(CATEGORY_ICONS, dict)
    assert len(CATEGORY_ICONS) > 0


def test_category_icons_known_categories_present():
    from flint.shell.categories import CATEGORY_ICONS
    for cat in ("WiFi", "Bluetooth", "Network", "System"):
        assert cat in CATEGORY_ICONS, f"Missing category icon: {cat}"
        assert isinstance(CATEGORY_ICONS[cat], str)
        assert len(CATEGORY_ICONS[cat]) == 1, f"Icon for {cat} should be a single char"


def test_reload_rereads_language_and_rebuilds_menus(shell, use_language):
    from unittest.mock import patch
    from flint.core import i18n
    from flint.core.prefs import Prefs

    use_language("pt_BR", {"System": "Sistema"})
    old_app_shell = shell._app_shell
    i18n.set_language("en")
    with patch("flint.shell.shell.PrefsStore.load", return_value=Prefs(language="pt_BR")):
        with patch.object(old_app_shell, "on_key", return_value="RELOAD"):
            shell.on_key("BACK")
    assert i18n.get_language() == "pt_BR"
    assert i18n.tr("System") == "Sistema"
    assert shell._app_shell is not old_app_shell
