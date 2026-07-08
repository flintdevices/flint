from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.hal.capabilities import DeviceCapabilities


class FlintHAL(ABC):
    # Wi-Fi
    @abstractmethod
    def wifi_scan(self) -> list[dict]: ...

    @abstractmethod
    def wifi_connect(self, ssid: str, password: str) -> None: ...

    @abstractmethod
    def wifi_disconnect(self) -> None: ...

    @abstractmethod
    def wifi_enable(self) -> None: ...

    @abstractmethod
    def wifi_disable(self) -> None: ...

    @abstractmethod
    def wifi_status(self) -> dict:
        """Returns {"enabled": bool, "connected_ssid": str | None, "ip": str | None,
        "channel": int | None, "rssi": int | None}.
        channel and rssi are None when not connected or unavailable."""
        ...

    @abstractmethod
    def wifi_monitor_mode(self, interface: str) -> str:
        """Enable monitor mode and return the resulting interface name.

        The name may differ from *interface* (e.g. airmon-ng renames wlan0 → wlan0mon).
        Raises FlintHWUnavailableError when the interface is not found, privilege is
        missing, or the driver rejects the mode change.
        Raises FlintHWLimitationError when the adapter is present but fundamentally
        incapable of monitor mode (e.g. CYW43438 on CardputerZero).
        """
        ...

    @abstractmethod
    def wifi_disable_monitor_mode(self, interface: str) -> None: ...

    @abstractmethod
    def wifi_ap_up(self, interface: str, gateway_cidr: str) -> None:
        """Bring up AP interface with the given gateway CIDR.

        Calls flint-ap-up setuid wrapper: ip link set up + ip addr flush + ip addr add.
        Raises FlintHWUnavailableError on failure.
        """
        ...

    @abstractmethod
    def wifi_ap_down(self, interface: str) -> None:
        """Tear down AP interface IP configuration.

        Calls flint-ap-down setuid wrapper: ip addr flush.
        Raises FlintHWUnavailableError on failure.
        """
        ...

    @abstractmethod
    def wifi_nat_up(self, interface: str) -> None:
        """Enable NAT rules for the AP interface.

        Calls flint-nat-up setuid wrapper: iptables PREROUTING (80, 53) +
        MASQUERADE + sysctl ip_forward=1.
        Raises FlintHWUnavailableError on failure.
        """
        ...

    @abstractmethod
    def wifi_nat_down(self) -> None:
        """Flush NAT rules and disable ip_forward.

        Calls flint-nat-down setuid wrapper: iptables -t nat -F + sysctl ip_forward=0.
        """
        ...

    @abstractmethod
    def wifi_sniff_probes(
        self,
        interface: str,
        callback: "Callable[[str, str, int | None], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Start sniffing Probe Request frames on *interface* (must be in monitor mode).

        For each captured frame, invokes callback(mac, ssid, rssi).
        ssid is "" for wildcard probes. rssi is None if unavailable.
        Blocking — call from a worker thread. Returns when stop_flag() is True.
        """
        ...

    @abstractmethod
    def wifi_sniff_packets(
        self,
        interface: str,
        on_tick: "Callable[[int, int], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Count all 802.11 frames per second on *interface*.

        Every ~1 second calls on_tick(channel, count) where channel is the
        current channel (0 if unknown) and count is frames seen in that interval.
        Blocking — call from a worker thread.  Returns when stop_flag() is True.
        """
        ...

    @abstractmethod
    def wifi_sniff_beacons(
        self,
        interface: str,
        on_beacon: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Sniff 802.11 beacon frames on interface, calling on_beacon for each beacon frame received.

        on_beacon receives: {"ssid": str, "bssid": str, "channel": int, "rssi": int}
        Deduplication is the caller's responsibility.
        Returns when stop_flag() returns True.
        """
        ...

    @abstractmethod
    def wifi_sniff_eapol(
        self,
        interface: str,
        on_frame: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Sniff EAPOL 4-way handshake frames on interface (must be in monitor mode).

        on_frame receives: {"bssid": str, "client_mac": str, "msg_num": int, "channel": int}
        msg_num is 1–4 corresponding to the WPA handshake message number.
        Returns when stop_flag() returns True.
        """
        ...

    @abstractmethod
    def wifi_inject_eapol_msg1(
        self,
        interface: str,
        bssid: str,
        client_mac: str,
        channel: int,
    ) -> None:
        """Inject a crafted bad EAPOL Message 1 frame toward client_mac on channel.

        Forces client to re-initiate the 4-way handshake without sending deauth.
        interface must be in monitor/injection mode.
        """
        ...

    @abstractmethod
    def wifi_sniff_pwnagotchi(
        self,
        interface: str,
        on_peer: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Sniff for Pwnagotchi beacon frames on interface, calling on_peer for each detected peer.

        on_peer receives: {"name": str, "face": str, "pwnd_tot": int, "pwnd_run": int,
                           "uptime": int, "version": str, "rssi": int, "bssid": str}
        Deduplication is the caller's responsibility.
        Returns when stop_flag() returns True.
        """
        ...

    @abstractmethod
    def wifi_monitor_iface(self) -> "str | None":
        """Return the best monitor-capable interface name, or None.

        Priority: USB dongle (mt76x2u / ath9k_htc driver) > nexmon native chip.
        Returns None if neither a compatible dongle nor nexmon is available.
        """
        ...

    @abstractmethod
    def wifi_is_usb_dongle_iface(self, interface: str) -> bool:
        """Return True if interface is backed by a supported USB dongle driver.

        Used to label monitor-capable interfaces correctly: an interface can
        be monitor-capable via nexmon (onboard chip, not yet toggled into
        monitor type) without being a USB dongle at all.
        """
        ...

    @abstractmethod
    def wifi_nexmon_installed(self) -> bool:
        """Return True if nexmon is installed on the system."""
        ...

    @abstractmethod
    def wifi_nexmon_active(self) -> bool:
        """Return True if nexmon firmware is currently in monitor mode."""
        ...

    @abstractmethod
    def wifi_nexmon_swap(self, enable: bool) -> None:
        """Toggle nexmon firmware monitor mode.

        enable=True  → nexmon monitor mode (wlan0 enters monitor, managed mode lost)
        enable=False → nexmon managed mode restored
        Raises FlintHWUnavailableError if nexmon is not installed, or if
        enable=True and the nexmon firmware alternative isn't active yet
        (call wifi_nexmon_activate_firmware() first — see its docstring for why
        enabling monitor mode against stock firmware is unsafe).
        Blocking, ~1-2 seconds.
        """
        ...

    @abstractmethod
    def wifi_nexmon_firmware_active(self) -> bool:
        """Return True if the onboard chip's nexmon CSI firmware alternative is active.

        Distinct from wifi_nexmon_active(): this checks which firmware *image*
        is selected (update-alternatives), not whether the interface is
        currently in monitor mode.
        """
        ...

    @abstractmethod
    def wifi_nexmon_activate_firmware(self) -> None:
        """Select the nexmon CSI firmware alternative for the onboard chip.

        Firmware is only read by the chip at driver probe time, and a live
        module reload has been observed to hang the SDIO bus on this
        hardware, so the caller must reboot the device before monitor mode
        will work — this call only stages the firmware, it does not reboot.
        Raises FlintHWUnavailableError if nexmon is not installed.
        """
        ...

    @abstractmethod
    def wifi_csi_available(self) -> bool:
        """Return True if nexmon_csi capture is available (nexmon + makecsiparams)."""
        ...

    @abstractmethod
    def wifi_csi_capture(
        self,
        interface: str,
        on_sample: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Capture nexmon CSI samples. Blocking — call from a worker thread.

        on_sample receives:
          {"timestamp": float, "bssid": str, "rssi": int,
           "amplitudes": list[float], "phases": list[float], "num_subcarriers": int}
        Returns when stop_flag() is True.
        Raises FlintHWUnavailableError if nexmon_csi is not installed.
        """
        ...

    # Bluetooth
    @abstractmethod
    def bt_scan(self) -> list[dict]: ...

    @abstractmethod
    def bt_advertise(self, name: str) -> None: ...

    @abstractmethod
    def bt_stop_advertise(self) -> None: ...

    @abstractmethod
    def bt_findmy_advertise(self, payload: bytes, mac: str, interval_ms: int = 2000) -> None:
        """Start a raw BLE advertisement with a custom payload and spoofed MAC address.

        payload: raw advertisement bytes (max 31 bytes, OpenHaystack format)
        mac: colon-separated MAC string, e.g. "C0:11:22:33:44:55"
        interval_ms: advertisement interval in milliseconds (default 2000)
        """
        ...

    @abstractmethod
    def bt_findmy_stop(self) -> None:
        """Stop the FindMy raw BLE advertisement started by bt_findmy_advertise."""
        ...

    @abstractmethod
    def bt_ble_adv_once(self, adv_bytes: bytes, connectable: bool = False) -> None:
        """Broadcast one BLE advertisement burst with a randomized static-random MAC.

        Sets a random MAC, sets advertising parameters, sets advertising data,
        enables advertising for ~100ms, then disables it.
        adv_bytes: raw advertisement bytes (max 31 bytes).
        connectable: if True, uses ADV_IND (0x00); otherwise ADV_NONCONN_IND (0x03).
        Required for Swift Pair — Windows ignores non-connectable advertisements.
        """
        ...

    # IR
    @abstractmethod
    def ir_send(self, pattern: bytes, freq_hz: int = 38000) -> None: ...

    @abstractmethod
    def ir_receive(self, timeout: float) -> "dict | None":
        """Returns {"freq": int, "data": bytes} or None on timeout.

        data: timings as uint16 big-endian (mark, space, ...) in microseconds.
        freq: carrier frequency in Hz; defaults to 38000 if driver does not report.
        """
        ...

    # Storage -- scoped by tool_id
    @abstractmethod
    def storage_get(self, ctx: "FlintContext | None", tool_id: str, key: str) -> str | None: ...

    @abstractmethod
    def storage_set(self, ctx: "FlintContext | None", tool_id: str, key: str, value: str) -> None: ...

    @abstractmethod
    def storage_delete(self, ctx: "FlintContext | None", tool_id: str, key: str) -> None: ...

    # HID
    @abstractmethod
    def hid_inject(self, script: str, layout: str = "us") -> None:
        """Inject keystrokes via USB HID gadget. script uses Ducky Script syntax."""
        ...

    # System
    @abstractmethod
    def sys_exec(self, argv: list[str]) -> tuple[int, str]:
        """Never accepts a shell string. Always argv[]. No shell injection."""
        ...

    @abstractmethod
    def sys_spawn(
        self,
        argv: list[str],
        on_line: "Callable[[str], None]",
        stop_flag: "Callable[[], bool]",
    ) -> int:
        """Start argv[], call on_line for each stdout line, block until done or stop_flag().

        Returns exit code. Must be called from a worker thread — never from the main thread.
        No shell interpolation. argv[] only.
        """
        ...

    @abstractmethod
    def sys_memory_mb(self) -> int: ...

    @abstractmethod
    def sys_mem_total_mb(self) -> int:
        """Returns total system RAM in MB."""
        ...

    @abstractmethod
    def sys_cpu_percent(self) -> float: ...

    @abstractmethod
    def sys_net_interfaces(self) -> list[str]:
        """Returns non-loopback network interface names (e.g. ['eth0', 'wlan0'])."""
        ...

    @abstractmethod
    def sys_temp_celsius(self) -> float:
        """Returns CPU temperature in Celsius, or 0.0 if unavailable."""
        ...

    @abstractmethod
    def sys_disk_gb(self) -> tuple[float, float, float]:
        """Returns (used_gb, free_gb, total_gb) for the root filesystem."""
        ...

    @abstractmethod
    def sys_uptime_seconds(self) -> int:
        """Returns system uptime in seconds."""
        ...

    @abstractmethod
    def sys_load_avg(self) -> float:
        """Returns 1-minute load average."""
        ...

    @abstractmethod
    def sys_net_rates(self) -> dict[str, tuple[int, int]]:
        """Returns {iface: (rx_bps, tx_bps)} for non-loopback interfaces."""
        ...

    @abstractmethod
    def sys_iface_ips(self) -> list[tuple[str, str]]:
        """Returns [(iface, ipv4_addr)] for active non-loopback interfaces."""
        ...

    @abstractmethod
    def sys_battery_percent(self) -> int:
        """Returns battery charge level 0–100, or -1 if unavailable."""
        ...

    @abstractmethod
    def sys_battery_voltage_mv(self) -> int:
        """Returns battery voltage in millivolts, or -1 if unavailable."""
        ...

    @abstractmethod
    def sys_battery_charging(self) -> bool:
        """Returns True if the battery is currently charging or full."""
        ...

    @abstractmethod
    def sys_sd_disk_gb(self) -> "tuple[float, float, float] | None":
        """Returns (used_gb, free_gb, total_gb) for the SD card, or None if not present."""
        ...

    @abstractmethod
    def sys_backlight(self, level: int) -> None:
        """Set display backlight brightness.

        level: 0 (off) – 100 (full). Values outside this range are clamped.
        Writes to /sys/class/backlight/backlight/brightness via the
        m5stack,pwm-backlight kernel driver. Silences OSError on unsupported targets.
        """
        ...

    @abstractmethod
    def capabilities(self) -> "DeviceCapabilities": ...

    # RF / SubGHz
    @abstractmethod
    def rf_capabilities(self) -> dict:
        """Returns {"has_cc1101": bool, "has_sdr": bool}."""
        ...

    @abstractmethod
    def rf_scan_freq(self, freq_mhz: float, timeout_s: float = 5.0) -> "float | None":
        """Sweep SubGHz frequencies around freq_mhz; return best active frequency (MHz) or None."""
        ...

    @abstractmethod
    def rf_receive(self, freq_mhz: float, timeout_s: float = 10.0) -> "dict | None":
        """Listen on freq_mhz for up to timeout_s; return signal dict or None on timeout.

        Signal dict keys: freq_hz (int), protocol (str), preset (str), key (int),
        bit_len (int), te (int), data (str), manufacturer (str)
        """
        ...

    @abstractmethod
    def rf_transmit(self, signal: dict, freq_mhz: float) -> None:
        """Replay a previously captured signal dict on freq_mhz."""
        ...

    # NFC
    @abstractmethod
    def nfc_capabilities(self) -> dict:
        """Returns {"has_nfc": bool, "protocols": list[str]}."""
        ...

    @abstractmethod
    def nfc_scan(self, timeout_s: float = 3.0) -> "list[dict]":
        """Scan for NFC tags. Returns list of tag dicts.

        Each tag dict: {"uid": str, "type": str, "atqa": str | None, "sak": int | None}
        type is one of: "NFC-A", "NFC-B", "NFC-F", "NFC-V"
        uid is hex string (e.g. "04:AB:CD:EF")
        """
        ...

    # LoRa (SX1262 via SPI — M5Stack Cap-LoRa-1262)
    @abstractmethod
    def lora_capabilities(self) -> dict:
        """Returns {"has_lora": bool, "has_gps": bool, "freq_min_mhz": float, "freq_max_mhz": float}."""
        ...

    @abstractmethod
    def lora_configure(self, freq_mhz: float, sf: int = 9, bw_khz: float = 125.0, cr: int = 5, tx_power: int = 14) -> None:
        """Configure LoRa radio parameters.

        freq_mhz: carrier frequency (868.0–923.0 MHz for SX1262)
        sf: spreading factor 7–12
        bw_khz: bandwidth in kHz (typically 125, 250, 500)
        cr: coding rate denominator 5–8 (i.e. 4/5 … 4/8)
        tx_power: TX power in dBm (–9 to +22)
        """
        ...

    @abstractmethod
    def lora_send(self, payload: bytes) -> None:
        """Transmit payload bytes over LoRa. Blocks until TX done or raises on error."""
        ...

    @abstractmethod
    def lora_receive(self, timeout_s: float = 10.0) -> "dict | None":
        """Listen for one LoRa packet for up to timeout_s.

        Returns dict on success: {"payload": bytes, "rssi": int, "snr": float, "freq_error_hz": int}
        Returns None on timeout.
        """
        ...

    # GPS (ATGM336H-6N via UART — M5Stack Cap-LoRa-1262)
    @abstractmethod
    def gps_read(self, timeout_s: float = 5.0) -> "dict | None":
        """Read current GPS fix. Returns None if no fix within timeout_s.

        Returns dict: {"lat": float, "lon": float, "alt_m": float,
                       "satellites": int, "hdop": float, "speed_kmh": float}
        """
        ...

    # nRF24L01+ (MouseJack / 2.4GHz)
    @abstractmethod
    def nrf24_capabilities(self) -> dict:
        """Returns {"has_nrf24": bool}."""
        ...

    @abstractmethod
    def nrf24_scan(
        self,
        on_target: "Callable[[dict], None]",
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Scan for MouseJack-vulnerable 2.4GHz devices in promiscuous mode.

        Sweeps channels 2–84, parses ESB frames, fingerprints Logitech and
        Microsoft wireless keyboards/mice. Calls on_target for each newly
        discovered device dict:
          {"address": str, "channel": int, "device_type": str}
        device_type: "microsoft" | "ms_encrypted" | "logitech" | "unknown"
        Blocking — call from a worker thread. Returns when stop_flag() is True.
        """
        ...

    @abstractmethod
    def nrf24_inject(self, target: dict, text: str) -> None:
        """Inject keystrokes into a MouseJack-vulnerable target.

        target: dict as returned by nrf24_scan callbacks
        text: plain text to type; each character is converted to HID keystrokes
        Blocking — returns when all keystrokes have been transmitted.
        """
        ...
