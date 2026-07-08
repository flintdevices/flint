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
    ctx.hal.sys_exec = lambda argv: (0, "")
    rt.stop(ctx)
    rt.stop(ctx)  # must not raise


def test_kill_by_pidfile_waits_for_process_exit(rt, ctx, tmp_path, monkeypatch):
    """Regression: killing by pidfile must wait for the process to actually
    exit before returning, or a quick stop+restart races the old process's
    shutdown and the new one hits "Address already in use" — confirmed on
    hardware with dnsmasq."""
    monkeypatch.setattr(
        "flint.wifi.evil_portal_runtime.time.sleep", lambda s: None
    )
    pidfile = tmp_path / "test.pid"
    pidfile.write_text("12345")
    poll_results = iter([(0, ""), (0, ""), (1, "")])  # alive, alive, gone
    calls: list = []

    def fake_exec(argv):
        calls.append(list(argv))
        if argv[:2] == ["kill", "-0"]:
            return next(poll_results)
        return (0, "")

    ctx.hal.sys_exec = fake_exec
    rt._kill_by_pidfile(str(pidfile), ctx)

    poll_calls = [c for c in calls if c[:2] == ["kill", "-0"]]
    assert len(poll_calls) == 3, f"must poll until the process actually exits; got: {calls}"
    assert not pidfile.exists()


def test_kill_by_pidfile_escalates_to_sigkill_if_process_never_exits(rt, ctx, tmp_path, monkeypatch):
    monkeypatch.setattr(
        "flint.wifi.evil_portal_runtime.time.sleep", lambda s: None
    )
    pidfile = tmp_path / "test.pid"
    pidfile.write_text("12345")
    calls: list = []

    def fake_exec(argv):
        calls.append(list(argv))
        if argv[:2] == ["kill", "-0"]:
            return (0, "")  # always alive
        return (0, "")

    ctx.hal.sys_exec = fake_exec
    rt._kill_by_pidfile(str(pidfile), ctx)

    assert ["kill", "-9", "12345"] in calls, f"must escalate to SIGKILL; got: {calls}"


def test_stop_clears_running(rt, ctx):
    rt._running = True
    ctx.hal.sys_exec = lambda argv: (0, "")
    rt.stop(ctx)
    assert rt.running is False


def test_stop_does_not_use_pkill_f(rt, ctx):
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    pkill_f = [c for c in exec_calls if c and c[0] == "pkill" and "-f" in c]
    assert not pkill_f, f"pkill -f is unsafe, found: {pkill_f}"


def test_stop_flushes_iptables(rt, ctx):
    calls: list = []
    ctx.hal.wifi_nat_down = lambda: calls.append("nat_down")
    ctx.hal.sys_exec = lambda argv: (0, "")
    rt.stop(ctx)
    assert "nat_down" in calls, "wifi_nat_down must be called on stop"


def test_stop_restores_network_via_systemctl(rt, ctx):
    exec_calls: list = []
    ctx.hal.sys_exec = lambda argv: exec_calls.append(list(argv)) or (0, "")
    rt.stop(ctx)
    restarts = [c for c in exec_calls if "systemctl" in c and "restart" in c]
    known = {"NetworkManager", "networking", "dhcpcd"}
    assert {c[-1] for c in restarts} & known, f"must restart network service; got: {exec_calls}"


def test_stop_resets_ip_forward_when_allow_internet(rt, ctx):
    rt._allow_internet = True
    calls: list = []
    ctx.hal.wifi_nat_down = lambda: calls.append("nat_down")
    ctx.hal.sys_exec = lambda argv: (0, "")
    rt.stop(ctx)
    assert "nat_down" in calls, "wifi_nat_down (which resets ip_forward) must be called"


def test_stop_calls_wifi_nat_down_regardless_of_allow_internet(rt, ctx):
    rt._allow_internet = False
    calls: list = []
    ctx.hal.wifi_nat_down = lambda: calls.append("nat_down")
    ctx.hal.sys_exec = lambda argv: (0, "")
    rt.stop(ctx)
    assert "nat_down" in calls, "wifi_nat_down must be called even without internet"


def test_start_portal_tears_down_network_on_setup_failure(rt, ctx):
    """Regression: if _setup_network fails partway through (e.g. hostapd
    starts fine but dnsmasq fails), the failure path must still kill any
    started daemons, release the AP interface, and hand the network stack
    back — not just call wifi_nat_down() and leave hostapd/NetworkManager
    in a broken state. Confirmed on hardware: dnsmasq failing after hostapd
    succeeded left an orphaned hostapd process and NetworkManager stopped,
    with no working WiFi until manually recovered."""
    rt._iface = "wlan0"
    rt._ssid = "TestNet"
    rt._allow_internet = False
    calls: list = []
    rt._setup_network = lambda ctx: (_ for _ in ()).throw(RuntimeError("dnsmasq failed"))
    ctx.hal.wifi_ap_down = lambda iface: calls.append(("ap_down", iface))
    ctx.hal.wifi_nat_down = lambda: calls.append(("nat_down",))
    ctx.hal.sys_exec = lambda argv: calls.append(("sys_exec", list(argv))) or (0, "")

    rt._start_portal(ctx)

    assert rt.error == "dnsmasq failed"
    assert ("ap_down", "wlan0") in calls, "must release the AP interface on setup failure"
    assert ("nat_down",) in calls, "must reset NAT/ip_forward on setup failure"
    restarts = [c for c in calls if c[0] == "sys_exec" and "systemctl" in c[1] and "restart" in c[1]]
    assert restarts, "must restart the network stack on setup failure, or WiFi stays broken"


def test_setup_network_raises_on_hostapd_failure(rt, ctx):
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
    from flint.core.errors import FlintHWUnavailableError
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False

    ctx.hal.wifi_ap_up = lambda iface, cidr: (_ for _ in ()).throw(FlintHWUnavailableError("RTNETLINK"))
    rt._write_config = lambda path, content: None
    ctx.hal.sys_exec = lambda argv: (0, "")
    with pytest.raises(FlintHWUnavailableError):
        rt._setup_network(ctx)


def test_setup_network_bind_interfaces_in_dnsmasq_conf(rt, ctx):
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


def test_setup_network_stops_network_manager_before_ap_up(rt, ctx):
    """Regression: NetworkManager must be stopped (via sudo, authorized by the
    flint-network sudoers entry) before hostapd claims the interface, or it
    races hostapd for control of the nl80211 socket and hostapd intermittently
    fails with "nl80211: deinit ifname=<iface>"."""
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False
    events: list = []
    rt._write_config = lambda path, content: None
    ctx.hal.wifi_ap_up = lambda iface, cidr: events.append(("ap_up", iface))
    ctx.hal.sys_exec = lambda argv: events.append(("sys_exec", list(argv))) or (0, "")
    try:
        rt._setup_network(ctx)
    except Exception:
        pass

    stop_events = [
        e for e in events
        if e[0] == "sys_exec" and "systemctl" in e[1] and "stop" in e[1]
    ]
    known = {"NetworkManager", "networking", "dhcpcd"}
    assert {e[1][-1] for e in stop_events} & known, (
        f"must stop a network service before claiming the interface; got: {events}"
    )
    assert stop_events[0][1][0] == "sudo", "systemctl stop requires sudo (flint-network sudoers)"

    ap_up_events = [e for e in events if e[0] == "ap_up"]
    assert ap_up_events, "wifi_ap_up must be called"
    assert events.index(stop_events[0]) < events.index(ap_up_events[0]), (
        "NetworkManager must be stopped before ap_up claims the interface"
    )


def test_setup_network_calls_wifi_nat_up_regardless_of_internet(rt, ctx):
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = False
    calls: list = []
    rt._write_config = lambda path, content: None
    ctx.hal.wifi_nat_up = lambda iface: calls.append("nat_up")
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        rt._setup_network(ctx)
    except Exception:
        pass
    assert "nat_up" in calls, "wifi_nat_up must be called regardless of allow_internet"


def test_setup_network_calls_wifi_nat_up_with_internet(rt, ctx):
    rt._ssid = "TestNet"
    rt._iface = "wlan0"
    rt._allow_internet = True
    calls: list = []
    rt._write_config = lambda path, content: None
    ctx.hal.wifi_nat_up = lambda iface: calls.append("nat_up")
    ctx.hal.sys_exec = lambda argv: (0, "")
    try:
        rt._setup_network(ctx)
    except Exception:
        pass
    assert "nat_up" in calls, "wifi_nat_up must be called when internet is allowed"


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
