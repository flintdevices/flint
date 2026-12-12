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
    def test_true_when_live_firmware_matches_patched_reference_and_predates_boot(self, patched_fw, live_fw_path):
        """The file was already in place before this boot — the driver had
        the chance to actually load it at probe time."""
        live_fw_path.write_bytes(patched_fw.read_bytes())
        hal = RealWifiHAL(
            _make_exec({}),
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )

        assert hal.nexmon_fw_active() is True

    def test_false_when_live_firmware_is_stock(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(b"stock-firmware-bytes-completely-different")
        hal = RealWifiHAL(_make_exec({}), nexmon_fw_path=str(patched_fw), live_fw_path=str(live_fw_path))

        assert hal.nexmon_fw_active() is False

    def test_false_when_live_firmware_file_missing(self, patched_fw, tmp_path):
        missing = tmp_path / "does-not-exist.bin"
        hal = RealWifiHAL(_make_exec({}), nexmon_fw_path=str(patched_fw), live_fw_path=str(missing))

        assert hal.nexmon_fw_active() is False

    def test_false_when_firmware_copied_after_boot_pending_reboot(self, patched_fw, live_fw_path):
        """Activate just ran: the file on disk matches, but it was written
        after this boot started, so brcmfmac is still running the old image
        in memory (it only reads firmware at probe time). Reporting this as
        active would let a caller send the monitor-mode toggle IOVAR against
        stock firmware and hang the SDIO bus (ADR-0033)."""
        live_fw_path.write_bytes(patched_fw.read_bytes())
        hal = RealWifiHAL(
            _make_exec({}),
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime - 1,
        )

        assert hal.nexmon_fw_active() is False
        assert hal.nexmon_activation_pending_reboot() is True

    def test_pending_reboot_false_when_firmware_is_stock(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(b"stock-firmware-bytes-completely-different")
        hal = RealWifiHAL(
            _make_exec({}),
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime - 1,
        )

        assert hal.nexmon_activation_pending_reboot() is False

    def test_pending_reboot_false_once_rebooted(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        hal = RealWifiHAL(
            _make_exec({}),
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )

        assert hal.nexmon_activation_pending_reboot() is False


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

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )
        hal.nexmon_swap(True)

        assert calls == [
            ["nmcli", "radio", "wifi", "on"],
            ["nmcli", "device", "set", "wlan0", "managed", "no"],
            ["/usr/lib/flint/helpers/flint-nexmon-toggle", "on"],
        ]

    def test_swap_detaches_wlan0_from_networkmanager_first(self, patched_fw, live_fw_path):
        """nexmon_set_channel() already defends against NetworkManager
        silently re-associating wlan0 and clobbering raw nexmon state
        (issue #176). nexmon_swap() operates on the exact same interface
        and must do the same — an nmcli failure (already unmanaged, nmcli
        missing) must not block the toggle itself."""
        live_fw_path.write_bytes(patched_fw.read_bytes())

        def exec_fn(argv):
            if argv[0] == "nmcli" and "radio" in argv:
                return (0, "")  # the radio must be on before monitor mode
            if argv[0] == "nmcli":
                return (1, "not found")
            return (0, "")

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )
        hal.nexmon_swap(True)  # must not raise

    def test_swap_off_calls_toggle_off(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )
        hal.nexmon_swap(False)

        assert calls == [
            ["nmcli", "device", "set", "wlan0", "managed", "no"],
            ["/usr/lib/flint/helpers/flint-nexmon-toggle", "off"],
        ]

    def test_swap_raises_on_helper_failure(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        hal = RealWifiHAL(
            _make_exec({
                "nmcli radio wifi on": (0, ""),
                "/usr/lib/flint/helpers/flint-nexmon-toggle": (1, "bus is down"),
            }),
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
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

    def test_swap_refuses_when_firmware_active_but_reboot_still_pending(self, patched_fw, live_fw_path):
        """Activate ran but the device hasn't rebooted yet — the file on
        disk matches the patched build, but brcmfmac is still running the
        old firmware image in memory. Must refuse exactly like the stock-
        firmware case, not just check the file hash."""
        live_fw_path.write_bytes(patched_fw.read_bytes())
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime - 1,
        )

        with pytest.raises(FlintHWUnavailableError, match="reboot"):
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


class TestWifiDisableRadioCoordination:
    """Radio off must never happen while the onboard nexmon monitor is on.

    Turning the radio off with monitor mode active wedges the SDIO bus
    (brcmf_proto_bcdc_msg -110, journalctl -b -1 on cpz2) and leaves
    flint-nexmon-toggle status blocking past its 10 s timeout.
    """

    @staticmethod
    def _hal(patched_fw, live_fw_path, calls, status_response=(0, "1\n")):
        live_fw_path.write_bytes(patched_fw.read_bytes())

        def exec_fn(argv):
            calls.append(argv)
            if argv[-1] == "status":
                return status_response
            return (0, "")

        return RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )

    def test_disable_stops_monitor_and_remans_wlan0_before_radio_off(self, patched_fw, live_fw_path):
        calls = []
        hal = self._hal(patched_fw, live_fw_path, calls)

        hal.disable()

        assert calls == [
            ["/usr/lib/flint/helpers/flint-nexmon-toggle", "status"],
            ["nmcli", "device", "set", "wlan0", "managed", "no"],
            ["/usr/lib/flint/helpers/flint-nexmon-toggle", "off"],
            ["nmcli", "device", "set", "wlan0", "managed", "yes"],
            ["nmcli", "radio", "wifi", "off"],
        ]

    def test_disable_refuses_radio_off_when_monitor_state_is_unreadable(self, patched_fw, live_fw_path):
        calls = []
        hal = self._hal(
            patched_fw, live_fw_path, calls,
            status_response=(1, "Command timed out after 10 seconds"),
        )

        with pytest.raises(FlintHWUnavailableError, match="cannot turn Wi-Fi radio off"):
            hal.disable()

        assert ["nmcli", "radio", "wifi", "off"] not in calls

    def test_disable_remans_wlan0_even_when_monitor_is_already_off(self, patched_fw, live_fw_path):
        calls = []
        hal = self._hal(patched_fw, live_fw_path, calls, status_response=(0, "0\n"))

        hal.disable()

        assert ["nmcli", "device", "set", "wlan0", "managed", "yes"] in calls
        assert ["/usr/lib/flint/helpers/flint-nexmon-toggle", "off"] not in calls
        assert calls[-1] == ["nmcli", "radio", "wifi", "off"]

    def test_disable_skips_nexmon_when_firmware_is_stock(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(b"stock-firmware-bytes")
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            return (0, "")

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
        )

        hal.disable()

        assert calls == [["nmcli", "radio", "wifi", "off"]]

    def test_disable_surfaces_radio_off_failure(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(b"stock-firmware-bytes")
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            if argv[:4] == ["nmcli", "radio", "wifi", "off"]:
                return (1, "not managed")
            return (0, "")

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
        )

        with pytest.raises(FlintHWUnavailableError, match="not managed"):
            hal.disable()


class TestWifiNexmonSwapRadioPower:
    def test_swap_on_raises_when_radio_cannot_be_enabled(self, patched_fw, live_fw_path):
        live_fw_path.write_bytes(patched_fw.read_bytes())
        calls = []

        def exec_fn(argv):
            calls.append(argv)
            if argv[:4] == ["nmcli", "radio", "wifi", "on"]:
                return (1, "radio blocked by rfkill")
            return (0, "")

        hal = RealWifiHAL(
            exec_fn,
            nexmon_fw_path=str(patched_fw),
            live_fw_path=str(live_fw_path),
            boot_time_fn=lambda: live_fw_path.stat().st_mtime + 1,
        )

        with pytest.raises(FlintHWUnavailableError, match="radio blocked"):
            hal.nexmon_swap(True)

        assert ["/usr/lib/flint/helpers/flint-nexmon-toggle", "on"] not in calls
