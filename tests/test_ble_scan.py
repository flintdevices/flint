import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.capabilities import DeviceCapabilities
from flint.hal.factory import get_hal
from tools.bluetooth.ble_scan import BleScanTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    return BleScanTool()


def test_build_argv_is_plain_argv_list(tool):
    argv = tool._build_argv()
    assert argv == ["hcitool", "lescan", "--duplicates"]
    assert all(isinstance(part, str) for part in argv)


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed_ms = (time.perf_counter() - start) * 1000
    assert elapsed_ms < 16
    tool.deinit(ctx)


def test_deinit_stops_subprocess_and_is_idempotent(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "KEY1")  # key 4 = Run (ADR-0022)
    time.sleep(0.1)
    assert tool._worker is not None

    tool.deinit(ctx)
    assert tool._killed is True
    assert tool._worker is None

    # Idempotent: calling again must not raise.
    tool.deinit(ctx)
    assert tool._worker is None


def test_render_does_not_crash_with_empty_device_list(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)

    # PARAMS state (no scan started yet) — empty list.
    tool.render(draw, img)

    tool.on_key(ctx, "KEY1")  # start scan
    time.sleep(0.1)
    assert tool._rows == []
    tool.render(draw, img)

    tool.deinit(ctx)


def test_feed_line_parses_address_and_name():
    tool = BleScanTool()
    tool._feed_line("LE Scan ...")
    tool._feed_line("AA:BB:CC:DD:EE:FF My Device")
    tool._feed_line("11:22:33:44:55:66 (unknown)")
    tool._feed_line("not a device line")

    assert tool._rows == [
        ["AA:BB:CC:DD:EE:FF", "My Device", "--"],
        ["11:22:33:44:55:66", "Unknown", "--"],
    ]


def test_feed_line_dedupes_by_address():
    tool = BleScanTool()
    tool._feed_line("AA:BB:CC:DD:EE:FF First Name")
    tool._feed_line("AA:BB:CC:DD:EE:FF Updated Name")

    assert tool._rows == [["AA:BB:CC:DD:EE:FF", "Updated Name", "--"]]


def test_init_shows_unavailable_state_when_no_ble_hardware(tool, ctx, monkeypatch):
    monkeypatch.setattr(
        ctx.hal, "capabilities",
        lambda: DeviceCapabilities(has_keyboard=True, display_width=320, display_height=170, has_ble=False),
    )
    tool.init(ctx)
    assert tool._unavailable is True
    assert tool._param_screen is None  # super().init() must not have run

    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not crash

    assert tool.on_key(ctx, "BACK") == "BACK"
    assert tool.on_key(ctx, "KEY1") is None  # no slot action while unavailable

    tool.deinit(ctx)  # must not raise even though super().init() never ran


def test_init_starts_normally_when_ble_hardware_present(tool, ctx, monkeypatch):
    monkeypatch.setattr(
        ctx.hal, "capabilities",
        lambda: DeviceCapabilities(has_keyboard=True, display_width=320, display_height=170, has_ble=True),
    )
    tool.init(ctx)
    assert tool._unavailable is False
    assert tool._param_screen is not None
    tool.deinit(ctx)


def test_build_screens_advertises_clear_hint_in_rich_output_footer(tool):
    rich, _text_screen = tool._build_screens()
    assert rich._extra_hints == [("4", "Clear")]


def test_key1_clears_list_while_output_active(tool, ctx):
    tool.init(ctx)
    tool._feed_line("AA:BB:CC:DD:EE:FF Some Device")
    tool._active = "OUTPUT"
    assert tool._rows

    tool.on_key(ctx, "KEY1")

    assert tool._rows == []
    tool.deinit(ctx)
