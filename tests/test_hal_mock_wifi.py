"""MockWifiHAL must mirror the onboard radio/monitor coupling (ADR-0036).

If the mock lets radio-off coexist with monitor mode, every tool test that
toggles the radio passes while the real device wedges the SDIO bus.
"""

from flint.hal.mock.wifi import MockWifiHAL


def test_disable_stops_onboard_monitor():
    hal = MockWifiHAL()
    hal.nexmon_swap(True)
    assert hal.nexmon_active() is True

    hal.disable()

    assert hal.status()["enabled"] is False
    assert hal.nexmon_active() is False


def test_swap_on_enables_radio():
    hal = MockWifiHAL()
    hal.disable()
    assert hal.status()["enabled"] is False

    hal.nexmon_swap(True)

    assert hal.status()["enabled"] is True
    assert hal.nexmon_active() is True


def test_disable_without_monitor_just_powers_off():
    hal = MockWifiHAL()
    hal.disable()

    assert hal.status()["enabled"] is False
    assert hal.nexmon_active() is False
