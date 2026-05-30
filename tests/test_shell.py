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
    shell.on_key("OK")   # enter first item (direct tool or Shell Tools submenu)
    shell.on_key("BACK") # back one level
    shell.on_key("BACK") # back one level
    shell.on_key("BACK") # back to home (no-op if already there)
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


def test_shell_tool_list_label_includes_submenu_path():
    from flint.shell.shell import _list_label
    from flint.shell.shell_tool import ShellTool

    class _FakeShellTool(ShellTool):
        id = "fake"
        name = "Fake"
        category = "Network"

    label = _list_label(_FakeShellTool(), "Network", "Fake")
    assert "Shell Tools" in label
    assert label == "Network / Shell Tools / Fake"


def test_regular_tool_list_label_has_no_submenu_path():
    from flint.shell.shell import _list_label

    class _FakeTool:
        id = "fake"
        name = "Fake"

    label = _list_label(_FakeTool(), "System", "Fake")
    assert "Shell Tools" not in label
    assert label == "System / Fake"
