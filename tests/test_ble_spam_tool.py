import os
import time

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image
from unittest.mock import MagicMock

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from tools.ble.ble_spam import BleSpamTool, MODES


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    return BleSpamTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("ble_spam")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_quickly(tool, ctx):
    t0 = time.monotonic()
    tool.init(ctx)
    assert (time.monotonic() - t0) * 1000 < 16
    tool.deinit(ctx)


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_ok_starts_worker(tool, ctx):
    tool.init(ctx)
    assert not tool._running
    tool.on_key(ctx, "OK")  # dismiss warning
    tool.on_key(ctx, "OK")  # start worker
    time.sleep(0.05)
    assert tool._running
    tool.deinit(ctx)


def test_ok_stops_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # dismiss warning
    tool.on_key(ctx, "OK")  # start worker
    time.sleep(0.05)
    tool.on_key(ctx, "OK")  # stop worker
    time.sleep(0.05)
    assert not tool._running


def test_back_returns_back(tool, ctx):
    tool.init(ctx)
    tool._warning.acknowledged = True
    assert tool.on_key(ctx, "BACK") == "BACK"


def test_back_stops_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    tool.on_key(ctx, "BACK")
    time.sleep(0.05)
    assert not tool._running


def test_key1_cycles_mode(tool, ctx):
    tool.init(ctx)
    tool._warning.acknowledged = True
    m0 = tool._mode_idx
    tool.on_key(ctx, "KEY1")
    assert tool._mode_idx == (m0 + 1) % len(MODES)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._warning.acknowledged = True
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_worker_increments_packet_count(tool, ctx):
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool._speed_idx = 4
    tool.on_key(ctx, "OK")
    time.sleep(0.15)
    tool.deinit(ctx)
    assert tool._packets > 0


def test_hal_adv_once_called_during_spam(tool, ctx):
    ctx.hal.bt_ble_adv_once = MagicMock()
    tool.init(ctx)
    tool._warning.acknowledged = True
    tool._speed_idx = 4
    tool.on_key(ctx, "OK")
    time.sleep(0.15)
    tool.deinit(ctx)
    assert ctx.hal.bt_ble_adv_once.called


def test_pick_payload_returns_valid_tuple(tool, ctx):
    tool.init(ctx)
    for mode_idx in range(len(MODES)):
        tool._mode_idx = mode_idx
        adv, label, connectable = tool._pick_payload()
        assert isinstance(adv, bytes)
        assert isinstance(label, str)
        assert isinstance(connectable, bool)
        assert len(adv) <= 31
    tool.deinit(ctx)


def test_warning_shown_on_first_render(tool, ctx):
    tool.init(ctx)
    assert not tool._warning.acknowledged
    tool.on_key(ctx, "OK")
    assert tool._warning.acknowledged
    tool.deinit(ctx)
