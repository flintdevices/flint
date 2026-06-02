import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
import pytest
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL


# ------------------------------------------------------------------ #
# Abstract contract                                                    #
# ------------------------------------------------------------------ #

def test_lora_capabilities_on_base():
    assert hasattr(FlintHAL, "lora_capabilities")
    assert getattr(inspect.getattr_static(FlintHAL, "lora_capabilities"), "__isabstractmethod__", False)


def test_lora_configure_on_base():
    assert hasattr(FlintHAL, "lora_configure")
    assert getattr(inspect.getattr_static(FlintHAL, "lora_configure"), "__isabstractmethod__", False)


def test_lora_send_on_base():
    assert hasattr(FlintHAL, "lora_send")
    assert getattr(inspect.getattr_static(FlintHAL, "lora_send"), "__isabstractmethod__", False)


def test_lora_receive_on_base():
    assert hasattr(FlintHAL, "lora_receive")
    assert getattr(inspect.getattr_static(FlintHAL, "lora_receive"), "__isabstractmethod__", False)


def test_gps_read_on_base():
    assert hasattr(FlintHAL, "gps_read")
    assert getattr(inspect.getattr_static(FlintHAL, "gps_read"), "__isabstractmethod__", False)


# ------------------------------------------------------------------ #
# Mock returns expected schema                                         #
# ------------------------------------------------------------------ #

@pytest.fixture
def hal():
    return get_hal()


def test_mock_lora_capabilities_schema(hal):
    caps = hal.lora_capabilities()
    assert isinstance(caps, dict)
    assert "has_lora" in caps
    assert "has_gps" in caps
    assert "freq_min_mhz" in caps
    assert "freq_max_mhz" in caps
    assert caps["has_lora"] is True
    assert caps["has_gps"] is True
    assert caps["freq_min_mhz"] < caps["freq_max_mhz"]


def test_mock_lora_configure_does_not_raise(hal):
    hal.lora_configure(915.0, sf=9, bw_khz=125.0, cr=5, tx_power=14)


def test_mock_lora_send_does_not_raise(hal):
    hal.lora_configure(915.0)
    hal.lora_send(b"hello world")


def test_mock_lora_receive_returns_packet(hal):
    hal.lora_configure(915.0)
    pkt = hal.lora_receive(timeout_s=1.0)
    assert pkt is not None
    assert isinstance(pkt, dict)
    assert "payload" in pkt
    assert "rssi" in pkt
    assert "snr" in pkt
    assert "freq_error_hz" in pkt
    assert isinstance(pkt["payload"], bytes)
    assert len(pkt["payload"]) > 0
    assert isinstance(pkt["rssi"], int)
    assert isinstance(pkt["snr"], float)


def test_mock_lora_receive_cycles_packets(hal):
    hal.lora_configure(915.0)
    packets = [hal.lora_receive(timeout_s=1.0) for _ in range(4)]
    assert all(p is not None for p in packets)
    # should cycle through mock data, not always the same
    payloads = [p["payload"] for p in packets]
    assert len(set(payloads)) > 1


def test_mock_gps_read_returns_fix(hal):
    fix = hal.gps_read(timeout_s=5.0)
    assert fix is not None
    assert isinstance(fix, dict)
    assert "lat" in fix
    assert "lon" in fix
    assert "alt_m" in fix
    assert "satellites" in fix
    assert "hdop" in fix
    assert "speed_kmh" in fix
    assert isinstance(fix["lat"], float)
    assert isinstance(fix["lon"], float)
    assert fix["satellites"] > 0
