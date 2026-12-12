"""Tests for build_real_subhals(): graceful degradation when board pinmaps are
None, and honoring the hw_config.json source (onboard/custom/none) the user
picked in the settings screens (ADR-0030)."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import json
from unittest.mock import MagicMock, patch

import pytest


def _stub_profile(*, rf_pins=None, nfc_pins=None, lora_pins=None, ir_pins=None, gps_pins=None):
    from flint.hal.boards.profile import BoardProfile
    from flint.hal.capabilities import DeviceCapabilities
    from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
    return BoardProfile(
        capabilities=DeviceCapabilities(
            has_keyboard=True,
            display_width=DISPLAY_WIDTH,
            display_height=DISPLAY_HEIGHT,
        ),
        ir_pins=ir_pins,
        gps_pins=gps_pins,
        rf_pins=rf_pins,
        nfc_pins=nfc_pins,
        lora_pins=lora_pins,
    )


def _patch_real_constructors():
    """Context manager that patches real sub-HAL constructors so no hardware is needed."""
    mock_sys_inst = MagicMock()
    return [
        patch("flint.hal.real.wifi.RealWifiHAL", return_value=MagicMock()),
        patch("flint.hal.real.bt.RealBtHAL",     return_value=MagicMock()),
        patch("flint.hal.real.hid.RealHidHAL",   return_value=MagicMock()),
        patch("flint.hal.real.sys_.RealSysHAL",  return_value=mock_sys_inst),
        patch("flint.hal.real.storage.RealStorageHAL", return_value=MagicMock()),
    ]


@pytest.fixture(autouse=True)
def _isolated_hw_config(tmp_path, monkeypatch):
    """Every test in this file must use its own hw_config.json, not the
    developer's real ~/.flint/hw_config.json — build_real_subhals() now
    actually reads it (that was the bug), so leaking the real file here
    would make these tests depend on whatever is on the machine running them."""
    monkeypatch.setattr("flint.core.hw_config._config_path", lambda: tmp_path / "hw_config.json")
    return tmp_path


def _write_hw_config(tmp_path, **slots):
    path = tmp_path / "hw_config.json"
    data = {name: {"source": source, "pins": pins} for name, (source, pins) in slots.items()}
    path.write_text(json.dumps(data))


def test_build_real_subhals_all_pins_none_uses_mocks():
    """When all SPI/GPIO pinmaps are None, RF, NFC and LoRa must be Mock* instances."""
    from flint.hal.mock.rf   import MockRfHAL
    from flint.hal.mock.nfc  import MockNfcHAL
    from flint.hal.mock.lora import MockLoraHAL

    profile = _stub_profile()  # all pins=None

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4]:
        from flint.hal.assembly import build_real_subhals
        result = build_real_subhals(profile)

    assert isinstance(result["rf"],   MockRfHAL),   "rf should fall back to MockRfHAL"
    assert isinstance(result["nfc"],  MockNfcHAL),  "nfc should fall back to MockNfcHAL"
    assert isinstance(result["lora"], MockLoraHAL), "lora should fall back to MockLoraHAL"


def test_build_real_subhals_with_pins_uses_real_hals():
    """With board pinmaps present and no hw_config.json yet, load_or_default()
    defaults every slot with a pinmap to "onboard" — so the real HAL
    constructors are called without any manual settings-screen step."""
    from flint.hal.boards.profile import RfPins, NfcPins, LoraPins

    rf_pins   = RfPins(spi_bus=0, spi_dev=0, cs_pin=14, sw0_pin=23, g0_pin=26)
    nfc_pins  = NfcPins(spi_bus=0, spi_dev=1, cs_pin=3, irq_pin=2)
    lora_pins = LoraPins(spi_bus=0, spi_dev=0, nss_pin=14, rst_pin=11, irq_pin=2, busy_pin=3, i2c_bus=None)

    profile = _stub_profile(rf_pins=rf_pins, nfc_pins=nfc_pins, lora_pins=lora_pins)

    mock_rf_inst   = MagicMock()
    mock_nfc_inst  = MagicMock()
    mock_lora_inst = MagicMock()

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4], \
         patch("flint.hal.real.rf.RealRfHAL",     return_value=mock_rf_inst)   as p_rf, \
         patch("flint.hal.real.nfc.RealNfcHAL",   return_value=mock_nfc_inst)  as p_nfc, \
         patch("flint.hal.real.lora.RealLoraHAL", return_value=mock_lora_inst) as p_lora:

        from flint.hal.assembly import build_real_subhals
        result = build_real_subhals(profile)

    p_rf.assert_called_once()
    p_nfc.assert_called_once()
    p_lora.assert_called_once()
    assert result["rf"]   is mock_rf_inst
    assert result["nfc"]  is mock_nfc_inst
    assert result["lora"] is mock_lora_inst
    assert p_rf.call_args.kwargs["pins"]   is rf_pins
    assert p_nfc.call_args.kwargs["pins"]  is nfc_pins
    assert p_lora.call_args.kwargs["pins"] is lora_pins


def test_build_real_subhals_honors_none_source_even_with_board_pins(tmp_path):
    """The core bug this fixes: previously RF/NFC/LoRa ignored hw_config.json
    entirely and always went real whenever the board profile had a pinmap.
    Explicitly choosing "None" in the settings screen must now force a mock,
    even though the board profile (and thus the "onboard" cap) is available."""
    from flint.hal.boards.profile import RfPins, NfcPins, LoraPins
    from flint.hal.mock.rf   import MockRfHAL
    from flint.hal.mock.nfc  import MockNfcHAL
    from flint.hal.mock.lora import MockLoraHAL

    rf_pins   = RfPins(spi_bus=0, spi_dev=0, cs_pin=14, sw0_pin=23, g0_pin=26)
    nfc_pins  = NfcPins(spi_bus=0, spi_dev=1, cs_pin=3, irq_pin=2)
    lora_pins = LoraPins(spi_bus=0, spi_dev=0, nss_pin=14, rst_pin=11, irq_pin=2, busy_pin=3, i2c_bus=None)
    profile = _stub_profile(rf_pins=rf_pins, nfc_pins=nfc_pins, lora_pins=lora_pins)

    _write_hw_config(
        tmp_path,
        ir=("none", {}), gps=("none", {}),
        rf=("none", {}), nfc=("none", {}), lora=("none", {}),
    )

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4]:
        from flint.hal.assembly import build_real_subhals
        result = build_real_subhals(profile)

    assert isinstance(result["rf"],   MockRfHAL)
    assert isinstance(result["nfc"],  MockNfcHAL)
    assert isinstance(result["lora"], MockLoraHAL)


def test_build_real_subhals_custom_source_overrides_board_pins(tmp_path):
    """"Custom" (external) with user-typed GPIO/bus numbers must reach the real
    HAL constructor with those numbers — not the board's own pinmap — while
    keeping the board's non-editable transport descriptor (spi_mode, overlay,
    power_strategy, …), since the Custom form never collects those."""
    from flint.hal.boards.profile import RfPins

    board_rf_pins = RfPins(
        spi_bus=0, spi_dev=1, cs_pin=-1, sw0_pin=14, g0_pin=15,
        spi_mode=0, spi_speed_hz=500_000, power_strategy="cc1101_nfc", ext5v=True,
    )
    profile = _stub_profile(rf_pins=board_rf_pins)

    _write_hw_config(
        tmp_path,
        ir=("none", {}), gps=("none", {}),
        rf=("external", {"spi_bus": 0, "spi_dev": 9, "cs_pin": 7, "sw0_pin": 99, "g0_pin": 98}),
        nfc=("none", {}), lora=("none", {}),
    )

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4], \
         patch("flint.hal.real.rf.RealRfHAL", return_value=MagicMock()) as p_rf:
        from flint.hal.assembly import build_real_subhals
        build_real_subhals(profile)

    used_pins = p_rf.call_args.kwargs["pins"]
    assert used_pins.spi_dev == 9
    assert used_pins.cs_pin == 7
    assert used_pins.sw0_pin == 99
    assert used_pins.g0_pin == 98
    # non-editable descriptor fields still come from the board, since Custom
    # never collects them:
    assert used_pins.power_strategy == "cc1101_nfc"
    assert used_pins.spi_speed_hz == 500_000


def test_build_real_subhals_rf_and_nfc_share_gpio_and_ext5v():
    """RF and NFC both drive GPIO26 POWER_EN via the same Cc1101NfcPower
    strategy. Building each real HAL with its own private LinuxGpio was
    found (SP3 Passo 1 device validation, 2026-09-25) to raise
    `OSError: [Errno 16] Device or resource busy` the moment both are used
    in the same process — libgpiod line requests are exclusive per offset.
    assembly.py must hand both RealRfHAL and RealNfcHAL the SAME gpio/ext5v
    adapter instances so the second bring-up releases-then-reclaims the
    line instead of contending for it."""
    from flint.hal.boards.profile import RfPins, NfcPins

    rf_pins  = RfPins(spi_bus=0, spi_dev=1, cs_pin=-1, sw0_pin=14, g0_pin=15, power_strategy="cc1101_nfc")
    nfc_pins = NfcPins(spi_bus=0, spi_dev=2, cs_pin=-1, irq_pin=23, power_strategy="cc1101_nfc")
    profile = _stub_profile(rf_pins=rf_pins, nfc_pins=nfc_pins)

    captured: dict = {}

    def _capture_rf(*args, **kwargs):
        captured["rf_gpio"] = kwargs.get("gpio")
        captured["rf_ext5v"] = kwargs.get("ext5v")
        return MagicMock()

    def _capture_nfc(*args, **kwargs):
        captured["nfc_gpio"] = kwargs.get("gpio")
        captured["nfc_ext5v"] = kwargs.get("ext5v")
        return MagicMock()

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4], \
         patch("flint.hal.real.rf.RealRfHAL", side_effect=_capture_rf), \
         patch("flint.hal.real.nfc.RealNfcHAL", side_effect=_capture_nfc), \
         patch("flint.hal.real.lora.RealLoraHAL", return_value=MagicMock()):

        from flint.hal.assembly import build_real_subhals
        build_real_subhals(profile)

    assert captured["rf_gpio"] is not None
    assert captured["rf_gpio"] is captured["nfc_gpio"]
    assert captured["rf_ext5v"] is not None
    assert captured["rf_ext5v"] is captured["nfc_ext5v"]


def test_build_real_subhals_rpi3b_does_not_raise():
    """Selecting real HAL for RPI3B (all pins None) must not raise — it degrades to mocks."""
    profile = _stub_profile()  # mirrors RPI3B_PROFILE: all pins None

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4]:
        from flint.hal.assembly import build_real_subhals
        result = build_real_subhals(profile)  # must not raise

    assert "rf" in result
    assert "nfc" in result
    assert "lora" in result


def test_build_real_subhals_nrf24_reports_unavailable():
    """Issue #117: real assembly must not hand out MockNrf24HAL's fabricated
    scan data on real hardware — no nRF24L01+ driver exists yet."""
    profile = _stub_profile()

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4]:
        from flint.hal.assembly import build_real_subhals
        result = build_real_subhals(profile)

    assert result["nrf24"].capabilities() == {"has_nrf24": False}


def test_build_real_subhals_logs_warning_when_pins_none(caplog):
    """Missing pinmaps must produce warning log entries, not silent failures."""
    import logging
    profile = _stub_profile()  # all pins None

    patches = _patch_real_constructors()
    with patches[0], patches[1], patches[2], patches[3], patches[4]:
        from flint.hal.assembly import build_real_subhals
        with caplog.at_level(logging.WARNING, logger="flint.hal.assembly"):
            build_real_subhals(profile)

    messages = caplog.text
    assert "RF not configured" in messages
    assert "NFC not configured" in messages
    assert "LoRa not configured" in messages
