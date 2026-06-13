import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.hal.factory import get_hal
from flint.core.context import FlintContext
from flint.wifi.evil_portal_runtime import EvilPortalRuntime, EVIL_PORTAL_RUNTIME


@pytest.fixture
def rt():
    r = EvilPortalRuntime.__new__(EvilPortalRuntime)
    r._status_icons = None
    r._running = False
    r._ssid = ""
    r._iface = ""
    r._template_key = ""
    r._template_html = ""
    r._allow_internet = False
    r._credentials = []
    r._error = None
    r._http_server = None
    import threading
    r._lock = threading.Lock()
    return r


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def test_singleton_exists():
    assert EVIL_PORTAL_RUNTIME is not None


def test_should_autostart_returns_false(rt, ctx):
    assert rt.should_autostart(ctx) is False


def test_running_starts_false(rt):
    assert rt.running is False


def test_credentials_starts_empty(rt):
    assert rt.credentials == []


def test_error_starts_none(rt):
    assert rt.error is None


def test_icon_is_wifi_glyph():
    assert EvilPortalRuntime._ICON == chr(0xF1EB)


def test_add_credential_stores_entry(rt, ctx):
    rt.add_credential("192.168.1.100", {"email": "a@b.com", "password": "s3cr3t"}, ctx)
    creds = rt.credentials
    assert len(creds) == 1
    assert creds[0]["ip"] == "192.168.1.100"
    assert creds[0]["fields"]["email"] == "a@b.com"
    assert "timestamp" in creds[0]


def test_add_credential_multiple(rt, ctx):
    rt.add_credential("10.0.0.1", {"user": "alice"}, ctx)
    rt.add_credential("10.0.0.2", {"user": "bob"}, ctx)
    assert len(rt.credentials) == 2


def test_add_credential_concurrent_unique_keys(rt, ctx):
    import threading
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
        rt.add_credential(ip, {"pass": "x"}, ctx)

    threads = [threading.Thread(target=do_capture, args=(f"10.0.0.{i}",)) for i in range(5)]
    for t in threads:
        t.start()
    barrier.wait()
    for t in threads:
        t.join()

    assert len(set(keys)) == len(keys), f"duplicate storage keys: {keys}"


def test_stop_idempotent(rt, ctx):
    rt.stop(ctx)
    rt.stop(ctx)  # must not raise


def test_stop_clears_running(rt, ctx):
    rt._running = True
    rt.stop(ctx)
    assert rt.running is False


def test_stop_does_not_use_pkill_f(rt, ctx):
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    pkill_f = [c for c in exec_calls if c and c[0] == "pkill" and "-f" in c]
    assert not pkill_f, f"pkill -f is unsafe, found: {pkill_f}"


def test_stop_flushes_iptables(rt, ctx):
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    flush = [c for c in exec_calls if "nat" in c and "-F" in c]
    assert flush, f"iptables -t nat -F must be called on stop; got: {exec_calls}"


def test_stop_restores_network_via_systemctl(rt, ctx):
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    restarts = [c for c in exec_calls if c and c[0] == "systemctl" and "restart" in c]
    known = {"NetworkManager", "networking", "dhcpcd"}
    assert {c[-1] for c in restarts} & known, f"must restart network service; got: {exec_calls}"


def test_stop_resets_ip_forward_when_allow_internet(rt, ctx):
    rt._allow_internet = True
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    reset = [c for c in exec_calls if "ip_forward" in " ".join(c) and "=0" in " ".join(c)]
    assert reset, f"sysctl ip_forward=0 must be called; got: {exec_calls}"


def test_stop_does_not_reset_ip_forward_when_no_internet(rt, ctx):
    rt._allow_internet = False
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    reset = [c for c in exec_calls if "ip_forward" in " ".join(c)]
    assert not reset, f"ip_forward must not be touched; got: {exec_calls}"


def test_setup_network_raises_on_hostapd_failure(rt, ctx):
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False

    def mock_exec(argv):
        if argv and argv[0] == "hostapd":
            return (1, "hostapd: command not found")
        return (0, "")

    ctx.hal.sys_exec = mock_exec
    rt._write_config = lambda path, content: None
    with pytest.raises(RuntimeError, match="hostapd"):
        rt._setup_network(ctx)


def test_setup_network_raises_on_dnsmasq_failure(rt, ctx):
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False

    def mock_exec(argv):
        if argv and argv[0] == "dnsmasq":
            return (1, "dnsmasq: not found")
        return (0, "")

    ctx.hal.sys_exec = mock_exec
    rt._write_config = lambda path, content: None
    with pytest.raises(RuntimeError, match="dnsmasq"):
        rt._setup_network(ctx)


def test_setup_network_raises_on_ip_link_failure(rt, ctx):
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False

    def mock_exec(argv):
        if argv and argv[0] == "ip":
            return (1, "RTNETLINK answers: Operation not permitted")
        return (0, "")

    ctx.hal.sys_exec = mock_exec
    rt._write_config = lambda path, content: None
    with pytest.raises(RuntimeError):
        rt._setup_network(ctx)


def test_setup_network_bind_interfaces_in_dnsmasq_conf(rt, ctx):
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False
    written: dict = {}
    rt._write_config = lambda path, content: written.update({path: content})
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        rt._setup_network(ctx)
    except Exception:
        pass
    assert "bind-interfaces" in written.get("/tmp/flint_portal/dnsmasq.conf", "")


def test_setup_network_no_masquerade_without_internet(rt, ctx):
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False
    exec_calls: list = []
    rt._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    try:
        rt._setup_network(ctx)
    except Exception:
        pass
    assert not [c for c in exec_calls if "MASQUERADE" in c]


def test_setup_network_masquerade_with_internet(rt, ctx):
    from pathlib import Path as _Path
    _Path("/tmp/flint_portal").mkdir(parents=True, exist_ok=True)
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = True
    exec_calls: list = []
    rt._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    try:
        rt._setup_network(ctx)
    except Exception:
        pass
    assert [c for c in exec_calls if "MASQUERADE" in c]


def test_start_sets_running_true(rt, ctx):
    import unittest.mock
    with unittest.mock.patch.object(rt, "_start_portal"):
        rt.start(ssid="Net", iface="wlan0", template_key="google",
                 template_html="<html/>", allow_internet=False, ctx=ctx)
    assert rt.running is True


def test_start_stores_ssid_and_iface(rt, ctx):
    import unittest.mock
    with unittest.mock.patch.object(rt, "_start_portal"):
        rt.start(ssid="MyNet", iface="wlan1", template_key="google",
                 template_html="<html/>", allow_internet=False, ctx=ctx)
    assert rt.ssid == "MyNet"
    assert rt.iface == "wlan1"


def test_start_noop_when_already_running(rt, ctx):
    import unittest.mock
    rt._running = True
    rt._ssid = "OldNet"
    with unittest.mock.patch.object(rt, "_start_portal") as mock_sp:
        rt.start(ssid="NewNet", iface="wlan0", template_key="google",
                 template_html="<html/>", allow_internet=False, ctx=ctx)
    mock_sp.assert_not_called()
    assert rt.ssid == "OldNet"
