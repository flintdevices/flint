import os
import time

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.ble.findmy_beacon import FindMyBeaconTool
    return FindMyBeaconTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    tool = reg.get("findmy_beacon")
    assert tool is not None
    assert tool.name
    assert tool.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    result = tool.on_key(ctx, "BACK")
    tool.deinit(ctx)
    assert result == "BACK"


def test_on_key_tab_toggles_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)  # wait for key generation
    assert not tool._beacon_active
    tool.on_key(ctx, "TAB")
    assert tool._beacon_active
    tool.on_key(ctx, "TAB")
    assert not tool._beacon_active
    tool.deinit(ctx)


def test_on_key_key1_toggles_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "KEY1")
    assert tool._beacon_active
    tool.deinit(ctx)


def test_on_key_up_down_moves_cursor(tool, ctx):
    tool.init(ctx)
    initial = tool._cursor
    tool.on_key(ctx, "DOWN")
    assert tool._cursor == (initial + 1) % tool._num_rows
    tool.on_key(ctx, "UP")
    assert tool._cursor == initial
    tool.deinit(ctx)


def test_on_key_left_right_changes_tag_type(tool, ctx):
    tool.init(ctx)
    tool._cursor = 0  # tag type row
    initial = tool._tag_type_idx
    tool.on_key(ctx, "RIGHT")
    assert tool._tag_type_idx != initial or len(tool._TAG_TYPES) == 1
    tool.deinit(ctx)


def test_generate_keypair_returns_mac_and_payload(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)  # wait for background key generation
    mac, payload = tool._build_beacon_for_tag(tool._tag_type_idx)
    assert isinstance(mac, str)
    assert ":" in mac
    assert isinstance(payload, bytes)
    assert len(payload) == 31
    tool.deinit(ctx)


def test_build_beacon_samsung(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool._tag_type_idx = 1
    mac, payload = tool._build_beacon_for_tag(1)
    assert isinstance(payload, bytes)
    assert len(payload) == 31
    tool.deinit(ctx)


def test_build_beacon_tile(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool._tag_type_idx = 2
    mac, payload = tool._build_beacon_for_tag(2)
    assert isinstance(payload, bytes)
    assert len(payload) == 21
    tool.deinit(ctx)
