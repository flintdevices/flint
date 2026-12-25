from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Callable, ContextManager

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

        Today the helper switches the mode in place and returns *interface* unchanged;
        callers must still use the returned name rather than assume it.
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
        timeout: float | None = None,
    ) -> None:
        """Sniff 802.11 beacon frames on interface, calling on_beacon for each beacon frame received.

        on_beacon receives: {"ssid": str, "bssid": str, "channel": int, "rssi": int}
        Deduplication is the caller's responsibility.
        Returns when stop_flag() returns True or timeout seconds have elapsed.
        A timeout of None keeps the sniff open until stop_flag() returns True.
        """
        ...

    @abstractmethod
    def wifi_beacon_capture_session(
        self,
        interface: str,
        on_beacon: Callable[[dict], None],
        stop_flag: Callable[[], bool],
    ) -> ContextManager[Callable[[float | None], None]]:
        """Open one beacon capture socket for one or more bounded sniff windows.

        The yielded callable performs one capture window, with the same beacon
        schema and timeout behavior as wifi_sniff_beacons(). The socket remains
        open between calls and is closed when the context exits.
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

        Only USB dongles (mt76x2u / ath9k_htc / rt2800usb / rtl8xxxu drivers)
        support monitor mode. Returns None if no compatible dongle is present.
        """
        ...

    @abstractmethod
    def wifi_interfaces(self) -> list[dict]:
        """List monitor-capable wireless interfaces with their current mode.

        Each entry is ``{"name": str, "mode": "managed" | "monitor", "usb": bool}``.
        Only interfaces whose phy advertises monitor support are returned, so the
        list is empty on hardware that cannot do monitor mode.
        Raises FlintHWUnavailableError when the wireless subsystem cannot be queried.
        """
        ...

    @abstractmethod
    def wifi_is_usb_dongle_iface(self, interface: str) -> bool:
        """Return True if interface is backed by a supported USB dongle driver."""
        ...

    @abstractmethod
    def wifi_nexmon_fw_active(self) -> bool:
        """True if the onboard chip's live SDIO firmware is the nexmon-patched build.

        CYW43439 native-chip monitor mode (no DKMS, no kernel module
        replacement — see flintdevices/nexmon, flint-cpz branch). A live
        filesystem probe, not a cached flag.
        """
        ...

    @abstractmethod
    def wifi_nexmon_activation_pending_reboot(self) -> bool:
        """True if Activate copied the patched firmware onto disk but the
        device has not rebooted since — brcmfmac only reads firmware at
        probe time, so it is still running the old image in memory.
        wifi_nexmon_fw_active() is False in this state; this method tells
        a caller *why*, so the UI can ask for a reboot instead of Activate
        again.
        """
        ...

    @abstractmethod
    def wifi_nexmon_activate_firmware(self) -> None:
        """Copy the nexmon-patched firmware over the live SDIO firmware.

        Does not reboot — the caller must reboot before monitor mode works.
        Raises FlintHWUnavailableError if the copy fails.
        """
        ...

    @abstractmethod
    def wifi_nexmon_restore_firmware(self) -> None:
        """Restore the onboard chip's stock firmware from the packaged backup.

        Does not reboot. Raises FlintHWUnavailableError if the restore fails.
        """
        ...

    @abstractmethod
    def wifi_nexmon_active(self) -> bool:
        """True if nexmon monitor mode is currently toggled on."""
        ...

    @abstractmethod
    def wifi_nexmon_swap(self, enable: bool) -> None:
        """Toggle nexmon monitor mode on/off.

        Only safe when wifi_nexmon_fw_active() is True — toggling against
        stock firmware hangs the SDIO bus (confirmed on hardware).
        """
        ...

    @abstractmethod
    def wifi_nexmon_last_rssi_mac(self) -> "tuple[int | None, str | None]":
        """Return (rssi, mac) of the most recently received 802.11 frame.

        Reads two custom vendor IOCTLs (NEX_GET_LAST_RSSI, NEX_GET_LAST_MAC)
        added to the nexmon firmware patch — captured on every frame while
        -m1 passive monitor mode runs, with no radiotap/xmit involved (that
        path crashes the SDIO bus on this chip; see flintdevices/nexmon,
        flint-cpz branch). Requires wifi_nexmon_active() to be True — the
        values are stale/sentinel otherwise.

        mac is a lowercase colon-separated string (e.g. "ea:a2:c7:0e:30:ae").
        Returns (None, None) if the read fails for any reason.
        """
        ...

    @abstractmethod
    def wifi_nexmon_set_channel(self, channel: int) -> None:
        """Set the onboard chip's channel (1-14) while nexmon monitor mode is on.

        Confirmed working on hardware (issue #176): `nexutil -k<channel>/20`
        sets the chanspec correctly, but only once NetworkManager has let go
        of wlan0. Requires wifi_nexmon_active() to be True. Raises
        FlintHWUnavailableError if the underlying nexutil call fails.

        Callers that hop channels in a loop must not call this within ~3s
        of a capture session just ending on this interface — doing so
        reproducibly hangs the SDIO bus (see project memory
        "project-nexmon-backlog-closed-2026-12-12").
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
    def ir_send(self, pattern: bytes, freq_hz: int = 38000, duty_cycle: float | None = None) -> None:
        """Transmit a uint16-BE mark/space pattern. duty_cycle is a fraction (0.33) or None."""
        ...

    @abstractmethod
    def ir_receive(self, timeout: float) -> "dict | None":
        """Returns {"freq": int, "data": bytes} or None on timeout.

        data: timings as uint16 big-endian (mark, space, ...) in microseconds.
        freq: carrier frequency in Hz; defaults to 38000 if driver does not report.
        """
        ...

    # Sound
    @abstractmethod
    def sound_beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        """Plays a short single-tone beep. On real hardware this blocks for
        much longer than duration_ms -- see RealSoundHAL's _LEAD_IN_MS: the
        CardputerZero's speaker amp needs a silent lead-in before anything
        is audible, so the call includes that wait (confirmed on real
        hardware, 2026-12-03). Call from a worker thread, never from the
        main render loop.
        """
        ...

    @abstractmethod
    def sound_notify(self) -> None:
        """Plays flint's event-notification sound (tag found, signal
        captured, device detected, ...) -- a short chord sweep, not a
        single-tone beep(). Same real-hardware lead-in/blocking behavior
        and threading rule as sound_beep().
        """
        ...

    @abstractmethod
    def sound_pulse(
        self,
        next_pulse: "Callable[[], tuple[float, int]]",
        duration_ms: int,
        stop_flag: "Callable[[], bool]",
    ) -> None:
        """Plays a repeating beep on one continuous audio stream until
        stop_flag() is True, so the amp lead-in is paid once. next_pulse()
        returns (interval_seconds, freq_hz) and is asked before every pulse.
        Blocking: call from a worker thread.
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

    @abstractmethod
    def hid_configure_gadget(self, manufacturer: str, product: str, vid: str, pid: str) -> None:
        """Reconfigure the USB HID gadget's identity (manufacturer/product strings,
        4-hex-digit vid/pid) and persist it for the next boot."""
        ...

    @abstractmethod
    def hid_bind_gadget(self) -> None:
        """Bind the (already-created, boot-inert) USB HID gadget to the UDC so it
        enumerates to a connected host. Call when BadKB starts using it."""
        ...

    @abstractmethod
    def hid_unbind_gadget(self) -> None:
        """Unbind the USB HID gadget from the UDC, freeing it for stock USB
        behavior (e.g. ADB). Call when BadKB stops using it."""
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
    def sys_reboot(self) -> None:
        """Reboot the device now.

        Used after a firmware swap that only takes effect at boot. Raises
        FlintHWUnavailableError if the reboot could not be scheduled. The mock
        records the request instead of rebooting its host process.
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
        """Listen at exactly freq_mhz for up to timeout_s; return freq_mhz once RSSI
        crosses the detection threshold, or None on timeout. Checks one frequency —
        sweeping a band is the caller's job (see tools/rf/rf_scan.py's sweep loop).
        """
        ...

    @abstractmethod
    def rf_rssi_at(self, freq_mhz: float) -> float:
        """Tune to freq_mhz and return one quick RSSI sample in dBm (no wait/threshold).

        For sweeping many frequencies to find the strongest one (spectrum views),
        not for "is there a signal here" — use rf_scan_freq for that.
        """
        ...

    @abstractmethod
    def rf_receive(self, freq_mhz: float, timeout_s: float = 10.0, preset: str = "ook") -> "dict | None":
        """Listen on freq_mhz for up to timeout_s; return signal dict or None on timeout.

        `preset` selects the CC1101 modem format: "ook" (default, AM650),
        "fm238" or "fm476" (2-FSK, automotive FM-registry protocols).

        Signal dict keys: freq_hz (int), protocol (str), preset (str), key (int),
        bit_len (int), te (int), data (str), manufacturer (str)
        """
        ...

    @abstractmethod
    def rf_transmit(self, signal: dict, freq_mhz: float) -> None:
        """Replay a previously captured signal dict on freq_mhz.

        The modem format is taken from signal["preset"] (Flipper-style long or
        short name); unrecognized or missing values fall back to OOK.
        """
        ...

    @abstractmethod
    def rf_record(
        self,
        freq_mhz: float,
        stop: "Callable[[], bool]",
        on_pulses: "Callable[[list[int]], None]",
        max_s: float = 60.0,
        preset: str = "ook",
    ) -> "dict | None":
        """Record everything on freq_mhz until stop() is true (Read RAW).

        `preset` selects the CC1101 modem format: "ook" (default, AM650),
        "fm238" or "fm476" (2-FSK, automotive FM-registry protocols).

        Unlike rf_receive, frames are not split: silences between repeats are kept
        (capped at 100 ms each). New pulses are passed to on_pulses in batches, from
        the calling thread, for a live waveform. Stops by itself after max_s seconds
        or a pulse cap, setting "truncated": True. Returns the rf_receive signal dict
        (protocol "RAW") plus "truncated", or None if nothing was captured.
        """
        ...

    # NFC
    @abstractmethod
    def nfc_capabilities(self) -> dict:
        """Returns {"has_nfc": bool, "protocols": list[str]}.

        When has_nfc is False the dict may also carry "error": str, the reason
        the hardware is unavailable (e.g. a missing SPI node).
        """
        ...

    @abstractmethod
    def nfc_scan(
        self, timeout_s: float = 3.0,
        on_detected: "Callable[[dict], None] | None" = None,
    ) -> "list[dict]":
        """Scan for NFC tags. Returns list of tag dicts.

        Each tag dict: {"uid": str, "type": str, "atqa": str | None, "sak": int | None}
        type is one of: "NFC-A", "NFC-B", "NFC-F", "NFC-V"
        uid is hex string (e.g. "04:AB:CD:EF")
        Type 2 tags may also carry "ndef" (dict) and "version" (bytes, the 8-byte
        GET_VERSION reply identifying the exact chip); both are omitted when the
        tag does not provide them. ISO-DEP tags (sak & 0x20) may carry "ats"
        (bytes, the raw ATS reply including its TL byte) when RATS succeeded.

        `on_detected({"uid","type","atqa","sak"})`, when given, fires once
        anticollision/SELECT succeeds -- before the slower follow-up reads
        (an NTAG215's full 135-page dump can take a noticeable moment) --
        so a caller can tell the person to hold the tag still instead of
        showing a generic "place a tag" prompt right up to the moment it's
        fully read (found 2026-12-02: the Read screen had no way to know a
        tag had even been detected until the whole scan() call returned).
        """
        ...

    @abstractmethod
    def nfc_apdu_select(self, timeout_s: float = 5.0) -> "dict | None":
        """Waits up to timeout_s for an ISO-DEP (14443-4A) tag, selects it and
        performs RATS. Returns {"uid","atqa","sak","ats"} and leaves the tag
        selected -- the RF field stays on and the tag stays active -- until
        nfc_apdu_close() is called or another nfc_* method takes the field
        back over. Returns None if no ISO-DEP tag answered in time.
        """
        ...

    @abstractmethod
    def nfc_apdu_transceive(self, apdu: bytes, timeout_s: float = 3.0) -> "bytes | None":
        """Sends one C-APDU to the tag selected by nfc_apdu_select() and
        returns the full R-APDU (data + SW1SW2), reassembling any ISO14443-4
        chained response transparently.

        Returns None if this one exchange failed (a dropped/garbled frame,
        or the tag had nothing to say to this command) -- the session is
        left open, since the tag is presumably still selected; callers
        running several commands in a row (e.g. an EMV read) should treat
        this as "skip this one" and keep going rather than re-selecting.

        Raises RuntimeError if no tag is currently selected (call
        nfc_apdu_select() first) or if the exchange desyncs badly enough
        that the session cannot continue (an unexpected R-block, or the
        WTX/chaining exchange for one command never terminates) -- in both
        of those cases the session is closed and a fresh nfc_apdu_select()
        is required.

        Raises ValueError if apdu is too long to fit a single frame (C-APDU
        chaining is not implemented -- short commands only).
        """
        ...

    @abstractmethod
    def nfc_apdu_close(self) -> None:
        """Deselects the tag opened by nfc_apdu_select() and stops the RF
        field. Safe to call when no session is open."""
        ...

    @abstractmethod
    def nfc_write_ndef(
        self, message: bytes, timeout_s: float = 5.0,
        on_progress: "Callable[[int, int], None] | None" = None,
        stop: "Callable[[], bool] | None" = None,
    ) -> "dict | None":
        """Waits up to timeout_s for a Type 2 (Ultralight/NTAG-compatible,
        SAK 0x00) tag already formatted with an NDEF Capability Container,
        and overwrites its NDEF TLV with `message`.

        Returns {"uid": str, "written": bool, "reason": "str | None"} once a
        tag is found: written=False with a human-readable "reason" covers
        every expected failure (not Type 2, not NDEF-formatted, read-only,
        or message too large for the tag's capacity) without raising.
        Returns None if no tag was presented within timeout_s, or if `stop`
        starts returning True while still waiting for one -- a caller BACKing
        out of a 15s wait must not have to wait the rest of it out (issue
        found 2026-12-02: BACK was previously ignored outright while this
        call was in flight).

        `on_progress(pages_done, pages_total)`, when given, is called after
        each page is written and verified by read-back -- lets a caller
        show a real ProgressBar instead of an indeterminate spinner.

        Formatting a blank (non-NDEF) tag is out of scope: the tag's real
        memory layout cannot be safely guessed from the wire, only read from
        an existing Capability Container.
        """
        ...

    @abstractmethod
    def nfc_mifare_classic_auth(
        self, block: int, key: bytes, key_type: str, timeout_s: float = 3.0,
    ) -> bool:
        """Selects a MIFARE Classic tag and authenticates for the sector
        containing `block`, using `key` (6 bytes) and `key_type` ("A" or
        "B"). On success the tag stays selected and authenticated for that
        sector until nfc_mifare_classic_close() is called, a different
        sector is authenticated (replacing the session), or the field is
        otherwise dropped -- nfc_mifare_classic_read_block() can then be
        called for any block in that sector.

        Returns False (never raises) for: no tag present, a wrong key, or
        any protocol-level failure -- a dictionary attack tries many keys
        in a row and a failed attempt is the expected, common case, not an
        error condition.

        Raises ValueError if key is not 6 bytes or key_type is not "A"/"B".
        """
        ...

    @abstractmethod
    def nfc_mifare_classic_read_block(self, block: int) -> "bytes | None":
        """Reads one 16-byte block from the sector last authenticated by
        nfc_mifare_classic_auth(). Returns None on any failure (desync, a
        CRC mismatch, the tag going silent) -- treat it the same as an
        auth failure; the session may no longer be usable afterwards.

        Raises RuntimeError if no sector is currently authenticated.
        """
        ...

    @abstractmethod
    def nfc_mifare_classic_close(self) -> None:
        """Deselects the tag opened by nfc_mifare_classic_auth() and stops
        the RF field. Safe to call when no session is open. Mirrors
        nfc_apdu_close()."""
        ...

    @abstractmethod
    def nfc_emulate(
        self, tag: dict, stop: "Callable[[], bool]",
        on_event: "Callable[[dict], None] | None" = None,
    ) -> None:
        """Configures the NFC-A radio as a passive target and replays
        `tag`'s UID/ATQA/SAK (and, when `tag` carries a "pages" entry, its
        Type 2 memory via live READ/WRITE) to a real reader, blocking until
        `stop()` returns True.

        Any Type 2 WRITE lands only on an in-memory copy of `tag["pages"]`
        -- nothing is written back to `tag` itself or persisted anywhere.

        `on_event`, when given, is called for each reader interaction:
        {"kind": "selected"}, {"kind": "read"/"write", "page": int}, or
        {"kind": "halted"}. A single malformed/misread reader frame is
        swallowed, not raised -- a real reader retries on its own.

        Returns normally once `stop()` fires. Raises only for a hard HAL
        failure (the radio itself not responding), never for a normal stop.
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
