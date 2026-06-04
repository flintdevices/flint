"""HAL assembly — builds sub-HAL dicts for CompositeHAL.

build_mock_subhals()  → all Mock* implementations
build_real_subhals()  → Real* where available; explicit mock stubs where hardware
                        is still pending implementation (marked with comments).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.hal.capabilities import DeviceCapabilities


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
    from flint.hal.real.hid     import RealHidHAL
    from flint.hal.real.sys_    import RealSysHAL
    from flint.hal.real.rf      import RealRfHAL
    from flint.hal.real.nfc     import RealNfcHAL
    from flint.hal.real.lora    import RealLoraHAL

    # PENDING hardware: no real implementation yet for these sub-HALs
    from flint.hal.mock.bt      import MockBtHAL       # noqa: F401 — BT real HAL TBD
    from flint.hal.mock.ir      import MockIrHAL       # noqa: F401 — IR real HAL TBD
    from flint.hal.mock.storage import MockStorageHAL  # noqa: F401 — Storage real HAL TBD
    from flint.hal.mock.nrf24   import MockNrf24HAL    # noqa: F401 — nRF24 real HAL TBD (requires RPi.GPIO + nrf24 lib)

    sys_hal  = RealSysHAL()
    rf_hal   = RealRfHAL(exec_fn=sys_hal.exec, pins=profile.rf_pins)
    nfc_hal  = RealNfcHAL(pins=profile.nfc_pins)
    lora_hal = RealLoraHAL(pins=profile.lora_pins, gps_pins=profile.gps_pins)

    return dict(
        wifi    = RealWifiHAL(exec_fn=sys_hal.exec),
        bt      = MockBtHAL(),       # PENDING: no real BT implementation
        ir      = MockIrHAL(),       # PENDING: no real IR implementation
        storage = MockStorageHAL(),  # PENDING: no real storage implementation
        sys     = sys_hal,
        hid     = RealHidHAL(),
        rf      = rf_hal,
        nfc     = nfc_hal,
        lora    = lora_hal,
        nrf24   = MockNrf24HAL(),    # PENDING: requires nRF24L01+ SPI wiring
    )


def mock_caps(target: str) -> "DeviceCapabilities":
    from flint.hal.capabilities import DeviceCapabilities
    from flint.config import TARGET_FLIPPERONE, DISPLAY_WIDTH, DISPLAY_HEIGHT
    return DeviceCapabilities(
        has_keyboard=(target != TARGET_FLIPPERONE),
        display_width=DISPLAY_WIDTH,
        display_height=DISPLAY_HEIGHT,
    )
