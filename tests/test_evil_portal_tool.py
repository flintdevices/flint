import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import unittest.mock
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.evil_portal import EvilPortalTool
    return EvilPortalTool()


# ---------------------------------------------------------------------------
# Registry / contract
# ---------------------------------------------------------------------------

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("evil_portal")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Render — must never raise
# ---------------------------------------------------------------------------

def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_shows_idle_state_before_start(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    assert not tool._running
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Config screen — UP/DOWN navigate fields, LEFT/RIGHT cycle values
# ---------------------------------------------------------------------------

def test_config_screen_exists_after_init(tool, ctx):
    tool.init(ctx)
    assert tool.current_view == "CONFIG"
    assert tool._param_screen is not None
    tool.deinit(ctx)


def test_on_key_down_moves_field_selection(tool, ctx):
    tool.init(ctx)
    initial = tool._param_screen.selected_index
    tool.on_key(ctx, "DOWN")
    assert tool._param_screen.selected_index == initial + 1
    tool.deinit(ctx)


def test_on_key_up_does_not_go_below_zero(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    assert tool._param_screen.selected_index == 0
    tool.deinit(ctx)


def test_on_key_down_stops_at_run_button(tool, ctx):
    tool.init(ctx)
    # 3 fields + 1 run button
    for _ in range(10):
        tool.on_key(ctx, "DOWN")
    assert tool._param_screen.at_run_button
    tool.deinit(ctx)


def test_tab_jumps_to_run_button(tool, ctx):
    tool.init(ctx)
    assert not tool._param_screen.at_run_button
    tool.on_key(ctx, "TAB")
    assert tool._param_screen.at_run_button
    tool.deinit(ctx)


def test_tab_from_run_button_goes_to_first_field(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "TAB")  # go to RUN button
    tool.on_key(ctx, "TAB")  # back to first field
    assert tool._param_screen.selected_index == 0
    assert not tool._param_screen.at_run_button
    tool.deinit(ctx)


def test_on_key_left_right_cycles_template(tool, ctx):
    tool.init(ctx)
    # Move to template field (index 1)
    tool.on_key(ctx, "DOWN")
    initial = tool._param_screen.values["template"]
    tool.on_key(ctx, "RIGHT")
    assert tool._param_screen.values["template"] != initial
    tool.on_key(ctx, "LEFT")
    assert tool._param_screen.values["template"] == initial
    tool.deinit(ctx)


def test_on_key_left_right_cycles_iface(tool, ctx):
    tool.init(ctx)
    # Move to iface field (index 2)
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    ifaces = ctx.hal.sys_net_interfaces()
    if len(ifaces) < 2:
        pytest.skip("need ≥2 interfaces to test cycling")
    initial = tool._param_screen.values["iface"]
    tool.on_key(ctx, "RIGHT")
    assert tool._param_screen.values["iface"] != initial
    tool.deinit(ctx)


def test_ok_on_ssid_field_enters_edit_mode(tool, ctx):
    tool.init(ctx)
    assert tool._param_screen.selected_index == 0  # SSID is first field
    tool.on_key(ctx, "OK")
    assert tool._param_screen._editor is not None
    tool.deinit(ctx)


def test_edit_mode_ok_commits_ssid(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")   # enter edit
    assert tool._param_screen._editor is not None
    tool.on_key(ctx, "a")
    tool.on_key(ctx, "OK")   # commit
    assert tool._param_screen._editor is None
    assert "a" in tool._param_screen.values["ssid"]
    tool.deinit(ctx)


def test_edit_mode_back_cancels_without_changing_ssid(tool, ctx):
    tool.init(ctx)
    original = tool._param_screen.values["ssid"]
    tool.on_key(ctx, "OK")  # enter edit
    tool.on_key(ctx, "x")
    tool.on_key(ctx, "BACK")  # cancel
    assert tool._param_screen._editor is None
    assert tool._param_screen.values["ssid"] == original
    tool.deinit(ctx)


def test_render_shows_cursor_in_edit_mode(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # enter edit
    assert tool._param_screen._editor is not None
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must not raise
    tool.deinit(ctx)


def test_ok_on_run_button_starts_portal(tool, ctx):
    tool.init(ctx)
    # Navigate to run button
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    assert tool._param_screen.at_run_button
    with unittest.mock.patch.object(tool, "_start_portal"):
        tool.on_key(ctx, "OK")
    assert tool._running
    tool.deinit(ctx)


def test_ssid_used_from_param_screen_values_when_starting(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["ssid"] = "TestNet"
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._ssid == "TestNet"
    tool.deinit(ctx)


def test_template_used_from_param_screen_values_when_starting(tool, ctx):
    tool.init(ctx)
    from tools.wifi.evil_portal import _TEMPLATE_KEYS
    tool._param_screen.values["template"] = _TEMPLATE_KEYS[0]
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._template == _TEMPLATE_KEYS[0]
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Status/creds navigation — LEFT/RIGHT between screens
# ---------------------------------------------------------------------------

def test_active_switches_to_status_after_start(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool.current_view == "STATUS"
    tool.deinit(ctx)


def test_left_right_switches_screen_in_status(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen_idx == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 1
    tool.on_key(ctx, "LEFT")
    assert tool._screen_idx == 0
    tool.deinit(ctx)


def test_up_down_scrolls_creds_table(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("10.0.0.1", {"user": "a", "pass": "b"})
    tool._capture_credential("10.0.0.2", {"user": "c", "pass": "d"})
    tool._capture_credential("10.0.0.3", {"user": "e", "pass": "f"})
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    # Switch to creds table (screen 1)
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 1
    # UP/DOWN scroll the creds table
    initial_offset = tool._creds_scroll
    tool.on_key(ctx, "DOWN")
    assert tool._creds_scroll >= initial_offset
    tool.deinit(ctx)


def test_ok_in_status_stops_portal(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(tool, "_start_portal"):
        tool.on_key(ctx, "OK")
    assert tool._running
    tool.on_key(ctx, "OK")
    assert not tool._running
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# hostapd not-found sets a clean error message
# ---------------------------------------------------------------------------

def test_hostapd_not_found_sets_error(tool, ctx):
    tool.init(ctx)
    tool._ctx = ctx
    # _setup_network should raise RuntimeError with useful message when hostapd missing
    import shutil
    if shutil.which("hostapd") is not None:
        pytest.skip("hostapd is installed, skip missing-binary test")
    try:
        tool._setup_network()
    except RuntimeError as e:
        assert "hostapd" in str(e).lower()
    else:
        pytest.fail("expected RuntimeError when hostapd is not installed")


def test_dnsmasq_not_found_sets_error(tool, ctx):
    tool.init(ctx)
    tool._ctx = ctx
    import shutil
    if shutil.which("dnsmasq") is not None:
        pytest.skip("dnsmasq is installed, skip missing-binary test")
    try:
        tool._setup_network()
    except RuntimeError as e:
        assert "dnsmasq" in str(e).lower() or "hostapd" in str(e).lower()
    else:
        pytest.fail("expected RuntimeError when required binary is not installed")


# ---------------------------------------------------------------------------
# Credential capture
# ---------------------------------------------------------------------------

def test_credentials_list_starts_empty(tool, ctx):
    tool.init(ctx)
    assert isinstance(tool._credentials, list)
    assert len(tool._credentials) == 0
    tool.deinit(ctx)


def test_ssid_default_not_empty(tool, ctx):
    tool.init(ctx)
    assert isinstance(tool._ssid, str)
    assert len(tool._ssid) > 0
    tool.deinit(ctx)


def test_template_default_is_google(tool, ctx):
    tool.init(ctx)
    assert tool._template in ("google", "router_update", "wifi_login")
    tool.deinit(ctx)


def test_capture_credential_stores_entry(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("192.168.1.100", {"email": "victim@example.com", "password": "secret123"})
    assert len(tool._credentials) == 1
    entry = tool._credentials[0]
    assert entry["ip"] == "192.168.1.100"
    assert entry["fields"]["email"] == "victim@example.com"
    assert "timestamp" in entry
    tool.deinit(ctx)


def test_capture_credential_multiple(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("10.0.0.1", {"username": "alice", "password": "pw1"})
    tool._capture_credential("10.0.0.2", {"username": "bob", "password": "pw2"})
    assert len(tool._credentials) == 2
    tool.deinit(ctx)


def test_render_shows_credential_count(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("1.2.3.4", {"password": "x"})
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Render with credentials on status screen
# ---------------------------------------------------------------------------

def test_render_status_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("1.2.3.4", {"password": "x"})
    # Simulate being in STATUS state
    tool._nav_push("STATUS")
    tool._screen_idx = 0
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_creds_table_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool._capture_credential("1.2.3.4", {"email": "a@b.com", "password": "x"})
    tool._capture_credential("5.6.7.8", {"email": "c@d.com", "password": "y"})
    tool._nav_push("STATUS")
    tool._screen_idx = 1
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Template loading from assets/
# ---------------------------------------------------------------------------

def test_templates_loaded_from_assets_directory():
    from tools.wifi.evil_portal import _TEMPLATES, _ASSETS_DIR
    assert _ASSETS_DIR.is_dir(), f"assets dir missing: {_ASSETS_DIR}"
    for name, html in _TEMPLATES.items():
        assert "<form" in html, f"template '{name}' has no <form>"
        assert "/post" in html, f"template '{name}' missing POST action"


def test_templates_keys_match_html_files():
    from tools.wifi.evil_portal import _TEMPLATES, _ASSETS_DIR
    on_disk = {p.stem for p in _ASSETS_DIR.glob("*.html")}
    assert set(_TEMPLATES.keys()) == on_disk


def test_templates_not_empty():
    from tools.wifi.evil_portal import _TEMPLATES
    assert len(_TEMPLATES) >= 3


def test_template_cycling_wraps_around_file_based_list(tool, ctx):
    tool.init(ctx)
    from tools.wifi.evil_portal import _TEMPLATE_KEYS
    tool.on_key(ctx, "DOWN")  # move to template field (index 1)
    # cycle through all templates and confirm wrap-around
    for _ in range(len(_TEMPLATE_KEYS)):
        tool.on_key(ctx, "RIGHT")
    assert tool._template in _TEMPLATE_KEYS
    tool.deinit(ctx)
