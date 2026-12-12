"""HAL assembly — builds sub-HAL dicts for CompositeHAL.

build_mock_subhals()  → all Mock* implementations
build_real_subhals()  → Real* where available; explicit mock stubs where hardware
                        is still pending implementation (marked with comments).
"""
from __future__ import annotations

import dataclasses
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flint.hal.capabilities import DeviceCapabilities
    from flint.hal.ports import IrPort, LoraPort, NfcPort, RfPort

_log = logging.getLogger(__name__)


def build_mock_subhals() -> dict:
    from flint.hal.mock.wifi    import MockWifiHAL
    from flint.hal.mock.bt      import MockBtHAL
    from flint.hal.mock.ir      import MockIrHAL
    from flint.hal.mock.sound   import MockSoundHAL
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
        sound   = MockSoundHAL(),
        storage = MockStorageHAL(),
        sys     = MockSysHAL(),
        hid     = MockHidHAL(),
        rf      = MockRfHAL(),
        nfc     = MockNfcHAL(),
        lora    = MockLoraHAL(),
        nrf24   = MockNrf24HAL(),
    )


def _resolve_pins(slot, pins_cls, board_pins):
    """Resolve the Pins dataclass a real sub-HAL should use, honoring the
    hw_config.json source the user actually chose (ADR-0030) instead of
    always trusting the board profile:

    - source == "none"              → None (explicit opt-out; use mock)
    - source == "onboard", has pins → the board's own pinmap
    - source == "external"/"custom" → the board's transport descriptor
                                        (spi_mode, overlay, power_strategy, …)
                                        with the user-typed GPIO/bus numbers
                                        overlaid on top
    - anything else (e.g. onboard requested but board has no pinmap)
                                     → None (mock fallback)
    """
    if slot.source == "none":
        return None
    if slot.source == "external" and slot.pins:
        base: dict = {}
        if board_pins is not None:
            base = {f.name: getattr(board_pins, f.name) for f in dataclasses.fields(board_pins)}
        base.update(slot.pins)
        try:
            return pins_cls(**base)
        except TypeError:
            _log.warning(
                "Invalid Custom pin configuration for %s — falling back to mock",
                pins_cls.__name__,
            )
            return None
    if slot.source == "onboard":
        return board_pins
    return None


def build_real_subhals(profile) -> dict:
    """Assemble real sub-HALs directed by a BoardProfile.

    Sub-HALs that are still mock-pending are listed explicitly so they
    are impossible to miss when real hardware support is added.
    """
    from flint.hal.real.wifi    import RealWifiHAL
    from flint.hal.real.bt      import RealBtHAL
    from flint.hal.real.hid     import RealHidHAL
    from flint.hal.real.sound   import RealSoundHAL
    from flint.hal.real.sys_    import RealSysHAL
    from flint.hal.real.rf      import RealRfHAL
    from flint.hal.real.nfc     import RealNfcHAL
    from flint.hal.real.lora    import RealLoraHAL
    from flint.hal.real.storage import RealStorageHAL
    from flint.hal.real.nrf24   import UnavailableNrf24HAL
    from flint.hal.mock.ir      import MockIrHAL
    from flint.hal.mock.rf      import MockRfHAL
    from flint.hal.mock.nfc     import MockNfcHAL
    from flint.hal.mock.lora    import MockLoraHAL

    from flint.core.hw_config import HwConfigStore
    from flint.hal.boards.profile import GpsPins as _GpsPins, RfPins as _RfPins, NfcPins as _NfcPins, LoraPins as _LoraPins

    hw_cfg = HwConfigStore.load_or_default(profile)

    sys_hal = RealSysHAL()

    # IR: select sub-HAL based on hw_config. Note: unlike RF/NFC/LoRa, the IR
    # GPIO is fixed by a device-tree overlay applied at boot, not something
    # RealIrHAL takes as a constructor argument — ir_slot.pins is informational
    # only (see tools/ir/ir_settings.py help_text).
    ir_slot = hw_cfg.ir
    if ir_slot.source == "onboard" and profile.ir_pins is not None:
        from flint.hal.real.ir import RealIrHAL
        ir_hal: IrPort = RealIrHAL()
    elif ir_slot.source == "external" and ir_slot.pins:
        from flint.hal.real.ir import RealIrHAL
        ir_hal = RealIrHAL()
    else:
        _log.warning("IR not configured for this board — using mock IR HAL (nothing will be transmitted)")
        ir_hal = MockIrHAL()

    # GPS pins: honor hw_config source (onboard/external/none) same as RF/NFC/LoRa below.
    resolved_gps_pins = _resolve_pins(hw_cfg.gps, _GpsPins, profile.gps_pins)

    # RF and NFC share one physical Cap-Bus power domain (GPIO26 POWER_EN +
    # EXT5V) when both are on the CC1101+NFC cap. Each must get the SAME
    # LinuxGpio/Ext5vPower instances — two independent LinuxGpio objects both
    # requesting line 26 raises `OSError: [Errno 16] Device or resource busy`
    # the moment both real HALs are used in one process (confirmed on device,
    # SP3 Passo 1, 2026-09-25); a shared instance releases-then-reclaims the
    # line instead of contending for it.
    from flint.hal.real.ext5v import Ext5vPower
    from flint.hal.real.linux_gpio import LinuxGpio
    shared_gpio = LinuxGpio()
    shared_ext5v = Ext5vPower()

    # RF, NFC, LoRa: honor the hw_config source (onboard/custom/none) the user
    # chose in the settings screens (ADR-0030), with a mock fallback — and a
    # warning — when there is no usable pinmap (missing board profile, "none"
    # selected, or an incomplete Custom form) rather than an opaque
    # AttributeError at first hardware access.
    resolved_rf_pins = _resolve_pins(hw_cfg.rf, _RfPins, profile.rf_pins)
    if resolved_rf_pins is not None:
        rf_hal: RfPort = RealRfHAL(exec_fn=sys_hal.exec, pins=resolved_rf_pins, gpio=shared_gpio, ext5v=shared_ext5v)
    else:
        _log.warning("RF not configured for this board (hw_config source=%r) — using mock RF HAL", hw_cfg.rf.source)
        rf_hal = MockRfHAL()

    resolved_nfc_pins = _resolve_pins(hw_cfg.nfc, _NfcPins, profile.nfc_pins)
    if resolved_nfc_pins is not None:
        # ADR-0028: CC1101 and ST25R3916 share the Cap's power/SPI bus.
        # getattr(..., None) — rf_hal is MockRfHAL when RF resolved to no
        # pins, which has no sleep()/wake(); emulate() treats both as absent.
        nfc_hal: NfcPort = RealNfcHAL(
            pins=resolved_nfc_pins, exec_fn=sys_hal.exec, gpio=shared_gpio, ext5v=shared_ext5v,
            cc1101_sleep=getattr(rf_hal, "sleep", None), cc1101_wake=getattr(rf_hal, "wake", None),
        )
    else:
        _log.warning("NFC not configured for this board (hw_config source=%r) — using mock NFC HAL", hw_cfg.nfc.source)
        nfc_hal = MockNfcHAL()

    resolved_lora_pins = _resolve_pins(hw_cfg.lora, _LoraPins, profile.lora_pins)
    if resolved_lora_pins is not None:
        lora_hal: LoraPort = RealLoraHAL(
            pins=resolved_lora_pins, gps_pins=resolved_gps_pins, gpio=shared_gpio, ext5v=shared_ext5v,
        )
    else:
        _log.warning("LoRa not configured for this board (hw_config source=%r) — using mock LoRa HAL", hw_cfg.lora.source)
        lora_hal = MockLoraHAL()

    return dict(
        wifi    = RealWifiHAL(exec_fn=sys_hal.exec),
        bt      = RealBtHAL(exec_fn=sys_hal.exec),
        ir      = ir_hal,
        sound   = RealSoundHAL(exec_fn=sys_hal.exec),
        storage = RealStorageHAL(),
        sys     = sys_hal,
        hid     = RealHidHAL(exec_fn=sys_hal.exec),
        rf      = rf_hal,
        nfc     = nfc_hal,
        lora    = lora_hal,
        nrf24   = UnavailableNrf24HAL(),    # PENDING: requires nRF24L01+ SPI wiring (issue #117)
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
        )
    return DeviceCapabilities(
        has_keyboard=base.has_keyboard,
        display_width=base.display_width,
        display_height=base.display_height,
        pixel_format=base.pixel_format,
        display_refresh_interval_ms=base.display_refresh_interval_ms,
        has_dpad=base.has_dpad,
        soft_key_count=base.soft_key_count,
        action_slot_centers=base.action_slot_centers,
        action_slot_key_labels=base.action_slot_key_labels,
        has_ble=base.has_ble,
    )


def build_real_caps(profile: "Any") -> "DeviceCapabilities":
    """Compute DeviceCapabilities for real hardware."""
    from flint.hal.capabilities import DeviceCapabilities
    base = profile.capabilities

    return DeviceCapabilities(
        has_keyboard=base.has_keyboard,
        display_width=base.display_width,
        display_height=base.display_height,
        pixel_format=base.pixel_format,
        display_refresh_interval_ms=base.display_refresh_interval_ms,
        has_dpad=base.has_dpad,
        soft_key_count=base.soft_key_count,
        action_slot_centers=base.action_slot_centers,
        action_slot_key_labels=base.action_slot_key_labels,
        has_ble=base.has_ble,
    )
