from __future__ import annotations
from flint.core.i18n import N_, tr

import glob
import shutil
import statistics
import tempfile
import threading
import time
from collections import deque
from typing import TYPE_CHECKING, Any, Callable

from flint.core.nav_mixin import NavigationMixin
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import ACTION_BAR_H, HINT_H, render_action_bar, render_key_hints
from flint.ui.monitor_source_gate import MonitorSourceGate
from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ROW_H, LineChart, RadarPulse, ScrollableTable, SignalMeter
from tools.wifi._airodump import parse_airodump_csv
from tools.wifi._iface import (
    enter_monitor_mode,
    exit_monitor_mode,
    monitor_source_ready,
    run_onboard_channel_sweep,
)

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 2
_CONTENT_TOP = _HEADER_H + _PAD_Y
_ACTION_BAR_BOTTOM_OFFSET = ACTION_BAR_H + 1

_POLL_INTERVAL = 0.5
# Each rssi-mac poll forks two nexutil processes against the same SDIO chip.
# The HAL serializes these calls; keep the poll limited to an active hunt so
# ordinary discovery scans do not make unnecessary IOCTLs.
_ONBOARD_RSSI_POLL_S = 1.0
_ONBOARD_RSSI_IDLE_S = 0.5

# RSSI -> beep mapping (docs/superpowers/specs/2026-12-11-device-finder-design.md)
_MIN_DBM = -90.0
_MAX_DBM = -35.0
_MAX_INTERVAL_S = 1.4
_MIN_INTERVAL_S = 0.12
_MIN_FREQ_HZ = 700
_MAX_FREQ_HZ = 1800
_BEEP_DURATION_MS = 80
_MAX_CHART_SAMPLES = 60
# Readings older than this no longer describe where the target is.
_STALE_S = 8.0
_MEDIAN_WINDOW = 5
# A single stray reading (multipath/reflection can briefly inflate one
# packet's reported power even far from the real target) must never flip
# "FOUND!" on its own — require this many fresh samples to agree first.
_MIN_FOUND_SAMPLES = 3


def is_valid_rssi(value: "int | None") -> bool:
    """airodump-ng reports -1 (and the parser -100) when power is unknown."""
    return value is not None and -100 < value < -1


def rssi_to_beep(rssi: "int | float | None") -> tuple[float, int]:
    """Map an RSSI reading to (interval_seconds, freq_hz) for the hunt beep.

    None (no reading) and anything at/below _MIN_DBM gets the slowest,
    lowest-pitched beep. At/above _MAX_DBM gets the fastest, highest-pitched
    ("FOUND") beep. Linear in between, clamped.
    """
    if rssi is None:
        return _MAX_INTERVAL_S, _MIN_FREQ_HZ
    frac = (float(rssi) - _MIN_DBM) / (_MAX_DBM - _MIN_DBM)
    frac = max(0.0, min(1.0, frac))
    interval = _MAX_INTERVAL_S + (_MIN_INTERVAL_S - _MAX_INTERVAL_S) * frac
    freq = round(_MIN_FREQ_HZ + (_MAX_FREQ_HZ - _MIN_FREQ_HZ) * frac)
    return interval, freq


@flint_tool
class DeviceFinder(NavigationMixin):
    id = "device_finder"
    name = N_('Device Finder')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_("Find a Wi-Fi device by walking toward it — pick a network (hidden ones\nshow up too) or one of its connected clients, then listen: the beep\nspeeds up and rises in pitch as you get closer.\n\n# Controls\nOK / 4  Open the selected network's clients\n5       Hunt the selected network directly (it may be the device itself)\n▲▼      Scroll\nESC     Exit\n")

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._lock = threading.Lock()
        self._aps: dict[str, dict] = {}
        self._clients: list[dict] = []
        self._readings: dict[str, deque[tuple[float, int]]] = {}
        self._stamps: dict[str, tuple] = {}
        self._focus_bssid: "str | None" = None
        self._channel_lock: "tuple[str, int] | None" = None
        self._running = False
        self._error: str | None = None
        self._monitor_source: str = "dongle"
        self._selected_bssid: "str | None" = None
        self._selected_client = 0
        self._net_table: ScrollableTable | None = None
        self._cli_table: ScrollableTable | None = None
        self._spawn_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._mon_iface: str | None = None
        self._iface: str = ""
        self._hunt_target: dict | None = None
        self._hunt_active = False
        self._hunt_thread: threading.Thread | None = None
        self._hunt_view = "meter"
        self._samples: deque[float] = deque(maxlen=_MAX_CHART_SAMPLES)
        self._last_rssi: "int | None" = None
        self._last_interval: float = _MAX_INTERVAL_S
        self._last_sample_count: int = 0
        self._muted: bool = False

    def init(self, ctx: "FlintContext") -> None:
        self._gate.check(ctx)
        self._ctx = ctx
        self._running = True
        self._error = None
        self._aps = {}
        self._reset_capture_state()
        self._selected_bssid = None
        self._selected_client = 0
        self._nav_init("networks")
        mac_w = int(_default_font(Theme().font_size_xs).getlength("00:11:22:33:44:55")) + 8
        self._net_table = ScrollableTable(
            columns=[tr('BSSID'), tr('ESSID'), tr('CH'), tr('ENC')],
            col_widths=[mac_w, 108, 28, 40],
        )
        self._cli_table = ScrollableTable(
            columns=[tr('MAC'), tr('VENDOR'), tr('PWR'), tr('PKTS')],
            col_widths=[mac_w, 92, 36, 38],
        )
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._worker_thread = threading.Thread(target=self._worker, args=(self._iface,), daemon=True)
        self._worker_thread.start()

    def _worker(self, iface: str) -> None:
        try:
            if not iface:
                self._error = "No wlan interface"
                self._running = False
                return

            self._monitor_source = PrefsStore.load().monitor_source
            if not monitor_source_ready(self._ctx):
                self._error = "Selected monitor source is unavailable"
                return
            self._mon_iface = enter_monitor_mode(self._ctx, iface)

            if self._monitor_source == "onboard":
                self._worker_onboard(self._mon_iface)
            else:
                self._worker_dongle(self._mon_iface)

        except Exception as e:
            self._error = str(e)
        finally:
            self._running = False

    def _reset_capture_state(self) -> None:
        self._clients = []
        self._readings = {}
        self._stamps = {}
        self._focus_bssid = None
        self._channel_lock = None

    def _worker_dongle(self, mon_iface: str) -> None:
        while self._running:
            self._capture_until_lock_changes(mon_iface, self._channel_lock)

    def _capture_until_lock_changes(
        self, mon_iface: str, lock: "tuple[str, int] | None"
    ) -> None:
        # A private directory per capture: no stale CSV, no predictable /tmp path.
        workdir = tempfile.mkdtemp(prefix="flint_devfinder_")
        prefix = f"{workdir}/scan"
        argv = [
            "airodump-ng", mon_iface,
            "--write", prefix,
            "--output-format", "csv",
            "--write-interval", "1",
            "-a",
        ]
        if lock is not None:
            # Staying on the AP's channel is what makes client data frames visible.
            argv += ["--bssid", lock[0], "--channel", str(lock[1])]

        def stop() -> bool:
            return not self._running or self._channel_lock != lock

        spawn_result: dict[str, int] = {}

        def _run_airodump() -> None:
            spawn_result["code"] = self._ctx.hal.sys_spawn(argv, lambda _: None, stop)

        self._spawn_thread = threading.Thread(target=_run_airodump, daemon=True)
        self._spawn_thread.start()
        try:
            while not stop():
                csv_files = sorted(glob.glob(prefix + "*.csv"))
                if csv_files:
                    self._merge_capture(*parse_airodump_csv(csv_files[-1]))
                # airodump-ng exiting before it ever wrote a network out
                # (most often: the binary is missing cap_net_raw/
                # cap_net_admin and died on socket(PF_PACKET) — see
                # docs/privilege-model.md) would otherwise poll this empty
                # glob forever with no visible error.
                if not self._spawn_thread.is_alive():
                    with self._lock:
                        found_any = bool(self._aps)
                    if not found_any:
                        code = spawn_result.get("code")
                        self._error = (
                            f"airodump-ng exited (code {code}) without finding "
                            "any networks — it may be missing cap_net_raw/cap_net_admin"
                        )
                        self._running = False
                    return
                time.sleep(_POLL_INTERVAL)
        finally:
            # No timeout: a new capture must never start while this one's
            # airodump-ng is still alive, or both fight over the monitor
            # interface's channel (seen on real hardware as a blank client
            # list and an RSSI that bounces between 0% and "found").
            self._spawn_thread.join()
            shutil.rmtree(workdir, ignore_errors=True)

    def _merge_capture(self, clients: list[dict], aps: dict[str, dict]) -> None:
        """Keep everything seen so far: a locked capture only reports one AP."""
        with self._lock:
            for bssid, ap in aps.items():
                old = self._aps.get(bssid)
                if old and ap["essid"] == "<hidden>":
                    ap["essid"] = old["essid"]
                self._aps[bssid] = ap
            merged = {c["mac"]: c for c in self._clients}
            merged.update({c["mac"]: c for c in clients})
            self._clients = list(merged.values())
            for mac, entry in [*aps.items(), *((c["mac"], c) for c in clients)]:
                stamp = (entry.get("last_seen"), entry["power"])
                if self._stamps.get(mac) != stamp:
                    self._stamps[mac] = stamp
                    self._add_reading(mac, entry["power"])

    def _add_reading(self, mac: str, rssi: int) -> None:
        """Caller must hold self._lock."""
        if is_valid_rssi(rssi):
            history = self._readings.setdefault(mac, deque(maxlen=_MEDIAN_WINDOW))
            history.append((time.monotonic(), rssi))

    def _locked_channel(self) -> "int | None":
        lock = self._channel_lock
        return lock[1] if lock else None

    def _update_channel_lock(self) -> None:
        lock = None
        if self.current_view != "networks" and self._focus_bssid:
            with self._lock:
                channel = self._aps.get(self._focus_bssid, {}).get("channel", 0)
            if channel > 0:
                lock = (self._focus_bssid, channel)
        self._channel_lock = lock

    def _worker_onboard(self, mon_iface: str) -> None:
        """Onboard nexmon has no airodump-ng equivalent: no radiotap means
        no per-client correlation (see ADR-0033, project memory
        "project-nexmon-cyw43439-radiotap-crash-bisection"). Networks come
        from wifi_sniff_beacons (SSID/BSSID/channel — encryption stays
        unknown); there is no client list onboard, ever.

        RSSI for whichever AP the hunt screen is tracking is
        opportunistically refreshed by a background poll of
        wifi_nexmon_last_rssi_mac(). That IOCTL reports a single global
        "most recent frame" value overwritten by *every* frame received,
        not just the hunted AP's, so a reading is only ever applied after
        matching its MAC against an already-discovered AP — a stale/
        foreign reading is silently dropped rather than risk pointing the
        hunt beep at the wrong device.
        """
        poll_thread = threading.Thread(target=self._poll_onboard_rssi, daemon=True)
        poll_thread.start()

        def on_hop_error(exc: Exception) -> None:
            self._error = f"Channel hop: {exc}"
            self._running = False

        try:
            run_onboard_channel_sweep(
                self._ctx,
                mon_iface,
                self._on_onboard_beacon,
                lambda: not self._running,
                on_hop_error,
                locked_channel=self._locked_channel,
            )
        finally:
            poll_thread.join(timeout=2.0)

    def _on_onboard_beacon(self, beacon: dict) -> None:
        bssid = beacon.get("bssid") or ""
        if not bssid:
            return
        with self._lock:
            entry = self._aps.setdefault(bssid, {"essid": "", "channel": 0, "encryption": "?", "power": None})
            entry["essid"] = beacon.get("ssid") or entry["essid"]
            if beacon.get("channel"):
                entry["channel"] = beacon["channel"]

    def _poll_onboard_rssi(self) -> None:
        while self._running:
            if not self._hunt_active:
                time.sleep(_ONBOARD_RSSI_IDLE_S)
                continue
            try:
                rssi, mac = self._ctx.hal.wifi_nexmon_last_rssi_mac()
            except Exception:
                rssi, mac = None, None
            if rssi is not None and mac:
                with self._lock:
                    for bssid, ap in self._aps.items():
                        if bssid.lower() == mac.lower():
                            ap["power"] = rssi
                            self._add_reading(bssid, rssi)
                            break
            time.sleep(_ONBOARD_RSSI_POLL_S)

    def deinit(self, ctx: "FlintContext") -> None:
        self._running = False
        self._stop_hunt()
        # No timeout here either: exit_monitor_mode() below must never run
        # while airodump-ng is still using the interface.
        if self._spawn_thread and self._spawn_thread.is_alive():
            self._spawn_thread.join()
        self._spawn_thread = None
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join()
        self._worker_thread = None
        if self._mon_iface:
            try:
                exit_monitor_mode(ctx, self._mon_iface)
            except Exception:
                pass
            self._mon_iface = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._running:
            emit({"type": "line", "text": "device finder is already running"})
            return
        if not monitor_source_ready(ctx):
            emit({"type": "line", "text": "monitor mode not available"})
            emit({"type": "result", "data": {"error": "monitor mode not available"}})
            return

        self._ctx = ctx
        self._running = True
        self._error = None
        self._aps = {}
        self._reset_capture_state()
        ifaces = ctx.hal.sys_net_interfaces() or []
        self._iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "wlan0")
        self._worker_thread = threading.Thread(target=self._worker, args=(self._iface,), daemon=True)
        self._worker_thread.start()
        emit({"type": "line", "text": f"device finder starting: iface={self._iface}"})

        reported = 0
        while self._running and not should_stop():
            with self._lock:
                count = len(self._aps)
            if count != reported:
                emit({"type": "line", "text": f"networks seen: {count}"})
                reported = count
            time.sleep(0.5)

        self.deinit(ctx)

        error = self._error
        if error:
            emit({"type": "line", "text": f"error: {error}"})
        with self._lock:
            aps = dict(self._aps)
            clients = list(self._clients)
        emit({"type": "result", "data": {"aps": aps, "clients": clients}})

    # ---- data helpers ----

    def _networks(self) -> list[tuple[str, dict]]:
        with self._lock:
            return sorted(self._aps.items())

    def _selected_network_index(self, networks: list[tuple[str, dict]]) -> int:
        """Index of the anchored BSSID in *networks*, defaulting to 0.

        Anchoring the selection to a BSSID (not a raw list position) keeps the
        highlighted row pinned to the same network while _aps grows and a new
        discovery reshuffles sorted()'s order — a plain index would otherwise
        silently point at a different row than the one last rendered.
        """
        if self._selected_bssid is not None:
            for i, (bssid, _ap) in enumerate(networks):
                if bssid == self._selected_bssid:
                    return i
        return 0

    def _selected_network_bssid(self) -> "str | None":
        networks = self._networks()
        if not networks:
            return None
        return networks[self._selected_network_index(networks)][0]

    def _network_clients(self, bssid: "str | None") -> list[dict]:
        if not bssid:
            return []
        with self._lock:
            return [c for c in self._clients if c["bssid"] == bssid]

    def _clamp_table_scroll(self, table: ScrollableTable, selected: int, rect_h: int) -> None:
        max_rows = max(1, (rect_h - ROW_H) // ROW_H)
        if selected < table.scroll_offset:
            table.scroll_offset = selected
        elif selected >= table.scroll_offset + max_rows:
            table.scroll_offset = selected - max_rows + 1

    # ---- render ----

    def render(self, c: "ScaledDraw", img, theme=None) -> None:
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        title = {
            "networks": tr("NETWORKS"),
            "clients": tr("CLIENTS"),
            "hunt": tr("HUNT"),
        }[self.current_view]
        draw_tool_header(c, img, title, title_color=_t.accent, bg_color=_t.status_bg)

        if self._error:
            draw_alert(
                img,
                (_PAD_X, _CONTENT_TOP, w - _PAD_X, h - HINT_H - _PAD_Y),
                self._error,
                draw=c,
                variant="error",
                font=font_xs,
            )
            render_key_hints(c, img, [("ESC", tr('Exit'))], text_color=_t.muted)
            return

        content_top = _CONTENT_TOP
        content_h = h - content_top - _ACTION_BAR_BOTTOM_OFFSET

        if self.current_view == "networks":
            self._render_networks(c, img, content_top, content_h, w, font_xs, _t)
        elif self.current_view == "clients":
            self._render_clients(c, img, content_top, content_h, w, font_xs, _t)
        else:
            self._render_hunt(c, img, content_top, content_h, w, font_sm, font_xs, _t)

    def _render_networks(self, c, img, content_top, content_h, w, font_xs, _t) -> None:
        networks = self._networks()
        if not networks:
            c.text(
                (_PAD_X, content_top + 8),
                tr('Scanning for networks...') if self._running else tr('No networks found'),
                font=font_xs,
                fill=WARNING if self._running else _t.muted,
            )
        else:
            rows = []
            for bssid, ap in networks:
                rows.append([
                    bssid[-8:],
                    (ap.get("essid") or "<hidden>")[:13],
                    str(ap.get("channel", 0)),
                    (ap.get("encryption") or "?")[:4],
                ])
            idx = self._selected_network_index(networks)
            self._selected_bssid = networks[idx][0]
            assert self._net_table is not None
            self._net_table.rows = rows
            self._net_table.selected_index = idx
            self._clamp_table_scroll(self._net_table, idx, content_h)
            self._net_table.render(c, img, rect=(0, content_top, w, content_h))

        render_action_bar(
            c, img, [tr('Open'), tr('Hunt')],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def _render_clients(self, c, img, content_top, content_h, w, font_xs, _t) -> None:
        bssid = self._focus_bssid or self._selected_network_bssid()
        clients = self._network_clients(bssid)
        if not clients:
            msg = (
                tr('Client list needs a USB monitor dongle')
                if self._monitor_source == "onboard"
                else tr('No devices connected to this network yet')
            )
            c.text(
                (_PAD_X, content_top + 8),
                msg,
                font=font_xs,
                fill=_t.muted,
            )
        else:
            rows = [
                [cl["mac"][-8:], (cl["vendor"] or "Unknown")[:12], str(cl["power"]) if is_valid_rssi(cl["power"]) else "?", str(cl["packets"])]
                for cl in clients
            ]
            assert self._cli_table is not None
            self._cli_table.rows = rows
            self._cli_table.selected_index = self._selected_client
            self._clamp_table_scroll(self._cli_table, self._selected_client, content_h)
            self._cli_table.render(c, img, rect=(0, content_top, w, content_h))

        render_action_bar(
            c, img, [tr('Hunt'), tr('Net')],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def _render_hunt(self, c, img, content_top, content_h, w, font_sm, font_xs, _t) -> None:
        target = self._hunt_target
        label = (target["label"][:26] if target else tr('?'))
        c.text((_PAD_X, content_top), label, font=font_sm, fill=_t.accent)

        rssi = self._last_rssi
        interval = self._last_interval
        found = self.is_found()

        area_top = content_top + 16
        area_h = content_h - 16

        if self._hunt_view == "chart":
            with self._lock:
                samples = list(self._samples)
            if len(samples) >= 2:
                chart = LineChart(samples=samples, label=tr('dBm'), color=_t.accent)
                chart.render(c, img, (_PAD_X, area_top, w - _PAD_X * 2, area_h))
            else:
                c.text((_PAD_X, area_top + 4), tr('COLLECTING DATA...'), font=font_sm, fill=_t.muted)
        else:
            meter_h = 14
            # lo/hi match this module's own _MIN_DBM/_MAX_DBM, not the
            # widget's default (-110/-40) — the meter's WEAK/FAIR/STRONG
            # word must agree with what the beep is doing, not use a
            # different scale that happens to also produce a color.
            SignalMeter(dbm=float(rssi) if rssi is not None else None, lo=_MIN_DBM, hi=_MAX_DBM).render(
                c, img, (_PAD_X, area_top, w - _PAD_X * 2, meter_h)
            )
            pulse_top = area_top + meter_h + 4
            pulse_h = area_h - meter_h - 4
            if pulse_h > 10:
                phase = (time.monotonic() % interval) / interval
                RadarPulse(phase=phase, color=_t.accent).render(
                    c, img, (_PAD_X, pulse_top, w - _PAD_X * 2, pulse_h)
                )
            if found:
                found_w = int(c.textlength("FOUND!", font=font_sm))
                c.text(((w - found_w) // 2, pulse_top + 2), tr('FOUND!'), font=font_sm, fill=SUCCESS)

        render_action_bar(
            c, img, [tr('Chart'), tr('Unmute') if self._muted else tr('Mute')],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    # ---- input ----

    def on_key(self, ctx: "FlintContext", key: str) -> "str | None":
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)

        result = self._dispatch_key(key)
        self._update_channel_lock()
        return result

    def _dispatch_key(self, key: str) -> "str | None":
        view = self.current_view

        if view == "networks":
            return self._on_key_networks(key)
        if view == "clients":
            return self._on_key_clients(key)
        return self._on_key_hunt(key)

    def _on_key_networks(self, key: str) -> "str | None":
        if key == KEY1:
            key = "OK"
        networks = self._networks()
        idx = self._selected_network_index(networks)
        if key == "OK":
            if networks:
                self._selected_client = 0
                self._focus_bssid = networks[idx][0]
                self._nav_push("clients")
        elif key == KEY2:
            if networks:
                bssid, ap = networks[idx]
                self._focus_bssid = bssid
                self._start_hunt("ap", bssid, ap.get("essid") or "<hidden>")
        elif key == "UP":
            if networks:
                self._selected_bssid = networks[max(0, idx - 1)][0]
        elif key == "DOWN":
            if networks:
                self._selected_bssid = networks[min(len(networks) - 1, idx + 1)][0]
        elif key == "BACK":
            return self._nav_pop()
        return None

    def _on_key_clients(self, key: str) -> "str | None":
        if key == KEY1:
            key = "OK"
        bssid = self._focus_bssid or self._selected_network_bssid()
        clients = self._network_clients(bssid)
        if key == "OK":
            if clients and 0 <= self._selected_client < len(clients):
                cl = clients[self._selected_client]
                self._start_hunt("client", cl["mac"], cl["mac"])
        elif key == KEY2:
            ap = dict(self._networks()).get(bssid or "")
            if bssid and ap:
                self._start_hunt("ap", bssid, ap.get("essid") or "<hidden>")
        elif key == "UP":
            self._selected_client = max(0, self._selected_client - 1)
        elif key == "DOWN":
            self._selected_client = min(max(0, len(clients) - 1), self._selected_client + 1)
        elif key == "BACK":
            return self._nav_pop()
        return None

    def _on_key_hunt(self, key: str) -> "str | None":
        if key == KEY1:
            self._hunt_view = "chart" if self._hunt_view == "meter" else "meter"
        elif key == KEY2:
            self._muted = not self._muted
        elif key == "BACK":
            self._stop_hunt()
            return self._nav_pop()
        return None

    # ---- hunt ----

    def _fresh_readings(self) -> list[int]:
        """Valid readings for the current hunt target within _STALE_S."""
        target = self._hunt_target
        if target is None:
            return []
        oldest = time.monotonic() - _STALE_S
        with self._lock:
            history = self._readings.get(target["mac"], ())
            return [rssi for seen, rssi in history if seen >= oldest]

    def _lookup_rssi(self) -> "int | None":
        """Median of the recent readings, or None when the target went quiet."""
        fresh = self._fresh_readings()
        return round(statistics.median(fresh)) if fresh else None

    def is_found(self) -> bool:
        """True only once enough fresh readings agree the target is close —
        a lone reading inflated by multipath/reflection must never trigger
        this on its own (see _MIN_FOUND_SAMPLES)."""
        return (
            self._last_rssi is not None
            and self._last_rssi >= _MAX_DBM
            and self._last_sample_count >= _MIN_FOUND_SAMPLES
        )

    def _next_pulse(self) -> tuple[float, int]:
        fresh = self._fresh_readings()
        rssi = round(statistics.median(fresh)) if fresh else None
        interval, freq = rssi_to_beep(rssi)
        if self._muted:
            freq = 0  # silent tone: same cadence/visuals, no sound
        self._last_rssi = rssi
        self._last_interval = interval
        self._last_sample_count = len(fresh)
        with self._lock:
            self._samples.append(float(rssi) if rssi is not None else -100.0)
        return interval, freq

    def _hunt_loop(self) -> None:
        def stop() -> bool:
            return not self._hunt_active

        try:
            self._ctx.hal.sound_pulse(self._next_pulse, _BEEP_DURATION_MS, stop)
        except Exception:
            pass
        # Without audio the meter must keep updating.
        while not stop():
            time.sleep(self._next_pulse()[0])

    def _start_hunt(self, kind: str, mac: str, label: str) -> None:
        self._hunt_target = {"kind": kind, "mac": mac, "label": label}
        with self._lock:
            self._samples.clear()
        self._last_rssi = None
        self._last_interval = _MAX_INTERVAL_S
        self._last_sample_count = 0
        self._hunt_view = "meter"
        self._hunt_active = True
        self._hunt_thread = threading.Thread(target=self._hunt_loop, daemon=True)
        self._hunt_thread.start()
        self._nav_push("hunt")

    def _stop_hunt(self) -> None:
        self._hunt_active = False
        if self._hunt_thread and self._hunt_thread.is_alive():
            self._hunt_thread.join(timeout=2.0)
        self._hunt_thread = None
