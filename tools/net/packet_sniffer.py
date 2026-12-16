"""Packet Sniffer

Captures live packets on a network interface in promiscuous mode (no monitor
mode required) and shows live throughput/protocol stats plus a scrollable
packet log. Capture runs on a scapy ``AsyncSniffer`` background thread; the
main thread only ever reads a locked snapshot of the accumulated stats.

Raw-socket access works unprivileged because ``cap_net_raw`` is applied to
the venv's Python interpreter (ADR-0005) — no sudo/subprocess escalation is
used here, matching the HAL contract's `argv[]`-only rule for privileged
calls (this tool makes no `sys_exec` calls at all).
"""
from __future__ import annotations

import threading
import time
from collections import Counter, deque
from pathlib import Path
from typing import TYPE_CHECKING, Any

from flint.core.paths import flint_home
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar
from flint.ui.primitives import draw_alert, draw_badge, draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2
from pixie.widgets import ScrollableTable, StatCard, StatsGrid, ROW_H

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_SLOT_KEYS = (KEY1, KEY2)  # number keys 4, 5 (ADR-0022)

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 4
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height

_VIEWS = [N_("Stats"), N_("Log")]
_VIEW_STATS = 0
_VIEW_LOG = 1

# Display: keep the last N packet summaries for the scrollable log.
_LOG_MAXLEN = 200
# PCAP save: keep the last N raw packets to write to disk. Bounded so a long
# capture session doesn't grow memory without limit.
_PACKET_BUFFER_MAXLEN = 3000
# Instantaneous bytes/s is computed over this trailing window.
_RATE_WINDOW_SEC = 3.0
_RATE_SAMPLES_MAXLEN = 4000

# Canonical loot directory (ADR-0034) — there is no ctx.hal.storage_path()
# HAL method for arbitrary file saves (only storage_get/set/delete for small
# key-value blobs), so this writes directly under ~/.flint/loot rather than
# inventing a new HAL method.
_LOOT_DIR = flint_home() / "loot" / "PacketSniffer"

_PROTO_ORDER = ["TCP", "UDP", "ARP", "ICMP", "DNS"]


def _writable_loot_dir() -> Path:
    _LOOT_DIR.mkdir(parents=True, exist_ok=True)
    return _LOOT_DIR


@flint_tool
class PacketSnifferTool:
    id = "packet_sniffer"
    name = N_("Packet Sniffer")
    category = N_("Network")
    icon = chr(0xF1E6)  # fa-exchange
    help_text = N_("""\
Captures live packets on a network interface (promiscuous mode, no monitor
mode needed) and shows live stats plus a scrollable packet log.

# Controls
OK      Start / stop capture
4       Clear captured packets and stats
5       Save capture as a PCAP file in loot
◄ ►     Switch page (Stats / Log)
▲▼      Scroll the packet log
ESC     Exit
""")

    def __init__(self) -> None:
        self._ctx: "FlintContext | None" = None
        self._lock = threading.Lock()
        self._iface: str = "eth0"
        self._capturing = False
        self._sniffer: Any = None  # scapy AsyncSniffer once started
        self._scapy_layers: dict[str, Any] = {}

        self._packets: deque[Any] = deque(maxlen=_PACKET_BUFFER_MAXLEN)
        self._log: deque[dict] = deque(maxlen=_LOG_MAXLEN)
        self._rate_samples: deque[tuple[float, int]] = deque(maxlen=_RATE_SAMPLES_MAXLEN)
        self._stats: dict[str, Any] = {
            "packets": 0,
            "bytes": 0,
            "proto_counts": Counter(),
            "src_counts": Counter(),
            "dst_counts": Counter(),
        }

        self._view_idx = _VIEW_STATS
        self._scroll = 0
        self._status_msg = ""

    # ------------------------------------------------------------------
    # Tool contract
    # ------------------------------------------------------------------

    def init(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        ifaces = ctx.hal.sys_net_interfaces()
        self._iface = next((i for i in ifaces if i != "lo"), ifaces[0] if ifaces else "eth0")

    def deinit(self, ctx: "FlintContext") -> None:
        self._stop_capture()
        self._ctx = None

    # ------------------------------------------------------------------
    # Thread-safe helpers
    # ------------------------------------------------------------------

    def _set(self, **kw: Any) -> None:
        with self._lock:
            for k, v in kw.items():
                setattr(self, f"_{k}", v)

    # ------------------------------------------------------------------
    # Capture lifecycle
    # ------------------------------------------------------------------

    def _start_capture(self) -> None:
        with self._lock:
            if self._capturing:
                return
            self._capturing = True
        try:
            from scapy.all import AsyncSniffer  # noqa: PLC0415 — kept out of init() for speed
            from scapy.layers.dns import DNS
            from scapy.layers.inet import ICMP, IP, TCP, UDP
            from scapy.layers.l2 import ARP

            self._scapy_layers = {
                "ARP": ARP, "IP": IP, "TCP": TCP, "UDP": UDP, "ICMP": ICMP, "DNS": DNS,
            }
            sniffer = AsyncSniffer(iface=self._iface, prn=self._on_packet, store=False)
            sniffer.start()
            with self._lock:
                self._sniffer = sniffer
                self._status_msg = ""
        except Exception as exc:
            with self._lock:
                self._capturing = False
                self._status_msg = tr("Capture failed: {error}").format(error=exc)[:48]

    def _stop_capture(self) -> None:
        with self._lock:
            if not self._capturing:
                return
            self._capturing = False
            sniffer = self._sniffer

        if sniffer is None:
            return

        def _do_stop() -> None:
            try:
                sniffer.stop()
            except Exception:
                pass

        threading.Thread(target=_do_stop, daemon=True).start()

    # ------------------------------------------------------------------
    # Packet handling — runs on the scapy sniffer thread; never touches
    # the display, only the locked snapshot state.
    # ------------------------------------------------------------------

    def _classify(self, pkt: Any) -> tuple[str, str, str]:
        layers = self._scapy_layers
        if layers.get("ARP") is not None and pkt.haslayer(layers["ARP"]):
            arp = pkt[layers["ARP"]]
            return "ARP", str(arp.psrc), str(arp.pdst)
        if layers.get("IP") is not None and pkt.haslayer(layers["IP"]):
            ip = pkt[layers["IP"]]
            src, dst = str(ip.src), str(ip.dst)
            if layers.get("DNS") is not None and pkt.haslayer(layers["DNS"]):
                return "DNS", src, dst
            if layers.get("TCP") is not None and pkt.haslayer(layers["TCP"]):
                return "TCP", src, dst
            if layers.get("UDP") is not None and pkt.haslayer(layers["UDP"]):
                return "UDP", src, dst
            if layers.get("ICMP") is not None and pkt.haslayer(layers["ICMP"]):
                return "ICMP", src, dst
            return "IP", src, dst
        return "OTHER", "", ""

    def _on_packet(self, pkt: Any) -> None:
        try:
            length = len(pkt)
            proto, src, dst = self._classify(pkt)
        except Exception:
            return

        now = time.time()
        with self._lock:
            self._packets.append(pkt)
            self._log.appendleft({
                "time": time.strftime("%H:%M:%S", time.localtime(now)),
                "proto": proto,
                "src": src,
                "dst": dst,
                "len": length,
            })
            self._stats["packets"] += 1
            self._stats["bytes"] += length
            self._stats["proto_counts"][proto] += 1
            if src:
                self._stats["src_counts"][src] += 1
            if dst:
                self._stats["dst_counts"][dst] += 1
            self._rate_samples.append((now, length))

    @staticmethod
    def _bytes_per_sec(samples: list[tuple[float, int]]) -> float:
        if not samples:
            return 0.0
        now = time.time()
        cutoff = now - _RATE_WINDOW_SEC
        recent = [(t, s) for t, s in samples if t >= cutoff]
        if not recent:
            return 0.0
        span = max(0.25, now - recent[0][0])
        return sum(s for _, s in recent) / span

    # ------------------------------------------------------------------
    # Slot actions (ADR-0022)
    # ------------------------------------------------------------------

    def _slot_actions(self) -> list[tuple[str, str]]:
        return [(tr("Clear"), "CLEAR"), (tr("Save"), "SAVE")]

    def _clear(self) -> None:
        with self._lock:
            self._packets.clear()
            self._log.clear()
            self._rate_samples.clear()
            self._stats = {
                "packets": 0,
                "bytes": 0,
                "proto_counts": Counter(),
                "src_counts": Counter(),
                "dst_counts": Counter(),
            }
            self._status_msg = ""
            self._scroll = 0

    def _save_pcap(self) -> None:
        with self._lock:
            packets = list(self._packets)
        if not packets:
            self._set(status_msg=tr("No packets to save"))
            return

        def _do_save() -> None:
            try:
                from scapy.utils import wrpcap  # noqa: PLC0415
                ts = time.strftime("%Y%m%d_%H%M%S")
                loot_dir = _writable_loot_dir()
                path = loot_dir / f"capture_{ts}.pcap"
                wrpcap(str(path), packets)
                self._set(status_msg=tr("Saved {filename}").format(filename=path.name))
            except Exception as exc:
                self._set(status_msg=tr("Save failed: {error}").format(error=exc)[:48])

        threading.Thread(target=_do_save, daemon=True).start()

    # ------------------------------------------------------------------
    # Key handling
    # ------------------------------------------------------------------

    def on_key(self, ctx: "FlintContext", key: str) -> str | None:
        if key in _SLOT_KEYS:
            actions = self._slot_actions()
            slot = _SLOT_KEYS.index(key)
            if slot < len(actions):
                key = actions[slot][1]

        if key == "OK":
            if self._capturing:
                self._stop_capture()
            else:
                self._start_capture()
        elif key == "CLEAR":
            self._clear()
        elif key == "SAVE":
            self._save_pcap()
        elif key == "RIGHT":
            self._set(view_idx=(self._view_idx + 1) % len(_VIEWS), scroll=0)
        elif key == "LEFT":
            self._set(view_idx=(self._view_idx - 1) % len(_VIEWS), scroll=0)
        elif key == "DOWN" and self._view_idx == _VIEW_LOG:
            with self._lock:
                self._scroll = min(self._scroll + 1, max(0, len(self._log) - 1))
        elif key == "UP" and self._view_idx == _VIEW_LOG:
            with self._lock:
                self._scroll = max(0, self._scroll - 1)
        elif key == "BACK":
            self._stop_capture()
            return "BACK"
        return None

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img: Any, theme: Theme | None = None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        with self._lock:
            iface = self._iface
            capturing = self._capturing
            view_idx = self._view_idx
            scroll = self._scroll
            status_msg = self._status_msg
            stats = {
                "packets": self._stats["packets"],
                "bytes": self._stats["bytes"],
                "proto_counts": Counter(self._stats["proto_counts"]),
                "src_counts": Counter(self._stats["src_counts"]),
                "dst_counts": Counter(self._stats["dst_counts"]),
            }
            log = list(self._log)
            rate_samples = list(self._rate_samples)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        if status_msg:
            header_status = status_msg
        else:
            live_status = tr("LIVE") if capturing else tr("IDLE")
            header_status = f"{iface[:10]} · {live_status}"
        sniffer_title = tr("SNIFFER")
        view_label = tr(_VIEWS[view_idx]).upper()
        draw_tool_header(
            c, img, f"{sniffer_title} · {view_label}",
            title_color=_t.accent, bg_color=_t.status_bg,
            status_text=header_status,
        )

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - ACTION_BAR_H - 1  # ADR-0023: always draws the action bar

        if view_idx == _VIEW_STATS:
            self._render_stats(c, img, _t, content_top, content_bottom, capturing, stats, rate_samples)
        else:
            self._render_log(c, img, _t, content_top, content_bottom, log, scroll)

        render_action_bar(
            c, img, [label for label, _ in self._slot_actions()],
            base_centers=self._ctx.capabilities.action_slot_centers if self._ctx else None,
            key_labels=self._ctx.capabilities.action_slot_key_labels if self._ctx else None,
        )

    def _render_stats(
        self,
        c: ScaledDraw,
        img: Any,
        _t: Theme,
        top: int,
        bottom: int,
        capturing: bool,
        stats: dict,
        rate_samples: list[tuple[float, int]],
    ) -> None:
        w = img.width
        bps = self._bytes_per_sec(rate_samples)

        grid_h = 60
        grid = StatsGrid(cards=[
            StatCard(label=tr("PKTS"), value=str(stats["packets"]),
                     color=_t.accent if stats["packets"] > 0 else _t.muted),
            StatCard(label=tr("B/S"), value=f"{bps:,.0f}",
                     color=SUCCESS if capturing and bps > 0 else _t.muted),
            StatCard(label=tr("TCP"), value=str(stats["proto_counts"].get("TCP", 0)), color=_t.fg),
            StatCard(label=tr("UDP"), value=str(stats["proto_counts"].get("UDP", 0)), color=_t.fg),
        ])
        grid.render(c, img, (_PAD_X, top, w - _PAD_X * 2, grid_h))

        badge_y = top + grid_h + _PAD_Y
        badge_h = 18
        badge_w = 64
        for i, proto in enumerate(["ARP", "ICMP", "DNS"]):
            count = stats["proto_counts"].get(proto, 0)
            variant = "cyan" if count > 0 else "muted"
            bx = _PAD_X + i * (badge_w + 4)
            draw_badge(img, (bx, badge_y, bx + badge_w, badge_y + badge_h),
                       f"{proto} {count}", draw=c, variant=variant)

        table_y = badge_y + badge_h + _PAD_Y
        table_h = max(0, bottom - table_y)
        if table_h >= _ROW_H:
            top_src = stats["src_counts"].most_common(1)
            top_dst = stats["dst_counts"].most_common(1)
            table = ScrollableTable(
                columns=[tr("ROLE"), tr("IP"), tr("PKTS")],
                col_widths=[44, 130, 44],
                rows=[
                    [tr("SRC"), top_src[0][0] if top_src else "-", str(top_src[0][1] if top_src else 0)],
                    [tr("DST"), top_dst[0][0] if top_dst else "-", str(top_dst[0][1] if top_dst else 0)],
                ],
            )
            table.render(c, img, (_PAD_X, table_y, w - _PAD_X * 2, table_h))

    def _render_log(
        self,
        c: ScaledDraw,
        img: Any,
        _t: Theme,
        top: int,
        bottom: int,
        log: list[dict],
        scroll: int,
    ) -> None:
        w = img.width
        if not log:
            font_sm = _default_font(_t.font_size_sm)
            draw_alert(
                img,
                (_PAD_X, top, w - _PAD_X, top + 40),
                tr("Nothing captured yet. Press OK to start sniffing."),
                draw=c, variant="info", font=font_sm,
            )
            return

        rows = [[e["time"], e["proto"], f"{e['src']}→{e['dst']}", str(e["len"])] for e in log]
        table = ScrollableTable(
            columns=[tr("TIME"), tr("PROTO"), tr("SRC→DST"), tr("LEN")],
            col_widths=[50, 38, 180, 40],
            rows=rows,
            scroll_offset=scroll,
        )
        table.render(c, img, (_PAD_X, top, w - _PAD_X * 2, max(0, bottom - top)))
