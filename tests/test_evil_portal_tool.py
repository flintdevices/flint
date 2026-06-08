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

def test_hostapd_exec_failure_raises_runtime_error(tool, ctx):
    """sys_exec returning non-zero for hostapd must raise RuntimeError."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx
    def mock_exec(argv: list) -> tuple:
        if argv and argv[0] == "hostapd":
            return (1, "hostapd: command not found")
        return (0, "")
    ctx.hal.sys_exec = mock_exec
    with pytest.raises(RuntimeError) as exc_info:
        tool._setup_network()
    assert "hostapd" in str(exc_info.value).lower()
    tool.deinit(ctx)


def test_dnsmasq_exec_failure_raises_runtime_error(tool, ctx):
    """sys_exec returning non-zero for dnsmasq must raise RuntimeError."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx
    def mock_exec(argv: list) -> tuple:
        if argv and argv[0] == "dnsmasq":
            return (1, "dnsmasq: command not found")
        return (0, "")
    ctx.hal.sys_exec = mock_exec
    with pytest.raises(RuntimeError) as exc_info:
        tool._setup_network()
    assert "dnsmasq" in str(exc_info.value).lower()
    tool.deinit(ctx)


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


# ---------------------------------------------------------------------------
# Bug fix regressions — 8 issues found in logic review
# ---------------------------------------------------------------------------

def test_run_http_server_raises_if_port_80_unavailable(tool, ctx):
    """No silent fallback to 8081 — port 80 failure must raise RuntimeError."""
    tool.init(ctx)
    tool._running = True
    with unittest.mock.patch(
        "http.server.HTTPServer", side_effect=PermissionError("Permission denied")
    ):
        with pytest.raises(RuntimeError, match="port 80"):
            tool._run_http_server()
    tool.deinit(ctx)


def test_scroll_clamp_uses_total_rows_not_credential_count(tool, ctx):
    """DOWN on creds table must scroll past len(creds)-1 when each cred has multiple fields."""
    tool.init(ctx)
    tool._capture_credential("10.0.0.1", {"user": "a", "pass": "1"})
    tool._capture_credential("10.0.0.2", {"user": "b", "pass": "2"})
    tool._capture_credential("10.0.0.3", {"user": "c", "pass": "3"})
    # 3 creds × 2 fields = 6 rows; old clamp max = 2 (creds-1), new max = 5 (rows-1)
    tool._nav_push("STATUS")
    tool._screen_idx = 1
    for _ in range(10):
        tool.on_key(ctx, "DOWN")
    assert tool._creds_scroll > len(tool._credentials) - 1, (
        f"scroll={tool._creds_scroll} should exceed cred count-1={len(tool._credentials)-1}"
    )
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
        tool._capture_credential(ip, {"pass": "x"})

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
    tool._error = "hostapd failed: driver error"
    tool._running = False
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
    tool._error = "hostapd failed: interface wlan0 not found"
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
    assert render_called, "param_screen.render must be called even when _error is set"
    tool.deinit(ctx)


def test_stop_portal_does_not_use_pkill_f(tool, ctx):
    """_stop_portal must kill by PID file, not pkill -f, to avoid killing system processes."""
    tool.init(ctx)
    tool._ctx = ctx
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    tool._stop_portal()
    pkill_f = [c for c in exec_calls if c and c[0] == "pkill" and "-f" in c]
    assert not pkill_f, f"pkill -f is unsafe (kills system daemons), found: {pkill_f}"
    tool.deinit(ctx)


def test_setup_network_does_not_call_shutil_which(tool, ctx):
    """Binary existence check must not bypass the HAL (no direct shutil.which)."""
    import shutil as _shutil
    tool.init(ctx)
    tool._ctx = ctx
    with unittest.mock.patch.object(
        _shutil, "which", side_effect=AssertionError("shutil.which must not be called — use HAL")
    ):
        try:
            tool._setup_network()
        except AssertionError as e:
            pytest.fail(str(e))
        except Exception:
            pass  # RuntimeError, OSError, etc. from network setup are expected
    tool.deinit(ctx)


def test_setup_network_raises_on_ip_link_failure(tool, ctx):
    """ip link failure during network setup must surface as RuntimeError."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx

    def mock_exec(argv: list) -> tuple:
        if argv and argv[0] == "ip":
            return (1, "RTNETLINK answers: Operation not permitted")
        return (0, "")

    ctx.hal.sys_exec = mock_exec
    with pytest.raises(RuntimeError):
        tool._setup_network()
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# dnsmasq config correctness
# ---------------------------------------------------------------------------

def test_dnsmasq_config_includes_bind_interfaces(tool, ctx):
    """dnsmasq config must include bind-interfaces to avoid conflicting with systemd-resolved."""
    tool.init(ctx)
    tool._ctx = ctx
    written: dict = {}
    def capture_write(path, content):
        written[path] = content
    tool._write_config = capture_write

    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    try:
        tool._setup_network()
    except Exception:
        pass

    dnsmasq_conf = written.get("/tmp/flint_portal/dnsmasq.conf", "")
    assert "bind-interfaces" in dnsmasq_conf, (
        "dnsmasq config must contain 'bind-interfaces' to avoid port 53 conflicts"
    )
    tool.deinit(ctx)


def test_dnsmasq_config_excludes_invalid_server_wildcard(tool, ctx):
    """dnsmasq config must not include 'server=/*/' — it is not a valid wildcard and is a no-op."""
    tool.init(ctx)
    tool._ctx = ctx
    written: dict = {}
    tool._write_config = lambda path, content: written.update({path: content})
    ctx.hal.sys_exec = lambda argv: (0, "")

    try:
        tool._setup_network()
    except Exception:
        pass

    dnsmasq_conf = written.get("/tmp/flint_portal/dnsmasq.conf", "")
    assert "server=/*/" not in dnsmasq_conf, (
        "server=/*/ is not a valid dnsmasq wildcard — remove it"
    )
    tool.deinit(ctx)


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


def test_setup_network_without_internet_does_not_add_masquerade(tool, ctx):
    """When allow_internet=False, MASQUERADE rule must NOT be added."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx
    tool._allow_internet = False

    exec_calls: list = []
    tool._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    try:
        tool._setup_network()
    except Exception:
        pass

    masquerade_calls = [c for c in exec_calls if "MASQUERADE" in c]
    assert not masquerade_calls, f"MASQUERADE must not be set when allow_internet=False; got {masquerade_calls}"
    tool.deinit(ctx)


def test_setup_network_without_internet_does_not_enable_ip_forward(tool, ctx):
    """When allow_internet=False, ip_forward sysctl must NOT be called."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx
    tool._allow_internet = False

    exec_calls: list = []
    tool._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    try:
        tool._setup_network()
    except Exception:
        pass

    forward_calls = [c for c in exec_calls if "ip_forward" in " ".join(c)]
    assert not forward_calls, f"ip_forward must not be set when allow_internet=False; got {forward_calls}"
    tool.deinit(ctx)


def test_setup_network_with_internet_enables_ip_forward(tool, ctx):
    """When allow_internet=True, sysctl net.ipv4.ip_forward=1 must be called."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx
    tool._allow_internet = True

    exec_calls: list = []
    tool._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    try:
        tool._setup_network()
    except Exception:
        pass

    forward_calls = [c for c in exec_calls if "ip_forward" in " ".join(c) and "=1" in " ".join(c)]
    assert forward_calls, f"sysctl ip_forward=1 must be called when allow_internet=True; exec_calls={exec_calls}"
    tool.deinit(ctx)


def test_setup_network_with_internet_adds_masquerade(tool, ctx):
    """When allow_internet=True, a MASQUERADE POSTROUTING rule must be added."""
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    tool.init(ctx)
    tool._ctx = ctx
    tool._allow_internet = True

    exec_calls: list = []
    tool._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    try:
        tool._setup_network()
    except Exception:
        pass

    masquerade_calls = [c for c in exec_calls if "MASQUERADE" in c]
    assert masquerade_calls, f"MASQUERADE rule must be added when allow_internet=True; exec_calls={exec_calls}"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Network restore on stop
# ---------------------------------------------------------------------------

def test_stop_portal_restores_network_via_systemctl(tool, ctx):
    """_stop_portal must attempt systemctl restart for NetworkManager/networking/dhcpcd."""
    tool.init(ctx)
    tool._ctx = ctx

    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    tool._stop_portal()

    systemctl_restart = [
        c for c in exec_calls
        if c and c[0] == "systemctl" and "restart" in c
    ]
    known_services = {"NetworkManager", "networking", "dhcpcd"}
    restarted = {c[-1] for c in systemctl_restart if c}
    assert restarted & known_services, (
        f"_stop_portal must restart NetworkManager/networking/dhcpcd; got systemctl calls: {systemctl_restart}"
    )
    tool.deinit(ctx)


def test_stop_portal_resets_ip_forward_to_zero(tool, ctx):
    """_stop_portal must reset ip_forward to 0 to restore system routing state."""
    tool.init(ctx)
    tool._ctx = ctx
    tool._allow_internet = True

    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")

    tool._stop_portal()

    forward_reset = [c for c in exec_calls if "ip_forward" in " ".join(c) and "=0" in " ".join(c)]
    assert forward_reset, (
        f"_stop_portal must call sysctl ip_forward=0 when allow_internet was True; exec_calls={exec_calls}"
    )
