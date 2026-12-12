"""Tests for RealWifiHAL's nexmon monitor-mode support (CYW43439 native chip).

No DKMS, no kernel module replacement, no update-alternatives — just a
firmware-file swap plus nexutil. See flintdevices/nexmon (flint-cpz branch)
and project memory "project-nexmon-cyw43439-spike-result" for how this was
validated on real hardware.
"""

import pytest

from flint.core.errors import FlintHWUnavailableError
from flint.hal.real.wifi import RealWifiHAL


def _make_exec(responses: dict):
    sorted_responses = sorted(responses.items(), key=lambda kv: len(kv[0]), reverse=True)

    def exec_fn(argv: list[str]) -> tuple[int, str]:
        full = " ".join(argv)
        for pattern, (code, out) in sorted_responses:
            if full.startswith(pattern):
                return (code, out)
        return (1, f"unknown command: {argv}")
    return exec_fn


@pytest.fixture
def patched_fw(tmp_path):
    """A fake 'patched' reference firmware file the package would ship."""
    p = tmp_path / "cyfmac43439-sdio.49-nexmon.bin"
    p.write_bytes(b"patched-firmware-bytes")
    return p


@pytest.fixture
def live_fw_path(tmp_path):
    return tmp_path / "live-cyfmac43439-sdio.bin"


class TestWifiNexmonFwActive:
    def test_true_when_live_firmware_matches_patched_reference(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        hal = RealWifiHAL(_make_exec({}), nexmon_fw_path=str(patched_fw), live_fw_path=str(live_fw_path))

        assert hal.nexmon_fw_active() is True

    def test_false_when_live_firmware_is_stock(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(b"stock-firmware-bytes-completely-different")
        hal = RealWifiHAL(_make_exec({}), nexmon_fw_path=str(patched_fw), live_fw_path=str(live_fw_path))

        assert hal.nexmon_fw_active() is False

    def test_false_when_live_firmware_file_missing(self, patched_fw, tmp_path):
        missing = tmp_path / "does-not-exist.bin"
        hal = RealWifiHAL(_make_exec({}), nexmon_fw_path=str(patched_fw), live_fw_path=str(missing))

        assert hal.nexmon_fw_active() is False


class TestWifiNexmonActivateRestore:
    def test_activate_calls_helper(self):
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(exec_fn)
        hal.nexmon_activate_firmware()

        assert calls == [["/usr/lib/flint/helpers/flint-nexmon-activate"]]

    def test_activate_raises_on_helper_failure(self):
        hal = RealWifiHAL(_make_exec({"/usr/lib/flint/helpers/flint-nexmon-activate": (1, "copy failed")}))

        with pytest.raises(FlintHWUnavailableError, match="copy failed"):
            hal.nexmon_activate_firmware()

    def test_restore_calls_helper(self):
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(exec_fn)
        hal.nexmon_restore_firmware()

        assert calls == [["/usr/lib/flint/helpers/flint-nexmon-restore"]]

    def test_restore_raises_on_helper_failure(self):
        hal = RealWifiHAL(_make_exec({"/usr/lib/flint/helpers/flint-nexmon-restore": (1, "backup missing")}))

        with pytest.raises(FlintHWUnavailableError, match="backup missing"):
            hal.nexmon_restore_firmware()


class TestWifiNexmonActiveSwap:
    def test_active_true(self):
        hal = RealWifiHAL(_make_exec({"/usr/lib/flint/helpers/flint-nexmon-toggle status": (0, "1\n")}))
        assert hal.nexmon_active() is True

    def test_active_false(self):
        hal = RealWifiHAL(_make_exec({"/usr/lib/flint/helpers/flint-nexmon-toggle status": (0, "0\n")}))
        assert hal.nexmon_active() is False

    def test_active_raises_on_helper_failure(self):
        hal = RealWifiHAL(_make_exec({"/usr/lib/flint/helpers/flint-nexmon-toggle status": (1, "nexutil not found")}))
        with pytest.raises(FlintHWUnavailableError, match="nexutil not found"):
            hal.nexmon_active()

    def test_swap_on_calls_toggle_on(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(exec_fn, nexmon_fw_path=str(patched_fw), live_fw_path=str(live_fw_path))
        hal.nexmon_swap(True)

        assert calls == [["/usr/lib/flint/helpers/flint-nexmon-toggle", "on"]]

    def test_swap_off_calls_toggle_off(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(exec_fn, nexmon_fw_path=str(patched_fw), live_fw_path=str(live_fw_path))
        hal.nexmon_swap(False)

        assert calls == [["/usr/lib/flint/helpers/flint-nexmon-toggle", "off"]]

    def test_swap_raises_on_helper_failure(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        hal = RealWifiHAL(
            _make_exec({"/usr/lib/flint/helpers/flint-nexmon-toggle": (1, "bus is down")}),
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
        )
        with pytest.raises(FlintHWUnavailableError, match="bus is down"):
            hal.nexmon_swap(True)

    def test_swap_refuses_when_firmware_not_active(self, patched_fw, tmp_path):
        """Toggling against stock firmware hangs the SDIO bus (confirmed on
        hardware — project memory "project-nexmon-monitor-mode-firmware-guard").
        Must never even reach the helper.
        """
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        live = tmp_path / "live.bin"
        live.write_bytes(b"stock-firmware-not-patched")
        hal = RealWifiHAL(exec_fn, nexmon_fw_path=str(patched_fw), live_fw_path=str(live))

        with pytest.raises(FlintHWUnavailableError, match="firmware.*not active"):
            hal.nexmon_swap(True)

        assert calls == []


class TestWifiNexmonLastRssiMac:
    def test_parses_rssi_and_mac(self):
        hal = RealWifiHAL(_make_exec({
            "/usr/lib/flint/helpers/flint-nexmon-toggle rssi-mac": (0, "RSSI:-66 MAC:ea:a2:c7:0e:30:ae\n"),
        }))

        rssi, mac = hal.nexmon_last_rssi_mac()

        assert rssi == -66
        assert mac == "ea:a2:c7:0e:30:ae"

    def test_passes_the_rssi_mac_action(self):
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "RSSI:-50 MAC:aa:bb:cc:dd:ee:ff\n")

        hal = RealWifiHAL(exec_fn)
        hal.nexmon_last_rssi_mac()

        assert calls == [["/usr/lib/flint/helpers/flint-nexmon-toggle", "rssi-mac"]]

    def test_returns_none_none_on_helper_failure(self):
        hal = RealWifiHAL(_make_exec({
            "/usr/lib/flint/helpers/flint-nexmon-toggle rssi-mac": (1, "nexutil -g 450 (rssi) failed\n"),
        }))

        assert hal.nexmon_last_rssi_mac() == (None, None)

    def test_returns_none_none_on_malformed_output(self):
        hal = RealWifiHAL(_make_exec({
            "/usr/lib/flint/helpers/flint-nexmon-toggle rssi-mac": (0, "garbage\n"),
        }))

        assert hal.nexmon_last_rssi_mac() == (None, None)


class TestWifiNexmonSetChannel:
    def test_sets_channel_via_toggle_helper(self):
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(exec_fn)
        hal.nexmon_set_channel(6)

        assert ["nmcli", "device", "set", "wlan0", "managed", "no"] in calls
        assert ["/usr/lib/flint/helpers/flint-nexmon-toggle", "channel", "6"] in calls

    def test_nmcli_failure_does_not_block_channel_set(self):
        """nmcli may fail harmlessly (e.g. wlan0 already unmanaged) -- only
        the nexutil channel set itself must be able to raise."""
        def exec_fn(argv):
            if argv[0] == "nmcli":
                return (1, "not found")
            return (0, "")

        hal = RealWifiHAL(exec_fn)
        hal.nexmon_set_channel(11)  # must not raise

    def test_raises_on_helper_failure(self):
        def exec_fn(argv):
            if argv[0] == "nmcli":
                return (0, "")
            return (1, "nexutil -k failed")

        hal = RealWifiHAL(exec_fn)

        with pytest.raises(FlintHWUnavailableError, match="nexutil -k failed"):
            hal.nexmon_set_channel(1)
