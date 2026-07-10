from __future__ import annotations

import re
from typing import Callable

from flint.core.errors import FlintHWUnavailableError
from flint.hal.ports import WifiPort

ExecFn = Callable[[list[str]], tuple[int, str]]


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


class RealWifiHAL(WifiPort):
    def __init__(self, exec_fn: ExecFn) -> None:
        self._exec = exec_fn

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

    def _airmon_available(self) -> bool:
        code, _ = self._exec(["which", "airmon-ng"])
        return code == 0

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
        code, out = self._exec(["nmcli", "radio", "wifi", "off"])
        if code != 0:
            msg = out.strip()
            # NetworkManager cannot toggle the radio when wlan0 is in monitor mode
            # (it is unmanaged). This is not an error worth surfacing to the user.
            if "failed to set" in msg.lower() or "not managed" in msg.lower():
                return
            raise FlintHWUnavailableError(f"nmcli radio wifi off failed: {msg}")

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

    def monitor_mode(self, interface: str) -> str:
        if self.nexmon_installed() and not self.is_usb_dongle_iface(interface):
            # nexutil's monitor-mode vendor IOVAR is only understood by the
            # nexmon-patched firmware. Sending it while stock Cypress firmware
            # is loaded hangs the SDIO bus (brcmf_sdio_bus_rxctl timeouts)
            # until the hardware watchdog reboots the device — confirmed on
            # real hardware. Refuse instead of hanging.
            if not self.nexmon_firmware_active():
                raise FlintHWUnavailableError(
                    "Nexmon CSI firmware not active — activate it first "
                    "(this reboots the device), then retry monitor mode."
                )
            # `ip link set ... down/up` requires CAP_NET_ADMIN, which the
            # unprivileged flint user does not have (netdev group membership
            # alone doesn't grant it for raw rtnetlink calls). Route through
            # the setuid helper — same one the airmon-ng-unavailable fallback
            # below already uses — instead of calling ip/iw directly, or the
            # down step silently fails and the type change never gets a
            # clean down->set-type->up cycle.
            code, out = self._exec(
                ["/usr/lib/flint/helpers/flint-iface-monitor", interface]
            )
            if code != 0:
                raise FlintHWUnavailableError(
                    f"flint-iface-monitor failed: {out.strip()}"
                )
            self._exec(["nexutil", "-I", interface, "-m1"])
            return interface

        if self._airmon_available():
            code, out = self._exec(["airmon-ng", "start", interface])
            if code != 0:
                raise FlintHWUnavailableError(
                    f"airmon-ng start failed (Operation not permitted?): {out.strip()}"
                )
            m = re.search(r'\bon\s+(?:\[\w+\])?(\w+mon\b)', out, re.IGNORECASE)
            return m.group(1) if m else interface + "mon"
        else:
            code, out = self._exec(
                ["/usr/lib/flint/helpers/flint-iface-monitor", interface]
            )
            if code != 0:
                raise FlintHWUnavailableError(
                    f"flint-iface-monitor failed: {out.strip()}"
                )
            return interface

    def disable_monitor_mode(self, interface: str) -> None:
        if self.nexmon_installed() and not self.is_usb_dongle_iface(interface):
            # Same CAP_NET_ADMIN gap as monitor_mode() above — use the
            # setuid helper instead of raw ip/iw.
            self._exec(["/usr/lib/flint/helpers/flint-iface-managed", interface])
            self._exec(["nexutil", "-I", interface, "-m0"])
            return

        if self._airmon_available():
            code, out = self._exec(["airmon-ng", "stop", interface])
            if code != 0:
                raise FlintHWUnavailableError(
                    f"airmon-ng stop failed (Operation not permitted?): {out.strip()}"
                )
        else:
            code, out = self._exec(
                ["/usr/lib/flint/helpers/flint-iface-managed", interface]
            )
            if code != 0:
                raise FlintHWUnavailableError(
                    f"flint-iface-managed failed: {out.strip()}"
                )

    # ------------------------------------------------------------------
    # Monitor interface selection
    # ------------------------------------------------------------------

    _USB_DONGLE_DRIVERS = frozenset({"mt76x2u", "ath9k_htc", "rt2800usb", "rtl8xxxu"})

    def monitor_iface(self) -> "str | None":
        """Return best monitor-capable interface: USB dongle first, nexmon fallback."""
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

        return self._nexmon_iface_or_none()

    def _nexmon_iface_or_none(self) -> "str | None":
        if self.nexmon_installed():
            try:
                return self._detect_interface()
            except Exception:
                return None
        return None

    def is_usb_dongle_iface(self, interface: str) -> bool:
        dl_code, dl_out = self._exec(
            ["readlink", f"/sys/class/net/{interface}/device/driver"]
        )
        if dl_code != 0:
            return False
        driver = dl_out.strip().split("/")[-1].lower()
        return driver in self._USB_DONGLE_DRIVERS

    # ------------------------------------------------------------------
    # Nexmon firmware management
    # ------------------------------------------------------------------

    def nexmon_installed(self) -> bool:
        import os as _os
        # nexutil lives in /usr/local/bin (flint's canonical DKMS install path),
        # /usr/local/sbin (legacy), or /usr/bin (older nexmon-install builds).
        if (
            _os.path.isfile("/usr/local/bin/nexutil")
            or _os.path.isfile("/usr/local/sbin/nexutil")
            or _os.path.isfile("/usr/bin/nexutil")
        ):
            return True
        # Legacy: binary firmware-swap installs left a .bak file
        return _os.path.isfile("/lib/firmware/brcm/brcmfmac43430-sdio.bin.bak")

    _NEXMON_FW_ALT = "cyfmac43455-sdio.bin"
    _NEXMON_FW_PATH = "/lib/firmware/nexmon/brcmfmac43455-sdio.bin"

    def nexmon_firmware_active(self) -> bool:
        """Return True if the nexmon CSI firmware alternative is selected.

        install.sh leaves the chip on stock firmware after install (the
        firmware swap requires a reboot to take effect, so it's opt-in).
        """
        code, out = self._exec(["update-alternatives", "--query", self._NEXMON_FW_ALT])
        if code != 0:
            return False
        for line in out.splitlines():
            if line.startswith("Value:"):
                return line.split(":", 1)[1].strip() == self._NEXMON_FW_PATH
        return False

    def nexmon_activate_firmware(self) -> None:
        """Select the nexmon CSI firmware alternative for the onboard chip.

        The caller must reboot afterward — firmware is only read at driver
        probe time, and a live reload has been observed to hang this
        hardware's SDIO bus (mirrors nexmon-install's load-csi-stack.sh,
        which also reboots rather than reloading the driver live).
        """
        if not self.nexmon_installed():
            raise FlintHWUnavailableError("nexmon is not installed")
        code, out = self._exec(["sudo", "/usr/lib/flint/helpers/flint-nexmon-activate"])
        if code != 0:
            raise FlintHWUnavailableError(f"nexmon firmware activation failed: {out.strip()}")

    def nexmon_active(self) -> bool:
        # Ask the kernel what mode the interface is in — more reliable than
        # nexutil -m, which returns 1 even in managed mode on USE_VENDOR_CMD builds.
        try:
            iface = self._detect_interface()
        except Exception:
            return False
        code, out = self._exec(["iw", "dev", iface, "info"])
        return code == 0 and "type monitor" in out

    def nexmon_swap(self, enable: bool) -> None:
        """Toggle nexmon monitor mode on the onboard WiFi chip.

        With DKMS-based nexmon the firmware is always active; toggling means
        switching the interface between monitor and managed mode via iw.
        """
        if not self.nexmon_installed():
            raise FlintHWUnavailableError("nexmon is not installed")
        try:
            iface = self._detect_interface()
        except Exception as e:
            raise FlintHWUnavailableError(f"could not detect WiFi interface: {e}") from e
        if enable:
            self.monitor_mode(iface)
        else:
            self.disable_monitor_mode(iface)

    # ------------------------------------------------------------------
    # nexmon CSI capture
    # ------------------------------------------------------------------

    def csi_available(self) -> bool:
        # Full CSI subcarrier extraction requires makecsiparams (nexmon_csi project).
        # DKMS-based installs ship D10 firmware which omits the extraction hook;
        # makecsiparams is not installed. RSSI-per-frame capture via tcpdump/scapy
        # works without it — see hal.wifi_sniff_beacons for that path.
        code, _ = self._exec(["which", "makecsiparams"])
        return code == 0 and self.nexmon_installed()

    def csi_capture(
        self,
        interface: str,
        on_sample: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        import socket as _socket

        code, _ = self._exec(["makecsiparams", "-c", "1", "-C", "1", "-N", "1"])
        if code != 0:
            raise FlintHWUnavailableError(
                "makecsiparams failed — is nexmon_csi installed?"
            )

        sock = _socket.socket(_socket.AF_INET, _socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", 5500))
            sock.settimeout(0.5)
            while not stop_flag():
                try:
                    data, _ = sock.recvfrom(4096)
                    sample = _parse_csi_packet(data)
                    if sample is not None:
                        on_sample(sample)
                except _socket.timeout:
                    continue
        finally:
            sock.close()

    def ap_up(self, interface: str, gateway_cidr: str) -> None:
        code, out = self._exec(
            ["/usr/lib/flint/helpers/flint-ap-up", interface, gateway_cidr]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-ap-up failed: {out.strip()}")

    def ap_down(self, interface: str) -> None:
        code, out = self._exec(
            ["/usr/lib/flint/helpers/flint-ap-down", interface]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-ap-down failed: {out.strip()}")

    def nat_up(self, interface: str) -> None:
        code, out = self._exec(
            ["/usr/lib/flint/helpers/flint-nat-up", interface]
        )
        if code != 0:
            raise FlintHWUnavailableError(f"flint-nat-up failed: {out.strip()}")

    def nat_down(self) -> None:
        self._exec(["/usr/lib/flint/helpers/flint-nat-down"])

    def sniff_probes(
        self,
        interface: str,
        callback: Callable[[str, str, "int | None"], None],
        stop_flag: Callable[[], bool],
    ) -> None:
        """Sniff Probe Request frames on *interface* using scapy.

        Blocking. Returns when stop_flag() is True.
        """
        try:
            from scapy.all import Dot11, Dot11Elt, sniff as scapy_sniff  # type: ignore[attr-defined]
        except ImportError as exc:
            raise FlintHWUnavailableError("scapy is not installed") from exc

        def _handler(pkt: object) -> None:
            dot11 = getattr(pkt, "getlayer", lambda _: None)(Dot11)
            if dot11 is None:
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
            filter="type mgt subtype probe-req",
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
    ) -> None:
        try:
            from scapy.all import sniff as scapy_sniff
            from scapy.layers.dot11 import Dot11, Dot11Beacon, Dot11Elt, RadioTap
        except ImportError:
            return

        def _handle(pkt: object) -> None:
            if stop_flag():
                return
            if not (pkt.haslayer(Dot11Beacon) and pkt.haslayer(Dot11)):  # type: ignore[attr-defined]
                return
            dot11 = pkt.getlayer(Dot11)  # type: ignore[attr-defined]
            bssid = dot11.addr3 or ""
            ssid = ""
            elt = pkt.getlayer(Dot11Elt)  # type: ignore[attr-defined]
            while elt is not None:
                if elt.ID == 0:
                    try:
                        ssid = elt.info.decode("utf-8", errors="replace")
                    except Exception:
                        ssid = ""
                    break
                elt = elt.payload.getlayer(Dot11Elt) if elt.payload else None
            channel = 0
            if pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                try:
                    channel = int(pkt[RadioTap].Channel) if hasattr(pkt[RadioTap], "Channel") else 0  # type: ignore[index]
                except Exception:
                    channel = 0
            rssi = 0
            if pkt.haslayer(RadioTap):  # type: ignore[attr-defined]
                try:
                    rssi = int(pkt[RadioTap].dBm_AntSignal)  # type: ignore[index]
                except Exception:
                    rssi = 0
            on_beacon({"ssid": ssid, "bssid": bssid, "channel": channel, "rssi": rssi})

        scapy_sniff(
            iface=interface,
            prn=_handle,
            stop_filter=lambda _: stop_flag(),
            store=False,
        )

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
        except ImportError:
            return

        _PWNGRID_SA = bytes([0xde, 0xad, 0xbe, 0xef, 0xde, 0xad])

        def _handle(pkt: object) -> None:
            if stop_flag():
                return
            if not (pkt.haslayer(Dot11Beacon) and pkt.haslayer(Dot11)):  # type: ignore[attr-defined]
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


def _parse_csi_packet(data: bytes) -> "dict | None":
    """Parse a nexmon_csi UDP packet.

    Nexmon_csi packet layout (little-endian):
      Bytes 0-3:   magic (0x11111111)
      Bytes 4-5:   RSSI (int16)
      Byte  6:     frame control
      Bytes 7-12:  source MAC
      Bytes 12-13: sequence number
      Bytes 14-15: core and spatial stream mask
      Bytes 16-17: channel (MHz)
      Bytes 18-19: data length in bytes
      Bytes 20+:   complex CSI samples (int16 I, int16 Q pairs)
    """
    import math as _math
    import struct as _struct
    import time as _time

    if len(data) < 20:
        return None
    magic = _struct.unpack_from("<I", data, 0)[0]
    if magic != 0x11111111:
        return None

    rssi = _struct.unpack_from("<h", data, 4)[0]
    src_mac = ":".join(f"{b:02x}" for b in data[7:13])
    data_len = _struct.unpack_from("<H", data, 18)[0]

    payload = data[20:20 + data_len]
    if len(payload) < 4:
        return None

    num_subcarriers = len(payload) // 4
    amplitudes: list[float] = []
    phases: list[float] = []

    for i in range(num_subcarriers):
        offset = i * 4
        i_val, q_val = _struct.unpack_from("<hh", payload, offset)
        amplitudes.append(20.0 * _math.log10(max(1, _math.hypot(i_val, q_val))))
        phases.append(_math.atan2(q_val, i_val))

    return {
        "timestamp": _time.monotonic(),
        "bssid": src_mac,
        "rssi": int(rssi),
        "amplitudes": amplitudes,
        "phases": phases,
        "num_subcarriers": num_subcarriers,
    }
