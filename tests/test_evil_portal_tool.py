import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time
import unittest.mock
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from flint.wifi.evil_portal_runtime import EVIL_PORTAL_RUNTIME


@pytest.fixture(autouse=True)
def reset_runtime():
    """Reset the process-wide singleton between tests."""
    EVIL_PORTAL_RUNTIME._running = False
    EVIL_PORTAL_RUNTIME._ssid = ""
    EVIL_PORTAL_RUNTIME._iface = ""
    EVIL_PORTAL_RUNTIME._template_key = ""
    EVIL_PORTAL_RUNTIME._template_html = ""
    EVIL_PORTAL_RUNTIME._allow_internet = False
    EVIL_PORTAL_RUNTIME._credentials = []
    EVIL_PORTAL_RUNTIME._error = None
    EVIL_PORTAL_RUNTIME._http_server = None
    yield
    EVIL_PORTAL_RUNTIME._running = False
    if EVIL_PORTAL_RUNTIME._http_server is not None:
        try:
            EVIL_PORTAL_RUNTIME._http_server.server_close()
        except Exception:
            pass
        EVIL_PORTAL_RUNTIME._http_server = None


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
    assert not EVIL_PORTAL_RUNTIME.running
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
    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "TAB")
    assert tool._param_screen.selected_index == 0
    assert not tool._param_screen.at_run_button
    tool.deinit(ctx)


def test_on_key_left_right_cycles_template(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "DOWN")
    initial = tool._param_screen.values["template"]
    tool.on_key(ctx, "RIGHT")
    assert tool._param_screen.values["template"] != initial
    tool.on_key(ctx, "LEFT")
    assert tool._param_screen.values["template"] == initial
    tool.deinit(ctx)


def test_on_key_left_right_cycles_iface(tool, ctx):
    tool.init(ctx)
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
    assert tool._param_screen.selected_index == 0
    tool.on_key(ctx, "OK")
    assert tool._param_screen._editor is not None
    tool.deinit(ctx)


def test_edit_mode_ok_commits_ssid(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool._param_screen._editor is not None
    tool.on_key(ctx, "a")
    tool.on_key(ctx, "OK")
    assert tool._param_screen._editor is None
    assert "a" in tool._param_screen.values["ssid"]
    tool.deinit(ctx)


def test_edit_mode_back_cancels_without_changing_ssid(tool, ctx):
    tool.init(ctx)
    original = tool._param_screen.values["ssid"]
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "x")
    tool.on_key(ctx, "BACK")
    assert tool._param_screen._editor is None
    assert tool._param_screen.values["ssid"] == original
    tool.deinit(ctx)


def test_render_shows_cursor_in_edit_mode(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert tool._param_screen._editor is not None
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_ok_on_run_button_starts_portal(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    assert tool._param_screen.at_run_button
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        mock_start.side_effect = lambda **kw: setattr(EVIL_PORTAL_RUNTIME, "_running", True)
        tool.on_key(ctx, "OK")
    assert EVIL_PORTAL_RUNTIME.running
    tool.deinit(ctx)


def test_ssid_used_from_param_screen_values_when_starting(tool, ctx):
    tool.init(ctx)
    tool._param_screen.values["ssid"] = "TestNet"
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        captured: dict = {}
        def capture(**kw):
            captured.update(kw)
            EVIL_PORTAL_RUNTIME._running = True
        mock_start.side_effect = capture
        tool.on_key(ctx, "OK")
    assert captured.get("ssid") == "TestNet"
    tool.deinit(ctx)


def test_template_used_from_param_screen_values_when_starting(tool, ctx):
    tool.init(ctx)
    from tools.wifi.evil_portal import _TEMPLATE_KEYS
    tool._param_screen.values["template"] = _TEMPLATE_KEYS[0]
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        captured: dict = {}
        def capture(**kw):
            captured.update(kw)
            EVIL_PORTAL_RUNTIME._running = True
        mock_start.side_effect = capture
        tool.on_key(ctx, "OK")
    assert captured.get("template_key") == _TEMPLATE_KEYS[0]
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Status/creds navigation — LEFT/RIGHT between screens
# ---------------------------------------------------------------------------

def test_active_switches_to_status_after_start(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        mock_start.side_effect = lambda **kw: setattr(EVIL_PORTAL_RUNTIME, "_running", True)
        tool.on_key(ctx, "OK")
    assert tool.current_view == "STATUS"
    tool.deinit(ctx)


def test_left_right_switches_screen_in_status(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        mock_start.side_effect = lambda **kw: setattr(EVIL_PORTAL_RUNTIME, "_running", True)
        tool.on_key(ctx, "OK")
    assert tool._screen_idx == 0
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 1
    tool.on_key(ctx, "LEFT")
    assert tool._screen_idx == 0
    tool.deinit(ctx)


def test_up_down_scrolls_creds_table(tool, ctx):
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.1", {"user": "a", "pass": "b"}, ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.2", {"user": "c", "pass": "d"}, ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.3", {"user": "e", "pass": "f"}, ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        mock_start.side_effect = lambda **kw: setattr(EVIL_PORTAL_RUNTIME, "_running", True)
        tool.on_key(ctx, "OK")
    tool.on_key(ctx, "RIGHT")
    assert tool._screen_idx == 1
    initial_offset = tool._creds_scroll
    tool.on_key(ctx, "DOWN")
    assert tool._creds_scroll >= initial_offset
    tool.deinit(ctx)


def test_ok_in_status_stops_portal(tool, ctx):
    tool.init(ctx)
    for _ in range(4):
        tool.on_key(ctx, "DOWN")
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        mock_start.side_effect = lambda **kw: setattr(EVIL_PORTAL_RUNTIME, "_running", True)
        tool.on_key(ctx, "OK")
    assert EVIL_PORTAL_RUNTIME.running
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "stop") as mock_stop:
        tool.on_key(ctx, "OK")
    mock_stop.assert_called_once()
    tool.deinit(ctx)


def test_back_in_status_keeps_portal_running(tool, ctx):
    """BACK in STATUS must exit the screen WITHOUT stopping the portal."""
    EVIL_PORTAL_RUNTIME._running = True
    tool._nav_init("STATUS")
    tool.on_key(ctx, "BACK")
    assert EVIL_PORTAL_RUNTIME.running is True, "portal must still be running after BACK"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Credential capture
# ---------------------------------------------------------------------------

def test_credentials_list_starts_empty(tool, ctx):
    tool.init(ctx)
    assert EVIL_PORTAL_RUNTIME.credentials == []
    tool.deinit(ctx)


def test_capture_credential_stores_entry(tool, ctx):
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential(
        "192.168.1.100", {"email": "victim@example.com", "password": "secret123"}, ctx
    )
    creds = EVIL_PORTAL_RUNTIME.credentials
    assert len(creds) == 1
    assert creds[0]["ip"] == "192.168.1.100"
    assert creds[0]["fields"]["email"] == "victim@example.com"
    assert "timestamp" in creds[0]
    tool.deinit(ctx)


def test_capture_credential_multiple(tool, ctx):
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.1", {"username": "alice", "password": "pw1"}, ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.2", {"username": "bob", "password": "pw2"}, ctx)
    assert len(EVIL_PORTAL_RUNTIME.credentials) == 2
    tool.deinit(ctx)


def test_render_shows_credential_count(tool, ctx):
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential("1.2.3.4", {"password": "x"}, ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Render with credentials on status screen
# ---------------------------------------------------------------------------

def test_render_status_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential("1.2.3.4", {"password": "x"}, ctx)
    tool._nav_push("STATUS")
    tool._screen_idx = 0
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_creds_table_screen_does_not_raise(tool, ctx):
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential("1.2.3.4", {"email": "a@b.com", "password": "x"}, ctx)
    EVIL_PORTAL_RUNTIME.add_credential("5.6.7.8", {"email": "c@d.com", "password": "y"}, ctx)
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
    tool.on_key(ctx, "DOWN")
    for _ in range(len(_TEMPLATE_KEYS)):
        tool.on_key(ctx, "RIGHT")
    assert tool._param_screen.values["template"] in _TEMPLATE_KEYS
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Bug fix regressions — delegated to runtime
# ---------------------------------------------------------------------------

def test_run_http_server_raises_if_port_80_unavailable(tool, ctx):
    """No silent fallback to 8081 — port 80 failure must raise RuntimeError."""
    EVIL_PORTAL_RUNTIME._template_html = "<html/>"
    EVIL_PORTAL_RUNTIME._running = True
    with unittest.mock.patch(
        "http.server.HTTPServer", side_effect=PermissionError("Permission denied")
    ):
        with pytest.raises(RuntimeError, match="port 80"):
            EVIL_PORTAL_RUNTIME._run_http_server(ctx)
    EVIL_PORTAL_RUNTIME._running = False


def test_scroll_clamp_uses_total_rows_not_credential_count(tool, ctx):
    """DOWN on creds table must scroll past len(creds)-1 when each cred has multiple fields."""
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.1", {"user": "a", "pass": "1"}, ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.2", {"user": "b", "pass": "2"}, ctx)
    EVIL_PORTAL_RUNTIME.add_credential("10.0.0.3", {"user": "c", "pass": "3"}, ctx)
    tool._nav_push("STATUS")
    tool._screen_idx = 1
    for _ in range(10):
        tool.on_key(ctx, "DOWN")
    creds = EVIL_PORTAL_RUNTIME.credentials
    assert tool._creds_scroll > len(creds) - 1
    tool.deinit(ctx)


def test_capture_credential_concurrent_unique_keys(tool, ctx):
    """Concurrent captures must not collide on the same storage key."""
    tool.init(ctx)
    keys: list = []
    keys_lock = threading.Lock()
    original_set = ctx.hal.storage_set

    def tracking_set(c, tid, key, val):
        with keys_lock:
            keys.append(key)
        return original_set(c, tid, key, val)

    ctx.hal.storage_set = tracking_set
    barrier = threading.Barrier(6)

    def do_capture(ip: str) -> None:
        barrier.wait()
        EVIL_PORTAL_RUNTIME.add_credential(ip, {"pass": "x"}, ctx)

    threads = [threading.Thread(target=do_capture, args=(f"10.0.0.{i}",)) for i in range(5)]
    for t in threads:
        t.start()
    barrier.wait()
    for t in threads:
        t.join()

    assert len(set(keys)) == len(keys), f"duplicate storage keys: {keys}"
    tool.deinit(ctx)


def test_render_status_main_shows_error_when_present(tool, ctx):
    """Error from failed portal setup must be visible on the STATUS screen."""
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME._error = "hostapd failed: driver error"
    EVIL_PORTAL_RUNTIME._running = False
    tool._nav_push("STATUS")
    tool._screen_idx = 0
    drawn: list = []
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    with unittest.mock.patch.object(
        draw, "text", side_effect=lambda *a, **kw: drawn.append(str(a[1]))
    ):
        tool.render(draw, img)
    error_visible = any(
        "hostapd" in t or "driver" in t or "error" in t.lower() for t in drawn
    )
    assert error_visible, f"Error not shown on STATUS screen. Drawn texts: {drawn}"
    tool.deinit(ctx)


def test_render_config_shows_param_screen_even_when_error_set(tool, ctx):
    """Param screen must remain visible after a failed run so user can fix parameters."""
    tool.init(ctx)
    EVIL_PORTAL_RUNTIME._error = "hostapd failed: interface wlan0 not found"
    render_called: list = []
    original = tool._param_screen.render
    with unittest.mock.patch.object(
        tool._param_screen,
        "render",
        side_effect=lambda *a, **kw: render_called.append(True) or original(*a, **kw),
    ):
        img = Image.new("RGB", (320, 170))
        draw = ScaledDraw(img)
        tool.render(draw, img)
    assert render_called, "param_screen.render must be called even when error is set"
    tool.deinit(ctx)


def test_stop_portal_does_not_use_pkill_f(tool, ctx):
    """stop must kill by PID file, not pkill -f, to avoid killing system processes."""
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    EVIL_PORTAL_RUNTIME.stop(ctx)
    pkill_f = [c for c in exec_calls if c and c[0] == "pkill" and "-f" in c]
    assert not pkill_f, f"pkill -f is unsafe (kills system daemons), found: {pkill_f}"


def test_setup_network_does_not_call_shutil_which(tool, ctx):
    """Binary existence check must not bypass the HAL (no direct shutil.which)."""
    import shutil as _shutil
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: (0, "")
    with unittest.mock.patch.object(
        _shutil, "which", side_effect=AssertionError("shutil.which must not be called — use HAL")
    ):
        try:
            EVIL_PORTAL_RUNTIME._setup_network(ctx)
        except AssertionError as e:
            pytest.fail(str(e))
        except Exception:
            pass


def test_setup_network_raises_on_ip_link_failure(tool, ctx):
    """ip link failure during network setup must surface as error."""
    from flint.core.errors import FlintHWUnavailableError
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False

    ctx.hal.wifi_ap_up = lambda iface, cidr: (_ for _ in ()).throw(FlintHWUnavailableError("RTNETLINK"))
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: (0, "")
    with pytest.raises(FlintHWUnavailableError):
        EVIL_PORTAL_RUNTIME._setup_network(ctx)


# ---------------------------------------------------------------------------
# dnsmasq config correctness
# ---------------------------------------------------------------------------

def test_dnsmasq_config_includes_bind_interfaces(tool, ctx):
    """dnsmasq config must include bind-interfaces to avoid conflicting with systemd-resolved."""
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False
    written: dict = {}
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: written.update({path: content})
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    dnsmasq_conf = written.get("/tmp/flint_portal/dnsmasq.conf", "")
    assert "bind-interfaces" in dnsmasq_conf, (
        "dnsmasq config must contain 'bind-interfaces' to avoid port 53 conflicts"
    )


def test_dnsmasq_config_uses_writable_lease_file(tool, ctx):
    """Regression: default lease file /var/lib/misc/dnsmasq.leases lives in a
    root-owned directory the unprivileged flint user can't write to —
    confirmed on hardware ("cannot open ... dnsmasq.leases"). Must point to
    the portal's own writable tmp dir instead."""
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False
    written: dict = {}
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: written.update({path: content})
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    dnsmasq_conf = written.get("/tmp/flint_portal/dnsmasq.conf", "")
    assert "dhcp-leasefile=/tmp/flint_portal/" in dnsmasq_conf, (
        f"dnsmasq config must set a writable dhcp-leasefile path; got: {dnsmasq_conf!r}"
    )


def test_dnsmasq_config_excludes_invalid_server_wildcard(tool, ctx):
    """dnsmasq config must not include 'server=/*/' — it is not a valid wildcard."""
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False
    written: dict = {}
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: written.update({path: content})
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    assert "server=/*/" not in written.get("/tmp/flint_portal/dnsmasq.conf", "")


# ---------------------------------------------------------------------------
# allow_internet parameter
# ---------------------------------------------------------------------------

def test_allow_internet_param_exists_in_config_screen(tool, ctx):
    """ParamScreen must expose an allow_internet bool field."""
    tool.init(ctx)
    keys = [p.key for p in tool._param_screen._params]
    assert "allow_internet" in keys, f"allow_internet param missing; got {keys}"
    p = next(p for p in tool._param_screen._params if p.key == "allow_internet")
    assert p.type == "bool"
    assert p.default is False
    tool.deinit(ctx)


def test_setup_network_calls_nat_up_even_without_internet(tool, ctx):
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False
    calls: list = []
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    ctx.hal.wifi_nat_up = lambda iface: calls.append("nat_up")
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    assert "nat_up" in calls, "wifi_nat_up must be called (includes MASQUERADE)"


def test_setup_network_calls_nat_up_ip_forward_even_without_internet(tool, ctx):
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False
    calls: list = []
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    ctx.hal.wifi_nat_up = lambda iface: calls.append("nat_up")
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    assert "nat_up" in calls, "wifi_nat_up must be called even without internet (includes ip_forward)"


def test_setup_network_with_internet_calls_nat_up(tool, ctx):
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = True
    calls: list = []
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    ctx.hal.wifi_nat_up = lambda iface: calls.append("nat_up")
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    assert "nat_up" in calls, "wifi_nat_up must be called (includes ip_forward, MASQUERADE)"


def test_setup_network_with_internet_adds_masquerade(tool, ctx):
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = True
    calls: list = []
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    ctx.hal.wifi_nat_up = lambda iface: calls.append("nat_up")
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    except Exception:
        pass
    assert "nat_up" in calls, "wifi_nat_up must be called (includes MASQUERADE)"


# ---------------------------------------------------------------------------
# Network restore on stop
# ---------------------------------------------------------------------------

def test_stop_portal_restores_network_via_systemctl(tool, ctx):
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    EVIL_PORTAL_RUNTIME.stop(ctx)
    systemctl_restart = [c for c in exec_calls if "systemctl" in c and "restart" in c]
    known_services = {"NetworkManager", "networking", "dhcpcd"}
    restarted = {c[-1] for c in systemctl_restart if c}
    assert restarted & known_services


def test_stop_portal_resets_ip_forward_to_zero(tool, ctx):
    EVIL_PORTAL_RUNTIME._allow_internet = True
    calls: list = []
    ctx.hal.wifi_nat_down = lambda: calls.append("nat_down")
    ctx.hal.sys_exec = lambda argv: (0, "")
    EVIL_PORTAL_RUNTIME.stop(ctx)
    assert "nat_down" in calls, "wifi_nat_down must be called (resets ip_forward)"


# ---------------------------------------------------------------------------
# Persistence tests — portal survives screen exit
# ---------------------------------------------------------------------------

def test_init_navigates_to_status_when_portal_running(tool, ctx):
    """Re-entering the tool while portal is active must land on STATUS."""
    EVIL_PORTAL_RUNTIME._running = True
    tool.init(ctx)
    assert tool.current_view == "STATUS"
    tool.deinit(ctx)


def test_init_navigates_to_config_when_portal_stopped(tool, ctx):
    """Re-entering the tool while portal is stopped must land on CONFIG."""
    EVIL_PORTAL_RUNTIME._running = False
    tool.init(ctx)
    assert tool.current_view == "CONFIG"
    tool.deinit(ctx)


def test_deinit_does_not_stop_portal(tool, ctx):
    """deinit must be a no-op — portal keeps running after tool screen exit."""
    EVIL_PORTAL_RUNTIME._running = True
    tool.init(ctx)
    tool.deinit(ctx)
    assert EVIL_PORTAL_RUNTIME.running is True, "portal must still be running after deinit"
    EVIL_PORTAL_RUNTIME._running = False


# ---------------------------------------------------------------------------
# hostapd / dnsmasq failure tests
# ---------------------------------------------------------------------------

def test_hostapd_exec_failure_raises_runtime_error(tool, ctx):
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False

    def mock_exec(argv):
        if argv and argv[0] == "hostapd":
            return (1, "hostapd: command not found")
        return (0, "")

    ctx.hal.sys_exec = mock_exec
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    with pytest.raises(RuntimeError) as exc_info:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    assert "hostapd" in str(exc_info.value).lower()


def test_dnsmasq_exec_failure_raises_runtime_error(tool, ctx):
    EVIL_PORTAL_RUNTIME._ssid = "TestNet"
    EVIL_PORTAL_RUNTIME._iface = "wlan0"
    EVIL_PORTAL_RUNTIME._allow_internet = False

    def mock_exec(argv):
        if argv and argv[0] == "dnsmasq":
            return (1, "dnsmasq: command not found")
        return (0, "")

    ctx.hal.sys_exec = mock_exec
    EVIL_PORTAL_RUNTIME._write_config = lambda path, content: None
    with pytest.raises(RuntimeError) as exc_info:
        EVIL_PORTAL_RUNTIME._setup_network(ctx)
    assert "dnsmasq" in str(exc_info.value).lower()


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"ssid", "template", "iface", "allow_internet"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    EVIL_PORTAL_RUNTIME._running = True
    events = []
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start") as mock_start:
        tool.cli_run(ctx, {}, events.append, lambda: False)
    mock_start.assert_not_called()
    assert any("already running" in e["text"] for e in events if e["type"] == "line")


def test_cli_run_starts_portal_with_args(tool, ctx):
    captured: dict = {}

    def fake_start(**kw):
        captured.update(kw)
        EVIL_PORTAL_RUNTIME._running = True
        EVIL_PORTAL_RUNTIME._ssid = kw["ssid"]
        EVIL_PORTAL_RUNTIME._iface = kw["iface"]

    events = []
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start", side_effect=fake_start), \
         unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "stop") as mock_stop:
        tool.cli_run(
            ctx,
            {"ssid": "TestNet", "iface": "wlan1"},
            events.append,
            lambda: True,  # stop immediately, skip the poll loop
        )
    assert captured["ssid"] == "TestNet"
    assert captured["iface"] == "wlan1"
    mock_stop.assert_called_once_with(ctx)
    assert any(e["type"] == "result" for e in events)


def test_cli_run_reports_captured_credentials(tool, ctx, monkeypatch):
    monkeypatch.setattr("tools.wifi.evil_portal.time.sleep", lambda s: None)

    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1  # let the loop run exactly once

    def fake_start(**kw):
        EVIL_PORTAL_RUNTIME._running = True
        EVIL_PORTAL_RUNTIME._credentials = [
            {"timestamp": "t", "ip": "192.168.4.2", "fields": {"password": "hunter2"}},
        ]

    events = []
    with unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "start", side_effect=fake_start), \
         unittest.mock.patch.object(EVIL_PORTAL_RUNTIME, "stop"):
        tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("192.168.4.2" in line and "hunter2" in line for line in lines)
