from __future__ import annotations

import hashlib
import re
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import WifiPort
from flint.hal.real._privileged import helper

ExecFn = Callable[[list[str]], tuple[int, str]]

# Where the package installs the nexmon-patched artifact (downgraded to
# 7.95.49, the only build nexmon publishes a monitor-mode patch for — see
# flintdevices/nexmon, flint-cpz branch) vs. where the live SDIO firmware
# the brcmfmac driver actually loads lives. Comparing their contents is a
# live filesystem probe, not a boot-time cached flag — same philosophy as
# wifi_monitor_iface() (ADR-0018): a flag can go stale, a probe cannot.
_NEXMON_FW_PATH = "/usr/lib/flint/nexmon/cyfmac43439-sdio.49-nexmon.bin"
_LIVE_FW_PATH = "/lib/firmware/cypress/cyfmac43439-sdio.bin"

# flint-nexmon-toggle rssi-mac prints "RSSI:<int> MAC:aa:bb:cc:dd:ee:ff"
_RSSI_MAC_RE = re.compile(r"RSSI:(?P<rssi>-?\d+)\s+MAC:(?P<mac>[0-9a-f:]{17})", re.IGNORECASE)

# Every flint-nexmon-* helper drives nexutil IOCTLs against the same SDIO
# chip. Serialize helper invocations process-wide so two nexutil children can
# never overlap. This does not make channel changes safe during an active
# beacon capture; onboard consumers must use the windowed sweep in
# tools/wifi/_iface.py.
_NEXMON_LOCK = threading.Lock()


def _sha256_of(path: str) -> str | None:
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return None


def _system_boot_time() -> float:
    """Wall-clock time the system booted, derived from /proc/uptime.

    Used to tell apart "firmware file is the patched build because it was
    already active before this boot" (brcmfmac loaded it at probe time)
    from "firmware file is the patched build because Activate just copied
    it over" (brcmfmac is still running the old image in memory until the
    next reboot) — see nexmon_fw_active()/nexmon_activation_pending_reboot().
    """
    with open("/proc/uptime") as f:
        uptime_seconds = float(f.read().split()[0])
    return time.time() - uptime_seconds


def _parse_iw_link(output: str) -> tuple[int | None, int | None]:
    """Parse `iw dev <iface> link` output → (channel, rssi) or (None, None)."""
    if "Not connected" in output:
        return None, None
    freq: int | None = None
    rssi: int | None = None
    for line in output.splitlines():
        m = re.search(r"freq:\s*(\d+)", line)
        if m:
            f = int(m.group(1))
            if f >= 5000:
                freq_ch = (f - 5000) // 5
            else:
                freq_ch = (f - 2407) // 5
            freq = freq_ch
        m2 = re.search(r"signal:\s*(-?\d+)", line)
        if m2:
            rssi = int(m2.group(1))
    return freq, rssi


def _parse_iw_dev(output: str) -> list[tuple[str, str, str]]:
    """Parse `iw dev` → [(interface, phy, type)] (type e.g. managed/monitor)."""
    result: list[tuple[str, str, str]] = []
    phy = ""
    name = ""
    for line in output.splitlines():
        m = re.match(r"^phy#(\d+)", line)
        if m:
            phy = f"phy{m.group(1)}"
            continue
        m = re.match(r"\s+Interface\s+(\S+)", line)
        if m:
            name = m.group(1)
            continue
        m = re.match(r"\s+type\s+(\S+)", line)
        if m and name:
            result.append((name, phy, m.group(1)))
            name = ""
    return result


def _as_dot11(pkt: object) -> "object | None":
    """Return `pkt` re-dissected as an 802.11 frame when scapy read it as Ethernet.

    nexmon onboard monitor mode (-m1) delivers raw 802.11 frames over a netdev
    the kernel still reports as EN10MB, so scapy dissects them as Ethernet and
    haslayer(Dot11) is always False. A USB monitor dongle already yields Dot11
    (with a RadioTap header), so those pass through unchanged. Returns None when
    the frame cannot be dissected as Dot11.
    """
    from scapy.layers.dot11 import Dot11

    if getattr(pkt, "haslayer", lambda _: False)(Dot11):
        return pkt
    try:
        return Dot11(bytes(pkt))  # type: ignore[call-overload]
    except Exception:
        return None


class RealWifiHAL(WifiPort):
    def __init__(
        self,
        exec_fn: ExecFn,
        nexmon_fw_path: str = _NEXMON_FW_PATH,
        live_fw_path: str = _LIVE_FW_PATH,
        boot_time_fn: Callable[[], float] = _system_boot_time,
    ) -> None:
        self._exec = exec_fn
        self._nexmon_fw_path = nexmon_fw_path
        self._live_fw_path = live_fw_path
        self._boot_time_fn = boot_time_fn

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _detect_interface(self) -> str:
        code, out = self._exec(["iw", "dev"])
        if code != 0:
            raise FlintHWUnavailableError("iw dev failed — no wireless subsystem?")
        for line in out.splitlines():
            m = re.match(r"\s+Interface\s+(\S+)", line)
            if m:
                return m.group(1)
        raise FlintHWUnavailableError("No wireless interface found via iw dev")

    # ------------------------------------------------------------------
    # scan
    # ------------------------------------------------------------------

    def scan(self) -> list[dict]:
        iface = self._detect_interface()
        code, out = self._exec(["iw", "dev", iface, "scan"])
        if code != 0 and not out.strip():
            return []
        return _parse_iw_scan(out)

    # ------------------------------------------------------------------
    # connect / disconnect
    # ------------------------------------------------------------------

    def connect(self, ssid: str, password: str) -> None:
        code, out = self._exec([
            "nmcli", "device", "wifi", "connect", ssid,
            "password", password,
        ])
        if code != 0:
            raise FlintHWUnavailableError(f"nmcli wifi connect failed: {out.strip()}")

    def disconnect(self) -> None:
        iface = self._detect_interface()
        self._exec(["nmcli", "device", "disconnect", iface])

    def enable(self) -> None:
        code, out = self._exec(["nmcli", "radio", "wifi", "on"])
        if code != 0:
            raise FlintHWUnavailableError(f"nmcli radio wifi on failed: {out.strip()}")

    def disable(self) -> None:
        # Invariant (ADR-0036): radio OFF ⇒ onboard monitor OFF. Turning the
        # radio off while nexmon monitor mode is active wedges the SDIO bus
        # (brcmf_proto_bcdc_msg -110), so stop the monitor and hand wlan0
        # back to NetworkManager first. If any of that cannot be done, keep
        # the radio on and surface the error instead of risking the bus.
        if self.nexmon_fw_active():
            try:
                monitor_on = self.nexmon_active()
            except FlintHWUnavailableError as e:
                raise FlintHWUnavailableError(
                    f"cannot turn Wi-Fi radio off: {e}"
                ) from e
            if monitor_on:
                try:
                    self.nexmon_swap(False)
                except FlintHWUnavailableError as e:
                    raise FlintHWUnavailableError(
                        f"cannot turn Wi-Fi radio off: {e}"
                    ) from e
            else:
                code, out = self._exec(["nmcli", "device", "set", "wlan0", "managed", "yes"])
                if code != 0:
                    raise FlintHWUnavailableError(f"nmcli manage wlan0 failed: {out.strip()}")
        code, out = self._exec(["nmcli", "radio", "wifi", "off"])
        if code != 0:
            raise FlintHWUnavailableError(f"nmcli radio wifi off failed: {out.strip()}")

    def status(self) -> dict:
        code, out = self._exec(["nmcli", "-t", "-f", "WIFI", "radio"])
        enabled = code == 0 and "enabled" in out.lower()

        connected_ssid: str | None = None
        ip: str | None = None
        _, conn_out = self._exec(["nmcli", "-t", "-f", "NAME,TYPE", "connection", "show", "--active"])
        for line in conn_out.splitlines():
            parts = line.split(":")
            if len(parts) >= 2 and "wireless" in parts[1]:
                connected_ssid = parts[0]
                break
        if connected_ssid:
            try:
                iface = self._detect_interface()
                _, ip_out = self._exec(["ip", "-4", "-o", "addr", "show", iface])
                for token in ip_out.split():
                    if "." in token and "/" in token:
                        ip = token.split("/")[0]
                        break
            except Exception:
                pass

        channel: int | None = None
        rssi: int | None = None
        try:
            iface = self._detect_interface()
            _, link_out = self._exec(["iw", "dev", iface, "link"])
            channel, rssi = _parse_iw_link(link_out)
        except Exception:
            pass

        return {
            "enabled": enabled,
            "connected_ssid": connected_ssid,
            "ip": ip,
            "channel": channel,
            "rssi": rssi,
        }

    # ------------------------------------------------------------------
    # monitor mode
    # ------------------------------------------------------------------

    # Monitor mode always goes through the setuid helpers. airmon-ng is
    # deliberately NOT used: it is a shell script that exits with "Run it as
    # root" on a UID check, which file capabilities (and the kernel, which
    # ignores setcap on scripts) cannot satisfy for an unprivileged flint.

    def monitor_mode(self, interface: str) -> str:
        code, out = self._exec([helper("flint-iface-monitor"), interface])
        if code != 0:
            raise FlintHWUnavailableError(
                f"flint-iface-monitor failed: {out.strip()}"
            )
        return interface

    def disable_monitor_mode(self, interface: str) -> None:
        code, out = self._exec([helper("flint-iface-managed"), interface])
        if code != 0:
            raise FlintHWUnavailableError(
                f"flint-iface-managed failed: {out.strip()}"
            )

    # ------------------------------------------------------------------
    # Monitor interface selection
    # ------------------------------------------------------------------

    _USB_DONGLE_DRIVERS = frozenset({"mt76x2u", "ath9k_htc", "rt2800usb", "rtl8xxxu"})

    def monitor_iface(self) -> "str | None":
        """Return the best monitor-capable USB dongle interface, or None."""
        code, out = self._exec(["iw", "dev"])
        if code == 0:
            iface_phy: list[tuple[str, str]] = []
            current_phy = ""
            for line in out.splitlines():
                m = re.match(r'^phy#(\d+)', line)
                if m:
                    current_phy = f"phy{m.group(1)}"
                m = re.match(r'\s+Interface\s+(\S+)', line)
                if m and current_phy:
                    iface_phy.append((m.group(1), current_phy))

            for iface, phy in iface_phy:
                info_code, info_out = self._exec(["iw", "phy", phy, "info"])
                if info_code != 0 or "* monitor" not in info_out:
                    continue
                dl_code, dl_out = self._exec(
                    ["readlink", f"/sys/class/ieee80211/{phy}/device/driver"]
                )
                if dl_code == 0:
                    driver = dl_out.strip().split("/")[-1].lower()
                    if driver in self._USB_DONGLE_DRIVERS:
                        return iface

        return None

    def interfaces(self) -> list[dict]:
        code, out = self._exec(["iw", "dev"])
        if code != 0:
            raise FlintHWUnavailableError("iw dev failed — no wireless subsystem?")
        result: list[dict] = []
        for name, phy, mode in _parse_iw_dev(out):
            info_code, info_out = self._exec(["iw", "phy", phy, "info"])
            if info_code != 0 or "* monitor" not in info_out:
                continue
            result.append({
                "name": name,
                "mode": "monitor" if mode == "monitor" else "managed",
                "usb": self.is_usb_dongle_iface(name),
            })
        return result

    def is_usb_dongle_iface(self, interface: str) -> bool:
        dl_code, dl_out = self._exec(
            ["readlink", f"/sys/class/net/{interface}/device/driver"]
        )
        if dl_code != 0:
            return False
        driver = dl_out.strip().split("/")[-1].lower()
        return driver in self._USB_DONGLE_DRIVERS

    # ------------------------------------------------------------------
    # nexmon (CYW43439 native-chip monitor mode — no DKMS, no kernel
    # module replacement; see flintdevices/nexmon, flint-cpz branch).
    # Passive sniffing only (nexutil -m1) — -m2 (radiotap) crashes the
    # SDIO bus on this chip/firmware/driver combination; never call it.
    # No frame injection exists for this chip (issue #181 — confirmed the
    # low-level xmit() reached requires a TX descriptor only a still-
    # unresolved firmware function builds; see project memory
    # "project-nexmon-181-txh-layer-blocker").
    # ------------------------------------------------------------------

    def _live_fw_is_patched_build(self) -> bool:
        live_hash = _sha256_of(self._live_fw_path)
        if live_hash is None:
            return False
        return live_hash == _sha256_of(self._nexmon_fw_path)

    def nexmon_fw_active(self) -> bool:
        """True if the nexmon-patched firmware is the one brcmfmac actually
        has loaded right now — not just the one sitting on disk.

        A live filesystem probe (hash comparison), not a cached flag — the
        firmware file can change underneath flint (Activate/Restore, or a
        user editing it directly) and the next call must see that. But the
        hash alone is not enough: brcmfmac only reads firmware at probe
        time, so a file that was copied into place *after* this boot
        started cannot be the image the driver is running — that is
        nexmon_activation_pending_reboot(), not an active firmware.
        """
        if not self._live_fw_is_patched_build():
            return False
        try:
            fw_mtime = Path(self._live_fw_path).stat().st_mtime
        except OSError:
            return False
        return fw_mtime <= self._boot_time_fn()

    def nexmon_activation_pending_reboot(self) -> bool:
        """True if Activate copied the patched firmware onto disk, but the
        device has not rebooted since — so brcmfmac is still running the
        old (stock) image in memory. See nexmon_fw_active()."""
        if not self._live_fw_is_patched_build():
            return False
        try:
            fw_mtime = Path(self._live_fw_path).stat().st_mtime
        except OSError:
            return False
        return fw_mtime > self._boot_time_fn()

    def nexmon_activate_firmware(self) -> None:
        """Copy the nexmon-patched firmware over the live SDIO firmware.

        Does not reboot — the brcmfmac driver only reads firmware at probe
        time, so monitor mode will not work until the caller reboots.
        """
        with _NEXMON_LOCK:
            code, out = self._exec([helper("flint-nexmon-activate")])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nexmon-activate failed: {out.strip()}")

    def nexmon_restore_firmware(self) -> None:
        """Restore the live SDIO firmware from the stock backup.

        The backup is made once, at package install time (before any
        Activate is possible) — see packaging/postinst — so Restore always
        has a known-good copy to fall back to. Does not reboot.
        """
        with _NEXMON_LOCK:
            code, out = self._exec([helper("flint-nexmon-restore")])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nexmon-restore failed: {out.strip()}")

    def nexmon_active(self) -> bool:
        """True if nexmon monitor mode is currently toggled on (nexutil -m)."""
        with _NEXMON_LOCK:
            code, out = self._exec([helper("flint-nexmon-toggle"), "status"])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nexmon-toggle status failed: {out.strip()}")
        return out.strip() == "1"

    def nexmon_swap(self, enable: bool) -> None:
        """Toggle monitor mode on/off (nexutil -m1 / -m0) on the nexmon-patched firmware.

        Guarded on nexmon_fw_active() — sending the toggle IOVAR against
        stock firmware hangs the SDIO bus (confirmed on hardware, see
        project memory "project-nexmon-monitor-mode-firmware-guard"), so
        this never even reaches the helper when the patched firmware isn't
        the one currently loaded.

        NetworkManager must first let go of wlan0, same as
        nexmon_set_channel() — it otherwise silently re-associates and can
        interfere with the raw nexmon state (issue #176). That detach is
        best-effort because wlan0 may already be unmanaged. After a successful
        monitor-off toggle, wlan0 is returned to NetworkManager; a failure to
        restore managed mode is surfaced.
        """
        if not self.nexmon_fw_active():
            if self.nexmon_activation_pending_reboot():
                raise FlintHWUnavailableError(
                    "nexmon firmware activated but reboot still pending — "
                    "reboot before toggling monitor mode"
                )
            raise FlintHWUnavailableError(
                "nexmon firmware not active — activate it and reboot before toggling monitor mode"
            )
        if enable:
            # Monitor mode needs the radio on. A sniffer started while the
            # radio was off would otherwise recreate the invalid state that
            # wedges the SDIO bus (see disable() / ADR-0036).
            code, out = self._exec(["nmcli", "radio", "wifi", "on"])
            if code != 0:
                raise FlintHWUnavailableError(f"nmcli radio wifi on failed: {out.strip()}")
        self._exec(["nmcli", "device", "set", "wlan0", "managed", "no"])
        with _NEXMON_LOCK:
            code, out = self._exec([helper("flint-nexmon-toggle"), "on" if enable else "off"])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nexmon-toggle failed: {out.strip()}")
        if not enable:
            code, out = self._exec(["nmcli", "device", "set", "wlan0", "managed", "yes"])
            if code != 0:
                raise FlintHWUnavailableError(f"nmcli manage wlan0 failed: {out.strip()}")

    def nexmon_set_channel(self, channel: int) -> None:
        """Set the onboard chip's channel (nexutil -k<channel>/20) for the hop loop.

        NetworkManager is detached from wlan0 once, when monitor mode is
        enabled (nexmon_swap), so the hop loop does not send an `nmcli`
        DBus call every second. The nexutil IOCTL itself runs under the
        shared _NEXMON_LOCK so it can never race the rssi-mac polling or
        another helper invocation on the same chip.
        """
        with _NEXMON_LOCK:
            code, out = self._exec([helper("flint-nexmon-toggle"), "channel", str(channel)])
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nexmon-toggle channel failed: {out.strip()}")

    def nexmon_last_rssi_mac(self) -> tuple[int | None, str | None]:
        """Read (rssi, mac) of the most recently received frame via nexutil.

        Polled continuously by a hunt loop, so this deliberately swallows
        failures (helper missing, monitor mode off, malformed output) and
        returns (None, None) rather than raising — same contract as
        device_finder's existing airodump-based _lookup_rssi().
        """
        with _NEXMON_LOCK:
            code, out = self._exec([helper("flint-nexmon-toggle"), "rssi-mac"])
        if code != 0:
            return None, None
        m = _RSSI_MAC_RE.match(out.strip())
        if not m:
            return None, None
        return int(m.group("rssi")), m.group("mac")

    def ap_up(self, interface: str, gateway_cidr: str) -> None:
        code, out = self._exec(
            [helper("flint-ap-up"), interface, gateway_cidr]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-ap-up failed: {out.strip()}")

    def ap_down(self, interface: str) -> None:
        code, out = self._exec(
            [helper("flint-ap-down"), interface]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-ap-down failed: {out.strip()}")

    def nat_up(self, interface: str) -> None:
        code, out = self._exec(
            [helper("flint-nat-up"), interface]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nat-up failed: {out.strip()}")

    def nat_down(self) -> None:
        self._exec([helper("flint-nat-down")])

    def sniff_probes(
        self,
        interface: str,
        callback: Callable[[str, str, "int | None"], None],
        stop_flag: Callable[[], bool],
    ) -> None:
        """Sniff Probe Request frames on *interface* using scapy.

        Filters by type/subtype in Python rather than a kernel-level BPF
        filter string: libpcap compiles "type mgt subtype probe-req" only
        against an 802.11-flavored datalink type, and this interface can
        report as plain Ethernet (e.g. nexmon's onboard monitor mode on
        CYW43439, which delivers raw 802.11 frames over a netdev the kernel
        still reports as EN10MB) — the BPF compile then fails outright and
        no frame is ever seen. Checking type==0/subtype==4 after capture
        works regardless of what the interface claims its datalink type is.

        Blocking. Returns when stop_flag() is True.
        """
        try:
            from scapy.all import Dot11, Dot11Elt, sniff as scapy_sniff  # type: ignore[attr-defined]
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        def _handler(pkt: object) -> None:
            pkt = _as_dot11(pkt)
            if pkt is None:
                return
            dot11 = getattr(pkt, "getlayer", lambda _: None)(Dot11)
            if getattr(dot11, "type", None) != 0 or getattr(dot11, "subtype", None) != 4:
                return
            src = getattr(dot11, "addr2", None)
            if not src or src == "ff:ff:ff:ff:ff:ff":
                return
            ssid = ""
            if hasattr(pkt, "haslayer") and pkt.haslayer(Dot11Elt):  # type: ignore[union-attr]
                try:
                    raw = pkt[Dot11Elt].info  # type: ignore[index]
                    if raw:
                        ssid = raw.decode("utf-8", errors="ignore")
                except Exception:
                    pass
            rssi: int | None = getattr(pkt, "dBm_AntSignal", None)
            callback(src.upper(), ssid, rssi)

        scapy_sniff(
            iface=interface,
            prn=_handler,
            stop_filter=lambda _: stop_flag(),
            store=0,
        )

    def sniff_packets(
        self,
        interface: str,
        on_tick: Callable[[int, int], None],
        stop_flag: Callable[[], bool],
    ) -> None:
        import time as _time

        try:
            from scapy.all import sniff as scapy_sniff
            from scapy.layers.dot11 import RadioTap
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        while not stop_flag():
            count = 0
            channel = 0

            def _handle(pkt: object) -> None:
                nonlocal count, channel
                count += 1
                if channel == 0 and hasattr(pkt, "haslayer") and pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                    try:
                        channel = int(pkt[RadioTap].Channel)  # type: ignore[index]
                    except Exception:
                        pass

            deadline = _time.monotonic() + 1.0
            scapy_sniff(
                iface=interface,
                prn=_handle,
                stop_filter=lambda _: stop_flag() or _time.monotonic() >= deadline,
                store=False,
            )
            if not stop_flag():
                on_tick(channel, count)

    def sniff_beacons(
        self,
        interface: str,
        on_beacon: Callable[[dict], None],
        stop_flag: Callable[[], bool],
        timeout: float | None = None,
    ) -> None:
        try:
            from scapy.all import sniff as scapy_sniff
            handle = self._beacon_handler(on_beacon, stop_flag)
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        scapy_sniff(
            iface=interface,
            prn=handle,
            stop_filter=lambda _: stop_flag(),
            store=False,
            timeout=timeout,
        )

    def _beacon_handler(
        self,
        on_beacon: Callable[[dict], None],
        stop_flag: Callable[[], bool],
    ) -> Callable[[object], None]:
        from scapy.layers.dot11 import Dot11, Dot11Beacon, Dot11Elt, RadioTap

        def _handle(pkt: object) -> None:
            if stop_flag():
                return
            pkt = _as_dot11(pkt)
            if pkt is None or not pkt.haslayer(Dot11Beacon):  # type: ignore[attr-defined]
                return
            dot11 = pkt.getlayer(Dot11)  # type: ignore[attr-defined]
            bssid = dot11.addr3 or ""
            ssid = ""
            # DS Parameter Set (IE ID 3) carries the channel in the frame
            # body itself, independent of RadioTap — the only channel
            # source available on nexmon onboard captures, which never
            # carry a RadioTap header (-m1, no radiotap; see ADR-0033).
            # Walk every element rather than stopping at the first match,
            # since ID 3 normally follows ID 0 (SSID) in beacon IE order.
            channel_ie = 0
            elt = pkt.getlayer(Dot11Elt)  # type: ignore[attr-defined]
            while elt is not None:
                if elt.ID == 0 and not ssid:
                    try:
                        ssid = elt.info.decode("utf-8", errors="replace")
                    except Exception:
                        ssid = ""
                elif elt.ID == 3 and elt.info:
                    try:
                        channel_ie = int(elt.info[0])
                    except Exception:
                        channel_ie = 0
                elt = elt.payload.getlayer(Dot11Elt) if elt.payload else None
            channel = 0
            if pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                try:
                    channel = int(pkt[RadioTap].Channel) if hasattr(pkt[RadioTap], "Channel") else 0  # type: ignore[index]
                except Exception:
                    channel = 0
            if not channel:
                channel = channel_ie
            rssi = 0
            if pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                try:
                    rssi = int(pkt[RadioTap].dBm_AntSignal)  # type: ignore[index]
                except Exception:
                    rssi = 0
            on_beacon({"ssid": ssid, "bssid": bssid, "channel": channel, "rssi": rssi})

        return _handle

    @contextmanager
    def beacon_capture_session(
        self,
        interface: str,
        on_beacon: Callable[[dict], None],
        stop_flag: Callable[[], bool],
    ) -> Iterator[Callable[[float | None], None]]:
        try:
            from scapy.all import conf, sniff as scapy_sniff
            handle = self._beacon_handler(on_beacon, stop_flag)
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        # Nexmon has already put wlan0 into passive 802.11 monitor mode. Do not
        # ask Scapy to add PACKET_MR_PROMISC membership: on this driver that
        # toggles interface promiscuity and can interfere with chanspec IOCTLs.
        packet_socket = conf.L2listen(iface=interface, promisc=False)
        try:
            def _capture_window(timeout: float | None) -> None:
                scapy_sniff(
                    opened_socket=packet_socket,
                    prn=handle,
                    stop_filter=lambda _: stop_flag(),
                    store=False,
                    timeout=timeout,
                )

            yield _capture_window
        finally:
            packet_socket.close()

    def sniff_eapol(
        self,
        interface: str,
        on_frame: Callable[[dict], None],
        stop_flag: Callable[[], bool],
    ) -> None:
        try:
            from scapy.all import sniff as scapy_sniff
            from scapy.layers.dot11 import Dot11, RadioTap
            from scapy.layers.eap import EAPOL
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        def _handle(pkt: object) -> None:
            if stop_flag():
                return
            if not (pkt.haslayer(EAPOL) and pkt.haslayer(Dot11)):  # type: ignore[attr-defined]
                return
            dot11 = pkt.getlayer(Dot11)  # type: ignore[attr-defined]
            bssid = (dot11.addr3 or "").upper()
            client_mac = (dot11.addr2 or "").upper()
            eapol = pkt.getlayer(EAPOL)  # type: ignore[attr-defined]

            # Derive handshake message number from Key Info flags in EAPOL-Key
            msg_num = 0
            try:
                raw = bytes(eapol)
                # EAPOL-Key starts at offset 4 (type=3), Key Info at bytes 5-6
                if len(raw) > 6 and raw[4] == 0x03:
                    key_info = (raw[5] << 8) | raw[6]
                    key_ack = bool(key_info & (1 << 7))
                    key_mic = bool(key_info & (1 << 8))
                    secure = bool(key_info & (1 << 9))
                    if key_ack and not key_mic and not secure:
                        msg_num = 1
                    elif not key_ack and key_mic and not secure:
                        msg_num = 2
                    elif key_ack and key_mic and secure:
                        msg_num = 3
                    elif not key_ack and key_mic and secure:
                        msg_num = 4
            except Exception:
                pass

            if msg_num == 0:
                return

            channel = 0
            if pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                try:
                    channel = int(pkt[RadioTap].Channel)  # type: ignore[index]
                except Exception:
                    channel = 0

            on_frame({"bssid": bssid, "client_mac": client_mac, "msg_num": msg_num, "channel": channel})

        scapy_sniff(
            iface=interface,
            prn=_handle,
            filter="ether proto 0x888e",
            stop_filter=lambda _: stop_flag(),
            store=False,
        )

    def inject_eapol_msg1(
        self,
        interface: str,
        bssid: str,
        client_mac: str,
        channel: int,
    ) -> None:
        try:
            from scapy.all import sendp
            from scapy.layers.dot11 import Dot11, Dot11QoS, RadioTap
            from scapy.layers.eap import EAPOL
            from scapy.packet import Raw
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        import os

        # Craft EAPOL-Key Msg1: AP→client, Key Ack set, Key MIC clear
        # Nonce is random 32 bytes; replay counter monotonically increasing
        nonce = os.urandom(32)
        replay_counter = int.from_bytes(os.urandom(8), "big")

        # Key Info: Version=2 (AES), Pairwise=1, Ack=1 → 0x008A
        key_info = 0x008A
        key_info_bytes = key_info.to_bytes(2, "big")
        replay_bytes = replay_counter.to_bytes(8, "big")

        # Minimal EAPOL-Key body (95 bytes for WPA2)
        eapol_key_body = (
            bytes([0x01])           # descriptor type: RSN
            + key_info_bytes        # Key Info
            + bytes([0x00, 0x10])   # Key Length: 16
            + replay_bytes          # Replay Counter
            + nonce                 # WPA Nonce (32 bytes)
            + bytes(16)             # Key IV (zeroed)
            + bytes(8)              # Key RSC (zeroed)
            + bytes(8)              # Reserved
            + bytes(16)             # Key MIC (zeroed — msg1 has no MIC)
            + bytes([0x00, 0x00])   # Key Data Length: 0
        )

        pkt = (
            RadioTap()
            / Dot11(
                type=2,             # Data
                subtype=8,          # QoS Data
                addr1=client_mac,
                addr2=bssid,
                addr3=bssid,
            )
            / Dot11QoS()
            / EAPOL(version=2, type=3)
            / Raw(load=eapol_key_body)
        )

        sendp(pkt, iface=interface, verbose=False, count=1)

    def sniff_pwnagotchi(
        self,
        interface: str,
        on_peer: Callable[[dict], None],
        stop_flag: Callable[[], bool],
    ) -> None:
        try:
            import json as _json
            from scapy.all import sniff as scapy_sniff
            from scapy.layers.dot11 import Dot11, Dot11Beacon, RadioTap
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        _PWNGRID_SA = bytes([0xde, 0xad, 0xbe, 0xef, 0xde, 0xad])

        def _handle(pkt: object) -> None:
            if stop_flag():
                return
            pkt = _as_dot11(pkt)
            if pkt is None or not pkt.haslayer(Dot11Beacon):  # type: ignore[attr-defined]
                return
            dot11 = pkt.getlayer(Dot11)  # type: ignore[attr-defined]
            try:
                sa_bytes = bytes.fromhex(dot11.addr2.replace(":", ""))
            except Exception:
                return
            if sa_bytes != _PWNGRID_SA:
                return

            rssi = 0
            if pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                try:
                    rssi = int(pkt[RadioTap].dBm_AntSignal)  # type: ignore[index]
                except Exception:
                    rssi = 0

            bssid = dot11.addr3 or ""
            raw = bytes(pkt)  # type: ignore[call-overload]
            start = raw.find(b"{", 38)
            end = raw.rfind(b"}", start) + 1 if start != -1 else -1
            if start == -1 or end <= start:
                return
            try:
                data = _json.loads(raw[start:end].decode("utf-8", errors="replace"))
            except Exception:
                return
            if "name" not in data or "pwnd_tot" not in data:
                return
            on_peer({
                "name":     str(data.get("name", "")),
                "face":     str(data.get("face", "")),
                "pwnd_tot": int(data.get("pwnd_tot", 0)),
                "pwnd_run": int(data.get("pwnd_run", 0)),
                "uptime":   int(data.get("uptime", 0)),
                "version":  str(data.get("version", "")),
                "rssi":     rssi,
                "bssid":    bssid,
            })

        scapy_sniff(
            iface=interface,
            prn=_handle,
            stop_filter=lambda _: stop_flag(),
            store=False,
        )


# ---------------------------------------------------------------------------
# Parser for `iw dev <iface> scan` output
# ---------------------------------------------------------------------------

def _parse_iw_scan(output: str) -> list[dict]:
    aps: list[dict] = []
    current: dict | None = None

    for line in output.splitlines():
        bss_m = re.match(r"^BSS\s+([0-9a-f:]{17})", line, re.IGNORECASE)
        if bss_m:
            if current is not None:
                aps.append(_finalise(current))
            current = {
                "bssid": bss_m.group(1).lower(),
                "ssid": "",
                "rssi": 0,
                "channel": 0,
                "security": "OPEN",
            }
            continue

        if current is None:
            continue

        ssid_m = re.match(r"^\s+SSID:\s*(.*)", line)
        if ssid_m:
            current["ssid"] = ssid_m.group(1).strip()
            continue

        sig_m = re.match(r"^\s+signal:\s*([-\d.]+)\s*dBm", line)
        if sig_m:
            current["rssi"] = int(float(sig_m.group(1)))
            continue

        ch_m = re.match(r"^\s+DS Parameter set: channel\s+(\d+)", line)
        if ch_m:
            current["channel"] = int(ch_m.group(1))
            continue

        if re.match(r"^\s+RSN:", line):
            current["security"] = "WPA2"
            continue

        if re.match(r"^\s+WPA:", line) and current["security"] != "WPA2":
            current["security"] = "WPA"
            continue

    if current is not None:
        aps.append(_finalise(current))

    return aps


def _finalise(ap: dict) -> dict:
    return ap
