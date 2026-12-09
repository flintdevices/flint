import os
os.environ["FLINT_MOCK_HAL"] = "1"

import inspect
from flint.hal.factory import get_hal
from flint.hal.base import FlintHAL

_SIGNAL_KEYS = {"freq_hz", "protocol", "preset", "key", "bit_len", "te", "data", "manufacturer"}


def test_rf_capabilities_abstract_on_base():
    assert hasattr(FlintHAL, "rf_capabilities")
    assert getattr(inspect.getattr_static(FlintHAL, "rf_capabilities"), "__isabstractmethod__", False)


def test_rf_scan_freq_abstract_on_base():
    assert hasattr(FlintHAL, "rf_scan_freq")
    assert getattr(inspect.getattr_static(FlintHAL, "rf_scan_freq"), "__isabstractmethod__", False)


def test_rf_receive_abstract_on_base():
    assert hasattr(FlintHAL, "rf_receive")
    assert getattr(inspect.getattr_static(FlintHAL, "rf_receive"), "__isabstractmethod__", False)


def test_rf_transmit_abstract_on_base():
    assert hasattr(FlintHAL, "rf_transmit")
    assert getattr(inspect.getattr_static(FlintHAL, "rf_transmit"), "__isabstractmethod__", False)


def test_mock_rf_capabilities_schema():
    hal = get_hal()
    caps = hal.rf_capabilities()
    assert isinstance(caps, dict)
    assert "has_cc1101" in caps
    assert "has_sdr" in caps
    assert isinstance(caps["has_cc1101"], bool)
    assert isinstance(caps["has_sdr"], bool)


def test_mock_rf_scan_freq_returns_float_or_none():
    hal = get_hal()
    result = hal.rf_scan_freq(433.92, timeout_s=1.0)
    assert result is None or isinstance(result, float)


def test_mock_rf_scan_freq_returns_valid_mhz():
    hal = get_hal()
    result = hal.rf_scan_freq(433.92, timeout_s=1.0)
    if result is not None:
        assert 280.0 <= result <= 928.0


def test_mock_rf_scan_freq_only_finds_signal_at_its_own_frequency():
    hal = get_hal()
    assert hal.rf_scan_freq(433.92, timeout_s=0.05) == 433.92
    assert hal.rf_scan_freq(315.0, timeout_s=0.05) is None


def test_rf_rssi_at_abstract_on_base():
    assert hasattr(FlintHAL, "rf_rssi_at")
    assert getattr(inspect.getattr_static(FlintHAL, "rf_rssi_at"), "__isabstractmethod__", False)


def test_mock_rf_rssi_at_returns_float():
    hal = get_hal()
    assert isinstance(hal.rf_rssi_at(433.92), float)


def test_mock_rf_rssi_at_peaks_near_the_mock_signal_frequency():
    hal = get_hal()
    peak = hal.rf_rssi_at(433.92)
    off = hal.rf_rssi_at(315.0)
    assert peak > off


def test_mock_rf_receive_returns_dict_or_none():
    hal = get_hal()
    result = hal.rf_receive(433.92, timeout_s=1.0)
    assert result is None or isinstance(result, dict)


def test_mock_rf_receive_signal_has_required_keys():
    hal = get_hal()
    result = hal.rf_receive(433.92, timeout_s=1.0)
    if result is not None:
        assert _SIGNAL_KEYS.issubset(result.keys()), f"Missing keys: {_SIGNAL_KEYS - result.keys()}"


def test_mock_rf_receive_signal_types():
    hal = get_hal()
    result = hal.rf_receive(433.92, timeout_s=1.0)
    if result is not None:
        assert isinstance(result["freq_hz"], int)
        assert isinstance(result["protocol"], str)
        assert isinstance(result["key"], int)
        assert isinstance(result["bit_len"], int)
        assert isinstance(result["data"], str)
        assert isinstance(result["manufacturer"], str)


def test_mock_rf_transmit_does_not_raise():
    hal = get_hal()
    signal = {
        "freq_hz": 433920000,
        "protocol": "RcSwitch",
        "preset": "1",
        "key": 0xA1B2C3,
        "bit_len": 24,
        "te": 350,
        "data": "350 -1050",
        "manufacturer": "Unknown",
    }
    hal.rf_transmit(signal, 433.92)  # must not raise


def test_mock_rf_receive_accepts_an_fsk_preset_without_raising():
    hal = get_hal()
    result = hal.rf_receive(433.92, timeout_s=1.0, preset="fm238")
    assert result is None or isinstance(result, dict)


def test_mock_rf_record_accepts_an_fsk_preset_without_raising():
    hal = get_hal()
    sig = hal.rf_record(433.92, stop=lambda: True, on_pulses=lambda b: None, preset="fm476")
    assert sig is None or isinstance(sig, dict)


def test_rf_record_abstract_on_base():
    assert getattr(inspect.getattr_static(FlintHAL, "rf_record"), "__isabstractmethod__", False)


def test_mock_rf_record_streams_until_stopped():
    hal = get_hal()
    batches = []
    calls = iter([False, False, False, True])
    sig = hal.rf_record(433.92, stop=lambda: next(calls, True), on_pulses=batches.append)
    assert sig is not None
    assert _SIGNAL_KEYS <= set(sig)
    assert sig["protocol"] == "RAW"
    assert len(batches) == 3
    assert [int(x) for x in sig["data"].split()] == [d for b in batches for d in b]
    assert sig["truncated"] is False


def test_mock_rf_record_returns_none_when_stopped_immediately():
    assert get_hal().rf_record(433.92, stop=lambda: True, on_pulses=lambda b: None) is None


def test_mock_rf_record_honours_max_s():
    sig = get_hal().rf_record(433.92, stop=lambda: False, on_pulses=lambda b: None, max_s=0.05)
    assert sig is not None and sig["truncated"] is True
