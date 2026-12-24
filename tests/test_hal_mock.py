import os
from unittest.mock import patch

os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from flint.hal.factory import get_hal


@pytest.fixture
def hal():
    return get_hal()


def test_wifi_scan_returns_list(hal):
    results = hal.wifi_scan()
    assert isinstance(results, list)
    assert len(results) > 0
    ap = results[0]
    assert "ssid" in ap
    assert "bssid" in ap
    assert "rssi" in ap
    assert "channel" in ap
    assert "security" in ap


def test_wifi_monitor_mode_returns_interface_name(hal):
    result = hal.wifi_monitor_mode("wlan0")
    assert result == "wlan0"


def test_bt_scan_returns_list(hal):
    devices = hal.bt_scan()
    assert isinstance(devices, list)
    assert len(devices) > 0
    dev = devices[0]
    assert "name" in dev
    assert "addr" in dev
    assert "rssi" in dev


def test_storage_set_get(hal):
    hal.storage_set(None, "wifi_scan", "test_key", "hello")
    val = hal.storage_get(None, "wifi_scan", "test_key")
    assert val == "hello"


def test_storage_isolation(hal):
    hal.storage_set(None, "tool_a", "key", "a_value")
    hal.storage_set(None, "tool_b", "key", "b_value")
    assert hal.storage_get(None, "tool_a", "key") == "a_value"
    assert hal.storage_get(None, "tool_b", "key") == "b_value"


def test_sys_exec_mock_known_binary_returns_fixture_without_sleeping(hal):
    with patch("time.sleep") as sleep, patch("subprocess.Popen", side_effect=AssertionError) as popen:
        assert hal.sys_exec(["/usr/bin/tshark"]) == (0, "")
    sleep.assert_not_called()
    popen.assert_not_called()


def test_sys_exec_mock_unknown_binary_returns_error_without_running_it(hal):
    with patch("subprocess.Popen", side_effect=AssertionError) as popen:
        code, out = hal.sys_exec(["echo", "hello"])
    popen.assert_not_called()
    assert code == -1
    assert "echo" in out


def test_sys_spawn_mock_unknown_binary_returns_error_without_running_it():
    from flint.hal.mock.sys_ import MockSysHAL
    mock_sys = MockSysHAL()
    lines: list[str] = []
    code = mock_sys.spawn(["echo", "hello"], lines.append, lambda: False)
    assert code != 0, "unknown binary must not succeed via real subprocess"
    assert not any("hello" in line for line in lines), "must not produce real binary output"


def test_sys_memory(hal):
    mb = hal.sys_memory_mb()
    assert isinstance(mb, int)
    assert mb > 0


def test_sys_cpu(hal):
    pct = hal.sys_cpu_percent()
    assert 0.0 <= pct <= 100.0


def test_sys_net_interfaces_returns_list(hal):
    ifaces = hal.sys_net_interfaces()
    assert isinstance(ifaces, list)
    assert len(ifaces) > 0
    assert "lo" not in ifaces
    for name in ifaces:
        assert isinstance(name, str)
        assert len(name) > 0


def test_wifi_interfaces_returns_monitor_capable_ifaces(hal):
    ifaces = hal.wifi_interfaces()
    assert ifaces
    for i in ifaces:
        assert set(i) == {"name", "mode", "usb"}
        assert i["mode"] in ("managed", "monitor")


def test_wifi_interfaces_reflects_monitor_mode_toggle(hal):
    name = hal.wifi_interfaces()[0]["name"]
    hal.wifi_monitor_mode(name)
    assert {i["name"]: i["mode"] for i in hal.wifi_interfaces()}[name] == "monitor"
    hal.wifi_disable_monitor_mode(name)
    assert {i["name"]: i["mode"] for i in hal.wifi_interfaces()}[name] == "managed"
