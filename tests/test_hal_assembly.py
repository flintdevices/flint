"""Tests for build_real_subhals() graceful degradation when board pinmaps are None."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

from unittest.mock import MagicMock, patch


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
    """When pinmaps are present, the real HAL constructors are called."""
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
    assert "RF pinmap" in messages
    assert "NFC pinmap" in messages
    assert "LoRa pinmap" in messages
