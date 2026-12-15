import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
from unittest.mock import mock_open, patch

import pytest

from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


def _is_abstract(name: str) -> bool:
    attr = inspect.getattr_static(FlintHAL, name)
    return getattr(attr, "__isabstractmethod__", False)


def test_sys_temp_celsius_is_abstract():
    assert hasattr(FlintHAL, "sys_temp_celsius")
    assert _is_abstract("sys_temp_celsius")


def test_sys_disk_gb_is_abstract():
    assert hasattr(FlintHAL, "sys_disk_gb")
    assert _is_abstract("sys_disk_gb")


def test_sys_uptime_seconds_is_abstract():
    assert hasattr(FlintHAL, "sys_uptime_seconds")
    assert _is_abstract("sys_uptime_seconds")


def test_sys_load_avg_is_abstract():
    assert hasattr(FlintHAL, "sys_load_avg")
    assert _is_abstract("sys_load_avg")


def test_sys_net_rates_is_abstract():
    assert hasattr(FlintHAL, "sys_net_rates")
    assert _is_abstract("sys_net_rates")


def test_sys_iface_ips_is_abstract():
    assert hasattr(FlintHAL, "sys_iface_ips")
    assert _is_abstract("sys_iface_ips")


def test_mock_sys_temp_celsius_returns_float():
    hal = get_hal()
    result = hal.sys_temp_celsius()
    assert isinstance(result, float)
    assert 0.0 <= result <= 120.0


def test_mock_sys_disk_gb_returns_tuple():
    hal = get_hal()
    used, free, total = hal.sys_disk_gb()
    assert isinstance(used, float)
    assert isinstance(free, float)
    assert isinstance(total, float)
    assert total > 0
    assert used + free <= total + 0.1  # allow rounding


def test_mock_sys_uptime_seconds_returns_positive_int():
    hal = get_hal()
    result = hal.sys_uptime_seconds()
    assert isinstance(result, int)
    assert result > 0


def test_mock_sys_load_avg_returns_float():
    hal = get_hal()
    result = hal.sys_load_avg()
    assert isinstance(result, float)
    assert result >= 0.0


def test_mock_sys_net_rates_returns_dict():
    hal = get_hal()
    result = hal.sys_net_rates()
    assert isinstance(result, dict)
    assert len(result) > 0
    for iface, (rx, tx) in result.items():
        assert isinstance(iface, str)
        assert isinstance(rx, int)
        assert isinstance(tx, int)
        assert rx >= 0
        assert tx >= 0


def test_mock_sys_iface_ips_returns_list():
    hal = get_hal()
    result = hal.sys_iface_ips()
    assert isinstance(result, list)
    assert len(result) > 0
    for iface, ip in result:
        assert isinstance(iface, str)
        assert isinstance(ip, str)
        assert "." in ip  # basic IPv4 sanity


def test_sys_mem_total_mb_is_abstract():
    assert hasattr(FlintHAL, "sys_mem_total_mb")
    assert _is_abstract("sys_mem_total_mb")


def test_mock_sys_mem_total_mb_returns_positive_int():
    hal = get_hal()
    result = hal.sys_mem_total_mb()
    assert isinstance(result, int)
    assert result > 0


def test_mock_mem_used_does_not_exceed_total():
    hal = get_hal()
    used  = hal.sys_memory_mb()
    total = hal.sys_mem_total_mb()
    assert used <= total


def test_sys_backlight_is_abstract():
    assert hasattr(FlintHAL, "sys_backlight")
    assert _is_abstract("sys_backlight")


def test_mock_sys_backlight_is_callable():
    hal = get_hal()
    hal.sys_backlight(75)  # must not raise


def test_mock_sys_backlight_accepts_zero():
    hal = get_hal()
    hal.sys_backlight(0)


def test_mock_sys_backlight_accepts_max():
    hal = get_hal()
    hal.sys_backlight(100)


def test_real_sys_backlight_writes_level_to_sysfs():
    from flint.hal.real.sys_ import RealSysHAL
    sys_hal = RealSysHAL()
    m = mock_open()
    with patch("builtins.open", m):
        sys_hal.backlight(75)
    m.assert_called_once_with("/sys/class/backlight/backlight/brightness", "w")
    m().write.assert_called_once_with("75")


def test_real_sys_backlight_clamps_above_100():
    from flint.hal.real.sys_ import RealSysHAL
    sys_hal = RealSysHAL()
    m = mock_open()
    with patch("builtins.open", m):
        sys_hal.backlight(150)
    m().write.assert_called_once_with("100")


def test_real_sys_backlight_clamps_below_zero():
    from flint.hal.real.sys_ import RealSysHAL
    sys_hal = RealSysHAL()
    m = mock_open()
    with patch("builtins.open", m):
        sys_hal.backlight(-10)
    m().write.assert_called_once_with("0")


def test_real_sys_backlight_silences_oserror():
    from flint.hal.real.sys_ import RealSysHAL
    sys_hal = RealSysHAL()
    with patch("builtins.open", side_effect=OSError("no device")):
        sys_hal.backlight(50)  # must not raise


def test_sys_reboot_is_abstract():
    assert hasattr(FlintHAL, "sys_reboot")
    assert _is_abstract("sys_reboot")


def test_mock_sys_reboot_records_request_without_rebooting():
    from flint.hal.mock.sys_ import MockSysHAL

    hal = MockSysHAL()
    hal.reboot()
    hal.reboot()

    assert hal.reboot_calls == 2


def test_real_sys_reboot_runs_systemctl_reboot():
    from flint.hal.real.sys_ import RealSysHAL

    calls = []
    hal = RealSysHAL()
    with patch.object(hal, "exec", lambda argv: calls.append(argv) or (0, "")):
        hal.reboot()

    assert calls == [["systemctl", "reboot"]]


def test_real_sys_reboot_raises_when_systemctl_fails():
    from flint.core.errors import FlintHWUnavailableError
    from flint.hal.real.sys_ import RealSysHAL

    hal = RealSysHAL()
    with patch.object(hal, "exec", lambda argv: (1, "polkit denied")):
        with pytest.raises(FlintHWUnavailableError, match="polkit denied"):
            hal.reboot()


def test_cpu_percent_state_is_per_instance():
    """Two RealSysHAL instances must not share delta state."""
    from flint.hal.real.sys_ import RealSysHAL
    from unittest.mock import mock_open, patch

    data = iter([
        "cpu  1000 2000 3000 4000 5000 6000 7000\n",
        "cpu  1100 2100 3100 4100 5100 6100 7100\n",
    ])

    def _mock_open(*args, **kwargs):
        return mock_open(read_data=next(data))()

    a = RealSysHAL()
    b = RealSysHAL()
    with patch("builtins.open", side_effect=_mock_open):
        assert a.cpu_percent() == 0.0   # primes a's snapshot
        # b must NOT see a's snapshot — its first call returns cold-start 0.0
        assert b.cpu_percent() == 0.0
    assert not hasattr(RealSysHAL, "_prev_cpu")  # no class/global leakage
