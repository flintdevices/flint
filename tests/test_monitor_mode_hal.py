import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import pytest
from flint.hal.factory import get_hal


@pytest.fixture
def hal():
    return get_hal()


def test_mock_monitor_iface_returns_string(hal):
    iface = hal.wifi_monitor_iface()
    assert isinstance(iface, str)
    assert len(iface) > 0


def test_mock_nexmon_installed_true(hal):
    assert hal.wifi_nexmon_installed() is True


def test_mock_nexmon_active_false(hal):
    assert hal.wifi_nexmon_active() is False


def test_mock_nexmon_swap_noop(hal):
    hal.wifi_nexmon_swap(True)   # should not raise
    hal.wifi_nexmon_swap(False)  # should not raise


def test_mock_csi_available_true(hal):
    assert hal.wifi_csi_available() is True


def test_mock_hal_capabilities_has_monitor_mode():
    hal = get_hal()
    caps = hal.capabilities()
    assert caps.has_monitor_mode is True


def test_mock_hal_capabilities_has_csi():
    hal = get_hal()
    caps = hal.capabilities()
    assert caps.has_csi is True


def test_mock_csi_capture_emits_samples(hal):
    samples = []
    stop = threading.Event()

    def on_sample(s):
        samples.append(s)
        if len(samples) >= 3:
            stop.set()

    t = threading.Thread(
        target=hal.wifi_csi_capture,
        args=("wlan0mon", on_sample, stop.is_set),
        daemon=True,
    )
    t.start()
    t.join(timeout=3.0)

    assert len(samples) >= 3
    s = samples[0]
    assert "timestamp" in s
    assert "rssi" in s
    assert "amplitudes" in s
    assert "phases" in s
    assert "num_subcarriers" in s
    assert len(s["amplitudes"]) == s["num_subcarriers"]
    assert len(s["phases"]) == s["num_subcarriers"]
