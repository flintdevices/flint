import os
import time

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from PIL import Image
from unittest.mock import MagicMock

from flint.ble.findmy_runtime import FINDMY_RUNTIME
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


@pytest.fixture(autouse=True)
def _reset_runtime():
    FINDMY_RUNTIME._active = False
    FINDMY_RUNTIME._mac = None
    FINDMY_RUNTIME._status_icons = None
    yield
    FINDMY_RUNTIME._active = False
    FINDMY_RUNTIME._mac = None
    FINDMY_RUNTIME._status_icons = None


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


def test_on_key_ok_toggles_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)  # wait for key generation
    assert not FINDMY_RUNTIME.active
    tool.on_key(ctx, "OK")
    assert FINDMY_RUNTIME.active
    tool.on_key(ctx, "OK")
    assert not FINDMY_RUNTIME.active
    tool.deinit(ctx)


def test_deinit_does_not_stop_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "OK")
    assert FINDMY_RUNTIME.active
    tool.deinit(ctx)
    assert FINDMY_RUNTIME.active  # radio keeps running


def test_config_persisted_on_tag_change(tool, ctx):
    tool.init(ctx)
    tool._cursor = 0
    tool.on_key(ctx, "RIGHT")
    saved = ctx.hal.storage_get(None, "findmy_beacon", "tag_type")
    assert saved == str(tool._tag_type_idx)
    tool.deinit(ctx)


def test_config_persisted_on_interval_change(tool, ctx):
    tool.init(ctx)
    tool._cursor = 1
    tool.on_key(ctx, "RIGHT")
    saved = ctx.hal.storage_get(None, "findmy_beacon", "interval_idx")
    assert saved == str(tool._interval_idx)
    tool.deinit(ctx)


def test_config_loaded_on_reinit(tool, ctx):
    ctx.hal.storage_set(None, "findmy_beacon", "tag_type", "2")
    ctx.hal.storage_set(None, "findmy_beacon", "interval_idx", "3")
    tool.init(ctx)
    assert tool._tag_type_idx == 2
    assert tool._interval_idx == 3
    tool.deinit(ctx)


def test_beacon_active_persisted_on_toggle(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "OK")
    assert ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "1"
    tool.on_key(ctx, "OK")
    assert ctx.hal.storage_get(None, "findmy_beacon", "beacon_active") == "0"
    tool.deinit(ctx)


def test_beacon_resumes_on_init_if_was_active(tool, ctx):
    ctx.hal.storage_set(None, "findmy_beacon", "beacon_active", "1")
    tool.init(ctx)
    time.sleep(0.15)
    assert FINDMY_RUNTIME.active
    tool.deinit(ctx)


def test_reattach_shows_live_mac_not_a_fabricated_one(tool, ctx):
    """Regression: reopening the tool while a beacon is already active (e.g.
    started by autostart or a previous screen instance) must display the MAC
    that's actually on the air, not a freshly generated, never-advertised one.
    """
    ctx.hal.bt_findmy_advertise = MagicMock()
    live_mac = "C0:FF:EE:00:11:22"
    FINDMY_RUNTIME._mac = live_mac
    FINDMY_RUNTIME.mark_active()

    tool.init(ctx)
    assert tool.values["mac"] == live_mac
    ctx.hal.bt_findmy_advertise.assert_not_called()

    time.sleep(0.15)
    assert tool.values["mac"] == live_mac  # still true after background keygen
    tool.deinit(ctx)
    FINDMY_RUNTIME.mark_stopped()


def test_error_cleared_after_successful_stop(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "OK")  # start
    assert FINDMY_RUNTIME.active
    tool._error = "stale error from a previous failure"
    tool.on_key(ctx, "OK")  # stop
    assert not FINDMY_RUNTIME.active
    assert tool._error is None
    tool.deinit(ctx)


def test_status_icon_bound_on_init(tool, ctx):
    ctx.status_icons = []
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "OK")
    assert chr(0xF3C5) in ctx.status_icons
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


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"tag_type", "interval_idx"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    FINDMY_RUNTIME.mark_active()
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    FINDMY_RUNTIME.mark_stopped()


def test_cli_run_starts_beacon_with_args_then_stops(tool, ctx):
    ctx.hal.bt_findmy_advertise = MagicMock()
    ctx.hal.bt_findmy_stop = MagicMock()
    events = []
    tool.cli_run(ctx, {"tag_type": "Samsung"}, events.append, lambda: True)
    ctx.hal.bt_findmy_advertise.assert_called_once()
    ctx.hal.bt_findmy_stop.assert_called_once()
    assert not FINDMY_RUNTIME.active
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["tag_type"] == "Samsung"
    assert result["data"]["active"] is False
    tool.deinit(ctx)


def test_cli_run_reports_error_when_keygen_fails(tool, ctx, monkeypatch):
    monkeypatch.setattr(
        "tools.ble.findmy_beacon._generate_keypair",
        lambda: (_ for _ in ()).throw(ImportError("no cryptography")),
    )
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert any("error" in e["text"].lower() for e in events if e["type"] == "line")
    assert not FINDMY_RUNTIME.active


def test_new_id_slot_regenerates_the_mac(tool, ctx):
    """ADR-0022: New ID is slot 2 (key 5) — it no longer hides behind ◄ ► on the MAC row."""
    tool.init(ctx)
    time.sleep(0.15)
    before = tool.values["mac"]
    tool.on_key(ctx, "KEY2")
    time.sleep(0.15)
    assert tool.values["mac"] != before
    assert tool._action_labels() == ["Start", "New ID"]
    tool.deinit(ctx)


def test_left_right_on_mac_row_no_longer_regenerates(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool._cursor = 2   # MAC row (readonly)
    before = tool.values["mac"]
    tool.on_key(ctx, "RIGHT")
    time.sleep(0.1)
    assert tool.values["mac"] == before
    tool.deinit(ctx)


def test_start_slot_toggles_beacon(tool, ctx):
    tool.init(ctx)
    time.sleep(0.15)
    tool.on_key(ctx, "KEY1")
    assert FINDMY_RUNTIME.active
    assert tool._action_labels()[0] == "Stop"
    tool.on_key(ctx, "KEY1")
    assert not FINDMY_RUNTIME.active
    tool.deinit(ctx)
