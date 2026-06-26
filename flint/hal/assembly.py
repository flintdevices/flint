"""HAL assembly — builds sub-HAL dicts for CompositeHAL.

build_mock_subhals()  → all Mock* implementations
build_real_subhals()  → Real* where available; explicit mock stubs where hardware
                        is still pending implementation (marked with comments).
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flint.hal.capabilities import DeviceCapabilities

_log = logging.getLogger(__name__)


def build_mock_subhals() -> dict:
    from flint.hal.mock.wifi    import MockWifiHAL
    from flint.hal.mock.bt      import MockBtHAL
    from flint.hal.mock.ir      import MockIrHAL
    from flint.hal.mock.storage import MockStorageHAL
    from flint.hal.mock.sys_    import MockSysHAL
    from flint.hal.mock.hid     import MockHidHAL
    from flint.hal.mock.rf      import MockRfHAL
    from flint.hal.mock.nfc     import MockNfcHAL
    from flint.hal.mock.lora    import MockLoraHAL
    from flint.hal.mock.nrf24   import MockNrf24HAL

    return dict(
        wifi    = MockWifiHAL(),
        bt      = MockBtHAL(),
        ir      = MockIrHAL(),
        storage = MockStorageHAL(),
        sys     = MockSysHAL(),
        hid     = MockHidHAL(),
        rf      = MockRfHAL(),
        nfc     = MockNfcHAL(),
        lora    = MockLoraHAL(),
        nrf24   = MockNrf24HAL(),
    )


def build_real_subhals(profile) -> dict:
    """Assemble real sub-HALs directed by a BoardProfile.

    Sub-HALs that are still mock-pending are listed explicitly so they
    are impossible to miss when real hardware support is added.
    """
    from flint.hal.real.wifi    import RealWifiHAL
    from flint.hal.real.bt      import RealBtHAL
    from flint.hal.real.hid     import RealHidHAL
    from flint.hal.real.sys_    import RealSysHAL
    from flint.hal.real.rf      import RealRfHAL
    from flint.hal.real.nfc     import RealNfcHAL
    from flint.hal.real.lora    import RealLoraHAL
    from flint.hal.real.storage import RealStorageHAL
    from flint.hal.mock.ir      import MockIrHAL
    from flint.hal.mock.rf      import MockRfHAL
    from flint.hal.mock.nfc     import MockNfcHAL
    from flint.hal.mock.lora    import MockLoraHAL
    from flint.hal.mock.nrf24   import MockNrf24HAL

    from flint.core.hw_config import HwConfigStore
    from flint.hal.boards.profile import GpsPins as _GpsPins

    hw_cfg = HwConfigStore.load()

    sys_hal = RealSysHAL()

    # IR: select sub-HAL based on hw_config
    ir_slot = hw_cfg.ir
    if ir_slot.source == "onboard" and profile.ir_pins is not None:
        from flint.hal.real.ir import RealIrHAL
        ir_hal: MockIrHAL = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")  # type: ignore[assignment]
    elif ir_slot.source == "external" and ir_slot.pins:
        from flint.hal.real.ir import RealIrHAL
        ir_hal = RealIrHAL(tx_dev="/dev/lirc0", rx_dev="/dev/lirc1")  # type: ignore[assignment]
    else:
        ir_hal = MockIrHAL()

    # GPS pins: prefer hw_config external override, else use board onboard
    gps_slot = hw_cfg.gps
    if gps_slot.source == "external" and gps_slot.pins:
        resolved_gps_pins = _GpsPins(**gps_slot.pins)
    elif gps_slot.source == "onboard" and profile.gps_pins is not None:
        resolved_gps_pins = profile.gps_pins
    else:
        resolved_gps_pins = profile.gps_pins  # None or board default

    # RF, NFC, LoRa: route through pinmap guards so missing-pin boards get a
    # clear warning and a mock fallback rather than an opaque AttributeError
    # at first hardware access (see BoardProfile.real_*_hal() in profile.py).
    if profile.rf_pins is not None:
        rf_hal: MockRfHAL = RealRfHAL(exec_fn=sys_hal.exec, pins=profile.rf_pins)  # type: ignore[assignment]
    else:
        _log.warning("RF pinmap not configured for this board — using mock RF HAL")
        rf_hal = MockRfHAL()

    if profile.nfc_pins is not None:
        nfc_hal: MockNfcHAL = RealNfcHAL(pins=profile.nfc_pins)  # type: ignore[assignment]
    else:
        _log.warning("NFC pinmap not configured for this board — using mock NFC HAL")
        nfc_hal = MockNfcHAL()

    if profile.lora_pins is not None:
        lora_hal: MockLoraHAL = RealLoraHAL(pins=profile.lora_pins, gps_pins=resolved_gps_pins)  # type: ignore[assignment]
    else:
        _log.warning("LoRa pinmap not configured for this board — using mock LoRa HAL")
        lora_hal = MockLoraHAL()

    return dict(
        wifi    = RealWifiHAL(exec_fn=sys_hal.exec),
        bt      = RealBtHAL(exec_fn=sys_hal.exec),
        ir      = ir_hal,
        storage = RealStorageHAL(),
        sys     = sys_hal,
        hid     = RealHidHAL(),
        rf      = rf_hal,
        nfc     = nfc_hal,
        lora    = lora_hal,
        nrf24   = MockNrf24HAL(),    # PENDING: requires nRF24L01+ SPI wiring
    )


def mock_caps(target: str) -> "DeviceCapabilities":
    from flint.hal.capabilities import DeviceCapabilities
    try:
        from flint.hal.boards import select_board
        base = select_board(target).capabilities
    except ValueError:
        from flint.config import DISPLAY_WIDTH, DISPLAY_HEIGHT
        return DeviceCapabilities(
            has_keyboard=False,
            display_width=DISPLAY_WIDTH,
            display_height=DISPLAY_HEIGHT,
            has_monitor_mode=True,
            has_csi=True,
        )
    return DeviceCapabilities(
        has_keyboard=base.has_keyboard,
        display_width=base.display_width,
        display_height=base.display_height,
        pixel_format=base.pixel_format,
        display_refresh_interval_ms=base.display_refresh_interval_ms,
        has_monitor_mode=True,
        has_csi=True,
        web_scale=base.web_scale,
    )


def build_real_caps(wifi_hal, profile: "Any") -> "DeviceCapabilities":
    """Compute DeviceCapabilities for real hardware by probing the WiFi HAL."""
    from flint.hal.capabilities import DeviceCapabilities
    base = profile.capabilities

    try:
        has_monitor = wifi_hal.monitor_iface() is not None
    except Exception:
        has_monitor = False

    try:
        has_csi = wifi_hal.csi_available()
    except Exception:
        has_csi = False

    return DeviceCapabilities(
        has_keyboard=base.has_keyboard,
        display_width=base.display_width,
        display_height=base.display_height,
        pixel_format=base.pixel_format,
        display_refresh_interval_ms=base.display_refresh_interval_ms,
        has_dpad=base.has_dpad,
        soft_key_count=base.soft_key_count,
        has_monitor_mode=has_monitor,
        has_csi=has_csi,
        web_scale=base.web_scale,
    )
