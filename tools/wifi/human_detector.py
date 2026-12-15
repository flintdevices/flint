from __future__ import annotations
from flint.core.i18n import N_, tr

import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.ui.theme import Theme
from flint.ui.monitor_source_gate import MonitorSourceGate
from pixie.keys import KEY1, KEY2, KEY3, KEY4
from pixie.screens.param_screen import ParamDef
from pixie.primitives import HEADER_H as _HEADER_H, draw_tool_header, draw_badge
from pixie.key_hints import render_key_hints
from pixie.action_bar import ACTION_BAR_H, render_action_bar
from pixie.tokens import WARNING, ERROR
from pixie.widgets import LineChart, Canvas
from tools.wifi._iface import enter_monitor_mode, exit_monitor_mode, monitor_source_ready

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
    name = N_('HUMAN DETECTOR')
    category = N_('WiFi')
    icon = chr(0xF0C8)  # fa-square (radar-ish)
    help_text = N_('Human Detector uses Wi-Fi beacon RSSI variance to detect motion.\n\nOK / 4: Calib — calibrate (stand still, room empty)\n5 / 6:  Raise / lower the detection threshold\nTAB / 7: Toggle between simple view and radar view\nESC:    Exit\n\nSimple view:\n- Bar: current motion level (red = above threshold)\n- PRESENCE/CLEAR: detection state\n- Graph: 60-second motion history\n\nRadar view:\n- Sweep arm: rotates every 6 s, brighter when motion detected\n- Blips: each AP as a contact (strong = close, weak = far)\n- Ripples: ping effect when sweep crosses a contact\n\n')

    cli_params: list[ParamDef] = []

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._worker is not None and self._worker.is_alive():
            emit({"type": "line", "text": "human detector already running"})
            return

        self.init(ctx)
        if not monitor_source_ready(ctx):
            emit({"type": "line", "text": "monitor mode not available on this device"})
            emit({"type": "result", "data": {"error": "monitor mode not available"}})
            return
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
            emit({"type": "result", "data": {"error": self._error}})
            return

        emit({"type": "line", "text": f"human detector starting on {self._iface}"})

        while not should_stop() and not self._sniff_dead:
            time.sleep(0.5)
            snap = self._engine.snapshot()
            emit({"type": "line",
                  "text": f"motion={snap['motion_now']:.2f} presence={snap['presence']} "
                          f"ap_count={snap['ap_count']}"})

        snap = self._engine.snapshot()
        self.deinit(ctx)
        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": snap})

    def __init__(self) -> None:
        self._gate = MonitorSourceGate()
        self._engine = HumanDetectorEngine()
        self._stop = threading.Event()
        self._iface: str | None = None
        self._calibrating: bool = False
        self._calibrate_until: float = 0.0
        self._ctx: Any = None
        self._worker: threading.Thread | None = None
        self._tick_worker: threading.Thread | None = None
        self._error: str | None = None
        self._sniff_dead: bool = False
        self._mode: str = "simple"
        # _blips_lock guards _blips, _ripples, and _last_blip_bearing
        self._blips_lock = threading.Lock()
        self._blips: dict[str, Blip] = {}
        self._ripples: list[Ripple] = []
        self._last_blip_bearing: float | None = None

    def init(self, ctx: Any) -> None:
        self._gate.check(ctx)
        # Signal any workers from a previous init to stop, then wait for them.
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=2.0)
        if self._tick_worker is not None:
            self._tick_worker.join(timeout=2.0)

        self._ctx = ctx
        self._stop = threading.Event()
        self._engine = HumanDetectorEngine()
        self._calibrating = False
        self._error = None
        self._sniff_dead = False
        self._iface = None
        with self._blips_lock:
            self._blips = {}
            self._ripples = []
            self._last_blip_bearing = None

        # enter_monitor_mode() blocks on HAL subprocess calls (nmcli, nexutil),
        # so it runs inside the sniff worker — init() must stay under 16 ms.
        self._worker = threading.Thread(target=self._sniff_loop, daemon=True)
        self._worker.start()
        self._tick_worker = threading.Thread(target=self._tick_loop, daemon=True)
        self._tick_worker.start()

    def deinit(self, ctx: Any) -> None:
        self._stop.set()
        if self._worker is not None:
            self._worker.join(timeout=3.0)
        if self._tick_worker is not None:
            self._tick_worker.join(timeout=2.0)
        self._worker = None
        self._tick_worker = None
        self._iface = None
        self._ctx = None

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._gate.blocked:
            return self._gate.on_key(ctx, key)
        # When an error is active, only BACK is meaningful.
        if self._error:
            if key == "BACK":
                return "BACK"
            return None

        if key in ("OK", KEY1):         # slot 1 mirrors OK (ADR-0022)
            self._engine.calibrate()
            self._calibrating = True
            self._calibrate_until = time.monotonic() + _CALIBRATE_SECS
        elif key == "BACK":
            return "BACK"
        elif key in ("TAB", KEY4):
            self._mode = "radar" if self._mode == "simple" else "simple"
        elif key == KEY2:
            self._engine.adjust_threshold(+_THRESHOLD_STEP)
        elif key == KEY3:
            self._engine.adjust_threshold(-_THRESHOLD_STEP)
        return None

    def _sniff_loop(self) -> None:
        ctx = self._ctx
        if ctx is None:
            return
        iface: str | None = None
        try:
            ifaces = ctx.hal.sys_net_interfaces() or []
            default_iface = next((i for i in ifaces if i.startswith("wlan")), ifaces[0] if ifaces else "")
            iface = enter_monitor_mode(ctx, default_iface)
            if not iface:
                raise RuntimeError("monitor_mode returned empty interface name")
            self._iface = iface
        except Exception as exc:
            self._error = f"Monitor mode unavailable: {exc}"
            self._sniff_dead = True
            return
        try:
            ctx.hal.wifi_sniff_beacons(iface, self._on_beacon, self._stop.is_set)
        except Exception as exc:
            self._error = f"Sniff error: {exc}"
            self._sniff_dead = True
        finally:
            try:
                exit_monitor_mode(ctx, iface)
            except Exception:
                pass
            self._iface = None

    def _on_beacon(self, beacon: dict) -> None:
        rssi = float(beacon.get("rssi", -80))
        bssid = beacon.get("bssid", "")
        self._engine.push_rssi(rssi, bssid)
        if not bssid:
            return
        now = time.monotonic()
        with self._blips_lock:
            if bssid in self._blips:
                self._blips[bssid].rssi = rssi
                self._blips[bssid].radius = _blip_radius(rssi, _RADAR_R)  # fix #6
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
        with self._blips_lock:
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
        if self._gate.blocked:
            self._gate.render(c, img, theme or Theme())
            return
        _t = theme or Theme()
        w, h = img.width, img.height

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        snap = self._engine.snapshot()
        ap_label = tr("AP: {count}").format(count=snap["ap_count"])
        draw_tool_header(c, img, tr('HUMAN DETECTOR'), status_text=ap_label)

        if self._error:
            font_sm = _default_font(_t.font_size_sm)
            y = _HEADER_H + _PAD_Y
            c.text((_PAD_X, y + 10), self._error, font=font_sm, fill=ERROR)
            render_key_hints(c, img, [("ESC", tr('Exit'))], text_color=_t.muted)
            return

        if self._mode == "radar":
            self._render_radar(c, img, snap, _t)
        else:
            self._render_simple(c, img, snap, _t)

    def _slot_labels(self) -> list[str]:
        """Positional footer: keys 4–7 = Calibrate, THR+, THR-, view toggle."""
        view_label = tr("Simple") if self._mode == "radar" else tr("Radar")
        return [tr('Calib'), tr('THR+'), tr('THR-'), view_label]

    def _render_simple(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        y = _HEADER_H + _PAD_Y

        # ── Motion bar ────────────────────────────────────────────────────
        bar_h = 10
        bar_max_w = w - _PAD_X * 2 - 36

        fill_w = max(1, round(snap["motion_now"] * bar_max_w))
        bar_color = ERROR if snap["presence"] else WARNING
        c.rectangle([(_PAD_X, y + 2), (_PAD_X + bar_max_w, y + 2 + bar_h)], fill=_t.status_bg)
        c.rectangle([(_PAD_X, y + 2), (_PAD_X + fill_w, y + 2 + bar_h)], fill=bar_color)
        val_label = f"{snap['motion_now']:.2f}"
        c.text((_PAD_X + bar_max_w + 4, y + 2), val_label, font=font_xs, fill=_t.fg)

        y += bar_h + _PAD_Y + 2

        # ── Presence badge + threshold ─────────────────────────────────────
        badge_variant = "error" if snap["presence"] else "success"
        if self._calibrating:
            c.text((_PAD_X, y), tr('CALIBRATING...'), font=font_sm, fill=WARNING)
        else:
            badge_label = tr('PRESENCE') if snap["presence"] else tr('CLEAR')
            # Box height matches the header badges' convention (HEADER_H - 6,
            # i.e. one text row's worth of room) instead of a flat 12px — at
            # xs=12 (ADR-0020) that flat value left no vertical margin at all
            # and the label bled past the box border.
            draw_badge(img, (_PAD_X, y, _PAD_X + 68, y + _HEADER_H - 6), badge_label, draw=c, variant=badge_variant)

        thr_label = f"THR:{snap['threshold']:.2f} ▲▼"
        thr_w = font_xs.getlength(thr_label) if hasattr(font_xs, "getlength") else 60
        c.text((w - int(thr_w) - _PAD_X, y), thr_label, font=font_xs, fill=_t.muted)

        y += (_HEADER_H - 6) + _PAD_Y

        # ── LineChart ──────────────────────────────────────────────────────
        chart_bottom = h - ACTION_BAR_H - 1  # ADR-0023: this view always draws the action bar
        chart_h = chart_bottom - y
        history = snap["history"]
        if chart_h > 20:
            chart = LineChart(samples=history, label=tr('motion'))
            chart.render(c, img, (_PAD_X, y, w - _PAD_X * 2, chart_h))

            if len(history) >= 2:
                axis_label_w = 24
                plot_x = _PAD_X + axis_label_w
                plot_w = w - _PAD_X * 2 - axis_label_w - 4
                thr_y = y + 4 + round((1.0 - snap["threshold"]) * (chart_h - 16))

                c.line([(plot_x, thr_y), (plot_x + plot_w, thr_y)], fill=_t.muted, width=1)

        render_action_bar(c, img, self._slot_labels(), base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)

    def _render_radar(self, c: Any, img: Any, snap: dict, _t: Any) -> None:
        h = img.height
        content_h = h - ACTION_BAR_H - 1 - _HEADER_H  # ADR-0023: this view always draws the action bar

        with self._blips_lock:
            blips = dict(self._blips)
            ripples = list(self._ripples)
            last_bearing = self._last_blip_bearing

        cx = img.width // 2
        cy = _HEADER_H + content_h // 2 - 8
        R = _RADAR_R
        now = time.monotonic()
        sweep = (now % _SWEEP_PERIOD) / _SWEEP_PERIOD * _TAU

        def _paint_radar(d, im, rect):
            self._draw_grid(d, cx, cy, R, _t)
            new_ripples = self._spawn_ripples_pure(blips, ripples, cx, cy, R, sweep, now)
            with self._blips_lock:
                self._ripples = new_ripples
            self._draw_ripples(d, new_ripples, now, _t)
            self._draw_blips(d, blips, cx, cy, R, now, _t)
            self._draw_sweep(d, cx, cy, R, sweep, snap["motion_now"], _t)
            self._draw_radar_status(d, im, snap, last_bearing, _t, rect)

        content_rect = (0, _HEADER_H, img.width, h - ACTION_BAR_H - 1 - _HEADER_H)  # ADR-0023
        Canvas(painter=_paint_radar).render(c, img, content_rect)
        render_action_bar(c, img, self._slot_labels(), base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)

    def _draw_grid(self, d: Any, cx: int, cy: int, R: int, _t: Any) -> None:
        for frac in (0.33, 0.66, 1.00):
            r = int(R * frac)
            d.ellipse([(cx - r, cy - r), (cx + r, cy + r)], outline=_t.muted)
        font = _default_font(_t.font_size_xs)
        for label, dx, dy in [("N", 0, -1), ("S", 0, 1), ("E", 1, 0), ("W", -1, 0)]:
            lx = cx + int(dx * (R + 4)) - 2
            ly = cy + int(dy * (R + 4)) - 4
            d.text((lx, ly), label, font=font, fill=_t.muted)

    def _spawn_ripples_pure(
        self,
        blips: dict[str, Blip],
        ripples: list[Ripple],
        cx: int,
        cy: int,
        R: int,
        sweep: float,
        now: float,
    ) -> list[Ripple]:
        """Return a new ripple list (no mutation of shared state)."""
        result = [r for r in ripples if now - r.born < _RIPPLE_DURATION]
        for blip in blips.values():
            diff = (sweep - blip.angle) % _TAU
            if diff < 0.15 or diff > _TAU - 0.15:
                bx = cx + int(math.cos(blip.angle) * blip.radius)
                by = cy + int(math.sin(blip.angle) * blip.radius)
                if not any(abs(r.cx - bx) < 4 and abs(r.cy - by) < 4
                           and now - r.born < 0.3 for r in result):
                    result.append(Ripple(cx=bx, cy=by, born=now))
        return result

    def _draw_ripples(self, d: Any, ripples: list[Ripple], now: float, _t: Any) -> None:
        for ripple in ripples:
            age = (now - ripple.born) / _RIPPLE_DURATION
            r = int(age * _RIPPLE_MAX_R)
            if r < 1:
                continue
            d.ellipse(
                [(ripple.cx - r, ripple.cy - r), (ripple.cx + r, ripple.cy + r)],
                outline=_t.accent,
            )

    def _draw_blips(
        self,
        d: Any,
        blips: dict[str, Blip],
        cx: int,
        cy: int,
        R: int,
        now: float,
        _t: Any,
    ) -> None:
        from pixie.tokens import SUCCESS
        for blip in blips.values():
            bx = cx + int(math.cos(blip.angle) * blip.radius)
            by = cy + int(math.sin(blip.angle) * blip.radius)
            age = now - blip.last_seen
            color = _t.muted if age > 10.0 else SUCCESS
            d.ellipse([(bx - 2, by - 2), (bx + 2, by + 2)], fill=color)

    def _draw_sweep(self, d: Any, cx: int, cy: int, R: int,
                    sweep: float, motion: float, _t: Any) -> None:
        for i in range(_SWEEP_TRAIL):
            frac = i / _SWEEP_TRAIL
            a = sweep - frac * 0.6
            tr = int(R * (1.0 - frac * 0.1))
            ex = cx + int(math.cos(a) * tr)
            ey = cy + int(math.sin(a) * tr)
            bright = max(0.0, 1.0 - frac) * (0.3 + 0.7 * motion)
            cr = int(_t.muted[0] + (_t.accent[0] - _t.muted[0]) * bright)
            cg = int(_t.muted[1] + (_t.accent[1] - _t.muted[1]) * bright)
            cb = int(_t.muted[2] + (_t.accent[2] - _t.muted[2]) * bright)
            d.line([(cx, cy), (ex, ey)], fill=(cr, cg, cb), width=1)

    def _draw_radar_status(
        self,
        d: Any,
        img: Any,
        snap: dict,
        last_bearing: float | None,
        _t: Any,
        rect: tuple[int, int, int, int],
    ) -> None:
        from pixie.tokens import SUCCESS
        font = _default_font(_t.font_size_xs)
        # `d` is a Canvas-clipped draw target already offset to rect's
        # top-left, so this must be rect-local, not derived from img.height —
        # using an absolute coordinate here double-counts the offset and (at
        # the taller ADR-0023 action bar) pushed this text under the bar.
        sy = rect[3] - 14

        if snap["presence"]:
            blink_on = int(time.monotonic() * 2) % 2 == 0
            left = ">>CONTACT<<" if blink_on else ""
            left_color = ERROR
        else:
            left = "SCANNING.."
            left_color = SUCCESS
        d.text((_PAD_X, sy), left, font=font, fill=left_color)

        if last_bearing is not None:
            center = f"BRG:{int(last_bearing):03d}"
        else:
            center = f"T:{int(snap['threshold'] * 100):02d}%"
        w = img.width if hasattr(img, "width") else 320
        try:
            cw = int(font.getlength(center))
        except Exception:
            cw = len(center) * 5
        d.text(((w - cw) // 2, sy), center, font=font, fill=_t.muted)

        with self._blips_lock:
            blips_snapshot = dict(self._blips)
        if blips_snapshot:
            best_rssi = max(b.rssi for b in blips_snapshot.values())
            right = f"AP:{snap['ap_count']} M:{int(snap['motion_now']*100)}% {int(best_rssi)}dBm"
        else:
            right = f"AP:{snap['ap_count']} M:{int(snap['motion_now']*100)}%"
        try:
            rw = int(font.getlength(right))
        except Exception:
            rw = len(right) * 5
        d.text((w - rw - _PAD_X, sy), right, font=font, fill=_t.muted)
