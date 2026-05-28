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


def test_render_returns_320x170_image(shell):
    img = shell.render()
    assert isinstance(img, Image.Image)
    assert img.size == (320, 170)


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
    assert img.size == (320, 170)


def test_navigate_into_tool_and_back(shell):
    shell.on_key("OK")   # enter first category
    shell.on_key("OK")   # open first tool
    shell.on_key("BACK") # back to category
    shell.on_key("BACK") # back to home
    img = shell.render()
    assert img.size == (320, 170)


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


def test_rich_ui_tool_ids_contains_expected_tools():
    from flint.shell.shell import RICH_UI_TOOL_IDS
    assert "ping" in RICH_UI_TOOL_IDS
    assert "mtr" in RICH_UI_TOOL_IDS
    assert "airodump_ng" in RICH_UI_TOOL_IDS
    assert "nmap" in RICH_UI_TOOL_IDS
    assert "arp_scan" in RICH_UI_TOOL_IDS
