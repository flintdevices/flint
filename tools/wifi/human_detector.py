from __future__ import annotations

import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.ui.theme import Theme
from pixie.primitives import HEADER_H as _HEADER_H, draw_tool_header, draw_badge
from pixie.key_hints import render_key_hints, HINT_H
from pixie.tokens import WARNING, ERROR
from pixie.widgets import LineChart, Canvas

_PAD_X = 4
_PAD_Y = 4
_HISTORY_LEN = 60
_RSSI_WINDOW = 60
_DEFAULT_THRESHOLD = 0.30
_THRESHOLD_STEP = 0.05
_CALIBRATE_SECS = 3.0

_TAU = math.tau
_RADAR_R = 58
_RADAR_CX = 160
_RADAR_CY = 83
_BLIP_MAX = 12
_BLIP_TTL = 15.0
_RIPPLE_DURATION = 0.6
_RIPPLE_MAX_R = 12
_SWEEP_PERIOD = 6.0
_SWEEP_TRAIL = 22


@dataclass
class Blip:
    bssid: str
    angle: float
    radius: float
    rssi: float
    born: float
    last_seen: float


@dataclass
class Ripple:
    cx: int
    cy: int
    born: float


def _blip_angle(bssid: str) -> float:
    """Stable angle in [0, TAU) for a given BSSID."""
    return (int(bssid.replace(":", ""), 16) % 1000) / 1000 * _TAU


def _blip_radius(rssi: float, R: float) -> float:
    """Map RSSI (dBm) to radius in px. Strong (-45) → close, weak (-90) → far."""
    t = max(0.0, min(1.0, (rssi + 45.0) / -45.0))
    return R * (0.30 + t * 0.60)


def _population_variance(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values) / len(values)


class HumanDetectorEngine:
    """Pure detection engine — no HAL, no threading. Testable in isolation."""

    def __init__(self, threshold: float = _DEFAULT_THRESHOLD) -> None:
        self._lock = threading.Lock()
        self._rssi_window: deque[float] = deque(maxlen=_RSSI_WINDOW)
        self._motion_history: deque[float] = deque(maxlen=_HISTORY_LEN)
        self.var_max: float = 1.0
        self.motion_now: float = 0.0
        self.presence: bool = False
        self.threshold: float = threshold
        self._bssids: set[str] = set()
        self.ap_count: int = 0

    def push_rssi(self, rssi: float, bssid: str = "") -> None:
        with self._lock:
            self._rssi_window.append(rssi)
            if bssid:
                self._bssids.add(bssid)

    def tick(self) -> None:
        with self._lock:
            self.ap_count = len(self._bssids)
            self._bssids.clear()
            var = _population_variance(list(self._rssi_window))
            if var > self.var_max:
                self.var_max = var
            self.motion_now = min(var / self.var_max, 1.0)
            self._motion_history.append(self.motion_now)
            self.presence = self.motion_now > self.threshold

    def calibrate(self) -> None:
        with self._lock:
            self._rssi_window.clear()
            self._motion_history.clear()
            self.var_max = 1.0
            self.motion_now = 0.0
            self.presence = False

    def adjust_threshold(self, delta: float) -> None:
        with self._lock:
            self.threshold = max(0.05, min(0.95, self.threshold + delta))

    def motion_history_list(self) -> list[float]:
        with self._lock:
            return list(self._motion_history)

    def snapshot(self) -> dict:
        """Return a consistent point-in-time snapshot of display fields."""
        with self._lock:
            return {
                "motion_now": self.motion_now,
                "presence": self.presence,
                "ap_count": self.ap_count,
                "threshold": self.threshold,
                "history": list(self._motion_history),
            }


@flint_tool
class HumanDetector:
    id = "human_detector"
    name = "HUMAN DETECTOR"
    category = "WiFi"
    icon = chr(0xF0C8)  # fa-square (radar-ish)
    help_text = """\
Human Detector uses Wi-Fi beacon RSSI variance to detect motion.

TAB: Toggle between simple view and radar view

Simple view:
- Bar: current motion level (red = above threshold)
- PRESENCE/CLEAR: detection state
- Graph: 60-second motion history

Radar view:
- Sweep arm: rotates every 6 s, brighter when motion detected
- Blips: each AP as a contact (strong = close, weak = far)
- Ripples: ping effect when sweep crosses a contact

OK: Calibrate (reset baseline)
F2/F3: Raise/lower detection threshold
BACK: Exit
"""

    def __init__(self) -> None:
        self._engine = HumanDetectorEngine()
        self._stop = threading.Event()
        self._iface: str | None = None
        self._calibrating: bool = False
        self._calibrate_until: float = 0.0
        self._ctx: Any = None
        self._worker: threading.Thread | None = None
        self._tick_worker: threading.Thread | None = None
        self._error: str | None = None
        self._mode: str = "simple"
        self._blips: dict[str, Blip] = {}
        self._ripples: list[Ripple] = []
        self._last_blip_bearing: float | None = None

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._stop = threading.Event()
        self._engine = HumanDetectorEngine()
        self._calibrating = False
        self._error = None
        self._blips = {}
        self._ripples = []
        self._last_blip_bearing = None
        try:
            iface = ctx.hal.wifi_monitor_mode("")
            # monitor_mode("") returns "" in mock — treat empty string as failure
            if not iface:
                raise RuntimeError("monitor_mode returned empty interface name")
            self._iface = iface
        except Exception as exc:
            self._error = f"Monitor mode unavailable: {exc}"
            self._iface = None
        self._worker = threading.Thread(target=self._sniff_loop, daemon=True)
        self._worker.start()
        self._tick_worker = threading.Thread(target=self._tick_loop, daemon=True)
        self._tick_worker.start()

    def deinit(self, ctx: Any) -> None:
        self._stop.set()
        if self._iface:
            try:
                ctx.hal.wifi_disable_monitor_mode(self._iface)
            except Exception:
                pass
        self._iface = None
        self._ctx = None

    def on_key(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            self._engine.calibrate()
            self._calibrating = True
            self._calibrate_until = time.monotonic() + _CALIBRATE_SECS
        elif key == "BACK":
            return "BACK"
        elif key == "TAB":
            self._mode = "radar" if self._mode == "simple" else "simple"
        elif key in ("F2", "KEY2"):
            self._engine.adjust_threshold(+_THRESHOLD_STEP)
        elif key in ("F3", "KEY3"):
            self._engine.adjust_threshold(-_THRESHOLD_STEP)
        return None

    def _sniff_loop(self) -> None:
        if self._ctx is None or self._iface is None:
            return
        try:
            self._ctx.hal.wifi_sniff_beacons(
                self._iface,
                self._on_beacon,
                self._stop.is_set,
            )
        except Exception as exc:
            self._error = f"Sniff error: {exc}"

    def _on_beacon(self, beacon: dict) -> None:
        rssi = float(beacon.get("rssi", -80))
        bssid = beacon.get("bssid", "")
        self._engine.push_rssi(rssi, bssid)
        if not bssid:
            return
        now = time.monotonic()
        if bssid in self._blips:
            self._blips[bssid].rssi = rssi
            self._blips[bssid].last_seen = now
        else:
            angle = _blip_angle(bssid)
            self._blips[bssid] = Blip(
                bssid=bssid,
                angle=angle,
                radius=_blip_radius(rssi, _RADAR_R),
                rssi=rssi,
                born=now,
                last_seen=now,
            )
            self._last_blip_bearing = math.degrees(angle) % 360
            if len(self._blips) > _BLIP_MAX:
                oldest = min(self._blips, key=lambda k: self._blips[k].last_seen)
                del self._blips[oldest]

    def _expire_blips(self) -> None:
        now = time.monotonic()
        self._blips = {k: v for k, v in self._blips.items()
                       if now - v.last_seen < _BLIP_TTL}

    def _tick_loop(self) -> None:
        while not self._stop.is_set():
            time.sleep(1.0)
            if self._calibrating and time.monotonic() >= self._calibrate_until:
                self._calibrating = False
            if not self._calibrating:
                self._engine.tick()
            self._expire_blips()

    def render(self, c: Any, img: Any, theme: Any = None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        snap = self._engine.snapshot()
        ap_label = f"AP:{snap['ap_count']}"
        draw_tool_header(c, img, "HUMAN DETECTOR", status_text=ap_label)

        if self._error:
            font_sm = _default_font(_t.font_size_sm)
            y = _HEADER_H + _PAD_Y
            c.text((_PAD_X, y + 10), self._error, font=font_sm, fill=ERROR)
            render_key_hints(c, img, self._key_hints(), text_color=_t.muted)
            return

        if self._mode == "radar":
            self._render_radar(c, img, snap, _t)
        else:
            self._render_simple(c, img, snap, _t)

    def _key_hints(self) -> list[tuple[str, str]]:
        tab_label = "Simple" if self._mode == "radar" else "Radar"
        return [("OK", "Calibrate"), ("TAB", tab_label), ("BACK", "Exit")]

    def _render_simple(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        y = _HEADER_H + _PAD_Y

        # ── Motion bar ────────────────────────────────────────────────────
        bar_h = 10
        bar_max_w = w - _PAD_X * 2 - 36

        def _paint_bar(draw: Any, bimg: Any, rect: tuple) -> None:
            _, _, bw, _ = rect
            fill_w = max(1, round(snap["motion_now"] * bw))
            bar_color = ERROR if snap["presence"] else WARNING
            draw.rectangle([(0, 0), (bw, bar_h)], fill=_t.status_bg)
            draw.rectangle([(0, 0), (fill_w, bar_h)], fill=bar_color)

        Canvas(painter=_paint_bar).render(c, img, (_PAD_X, y + 2, bar_max_w, bar_h))
        val_label = f"{snap['motion_now']:.2f}"
        c.text((_PAD_X + bar_max_w + 4, y + 2), val_label, font=font_xs, fill=_t.fg)

        y += bar_h + _PAD_Y + 2

        # ── Presence badge + threshold ─────────────────────────────────────
        badge_variant = "error" if snap["presence"] else "success"
        if self._calibrating:
            c.text((_PAD_X, y), "CALIBRATING...", font=font_sm, fill=WARNING)
        else:
            badge_label = "PRESENCE" if snap["presence"] else "CLEAR"
            draw_badge(img, (_PAD_X, y, _PAD_X + 68, y + 12), badge_label, draw=c, variant=badge_variant)

        thr_label = f"THR:{snap['threshold']:.2f} ▲▼"
        thr_w = font_xs.getlength(thr_label) if hasattr(font_xs, "getlength") else 60
        c.text((w - int(thr_w) - _PAD_X, y), thr_label, font=font_xs, fill=_t.muted)

        y += 14 + _PAD_Y

        # ── LineChart ──────────────────────────────────────────────────────
        chart_bottom = h - HINT_H - _PAD_Y
        chart_h = chart_bottom - y
        history = snap["history"]
        if chart_h > 20:
            chart = LineChart(samples=history, label="motion")
            chart.render(c, img, (_PAD_X, y, w - _PAD_X * 2, chart_h))

            if len(history) >= 2:
                axis_label_w = 24
                plot_x = _PAD_X + axis_label_w
                plot_w = w - _PAD_X * 2 - axis_label_w - 4
                thr_y = y + 4 + round((1.0 - snap["threshold"]) * (chart_h - 16))

                def _paint_thr_line(draw: Any, bimg: Any, rect: tuple) -> None:
                    _, _, lw, _ = rect
                    draw.line([(0, 0), (lw, 0)], fill=_t.muted, width=1)

                Canvas(painter=_paint_thr_line).render(c, img, (plot_x, thr_y, plot_w, 1))

        render_key_hints(c, img, self._key_hints(), text_color=_t.muted)

    def _render_radar(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        # Placeholder — implemented in Task 5
        render_key_hints(c, img, self._key_hints(), text_color=_t.muted)
