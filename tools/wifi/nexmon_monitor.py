"""Native-chip monitor mode on the CardputerZero's onboard CYW43439 Wi-Fi.

Separate from the USB-dongle monitor path (``MonitorGate`` / ``Wi-Fi ›
Settings › Monitor Setup``). Confirmed on real hardware: passive monitor
mode (no radiotap, no injection) works via nexmon against the onboard chip
using the standard mainline brcmfmac vendor-command path. Firmware is pinned
to nexmon's only supported build for this chip (7.95.49) — see
flintdevices/nexmon, flint-cpz branch.

Deliberately scoped to a frame-rate counter, not a full packet decoder:
porting the existing 14 monitor-mode Wi-Fi tools to this native path is
tracked as backlog, not done here.
"""
from __future__ import annotations

import threading
from collections import deque
from typing import Any

from flint.core.tool import flint_tool
from flint.core.errors import FlintHWUnavailableError
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import render_action_bar, render_key_hints, HINT_H
from flint.ui.primitives import draw_alert, draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import LineChart, StepTracker

_PAD_X = 4
_PAD_Y = 2
_MAX_SAMPLES = 60

_ACTIVATE_STEPS = ["Activate", "Reboot"]
_RESTORE_STEPS = ["Restore", "Reboot"]

_ACTIVATE_LINES = [
    "This swaps the onboard WiFi chip's",
    "firmware for the nexmon-patched",
    "build. Monitor mode will NOT work",
    "until you manually reboot after.",
    "",
    "wlan0 keeps using stock firmware",
    "until reboot — this step alone is",
    "safe and reversible.",
    "",
    "Recommended: keep eth0 connected.",
]

_RESTORE_LINES = [
    "This reverts the onboard WiFi chip",
    "back to its stock firmware.",
    "Monitor mode stops working until",
    "you Activate again.",
    "",
    "Recommended: keep eth0 connected.",
]


@flint_tool
class NexmonMonitorTool:
    id = "nexmon_monitor"
    name = "NATIVE MONITOR"
    category = "WiFi"
    icon = chr(0xF2DB)  # fa-microchip
    help_text = """\
Passive monitor mode on the onboard WiFi chip (CardputerZero only),
via a nexmon-patched firmware build. No radiotap, no injection —
this is a frame-rate sniffer, not a packet decoder.

# Controls — before Activate / after Restore
OK      Activate nexmon firmware
ESC     Exit

# Controls — firmware active, monitor off
4       Turn monitor mode on
5       Restore stock firmware
ESC     Exit

# Controls — monitor on
4       Turn monitor mode off
ESC     Exit (stops monitor mode)
"""

    def __init__(self) -> None:
        self._ctx: Any = None
        self._view: str = "gate"
        self._error: str | None = None
        self._rate_samples: deque[float] = deque(maxlen=_MAX_SAMPLES)
        self._stop_event = threading.Event()
        self._chart = LineChart(samples=[], label="fps")
        self._step_tracker = StepTracker(steps=[], current=0)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._view = "gate"
        self._error = None
        threading.Thread(target=self._probe_gate, args=(ctx,), daemon=True).start()

    def deinit(self, ctx: Any) -> None:
        self._stop_event.set()
        if self._view == "live":
            try:
                ctx.hal.wifi_nexmon_swap(False)
            except Exception:
                pass
        self._ctx = None

    def _probe_gate(self, ctx: Any) -> None:
        try:
            fw_active = ctx.hal.wifi_nexmon_fw_active()
        except Exception as e:
            self._error = str(e)
            self._view = "error"
            return
        if fw_active:
            self._view = "ready"
        else:
            self._view = "activate_warn"

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def on_key(self, ctx: Any, key: str) -> str | None:
        handler = {
            "gate": self._on_key_gate,
            "activate_warn": self._on_key_activate_warn,
            "activating": self._on_key_busy,
            "activate_done": self._on_key_done,
            "ready": self._on_key_ready,
            "live": self._on_key_live,
            "restore_warn": self._on_key_restore_warn,
            "restoring": self._on_key_busy,
            "restore_done": self._on_key_done,
            "error": self._on_key_error,
        }.get(self._view)
        if handler is None:
            return None
        return handler(ctx, key)

    def _on_key_gate(self, ctx: Any, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None

    def _on_key_activate_warn(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            self._start_activate(ctx)
        elif key == "BACK":
            return "BACK"
        return None

    def _on_key_busy(self, ctx: Any, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None

    def _on_key_done(self, ctx: Any, key: str) -> str | None:
        if key in ("OK", "BACK"):
            return "BACK"
        return None

    def _on_key_ready(self, ctx: Any, key: str) -> str | None:
        from pixie.keys import KEY1, KEY2
        if key == "BACK":
            return "BACK"
        if key == KEY1:
            self._start_monitor_on(ctx)
        elif key == KEY2:
            self._view = "restore_warn"
        return None

    def _on_key_live(self, ctx: Any, key: str) -> str | None:
        from pixie.keys import KEY1
        if key == "BACK":
            self._stop_monitor(ctx)
            return "BACK"
        if key == KEY1:
            self._stop_monitor(ctx)
        return None

    def _on_key_restore_warn(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            self._start_restore(ctx)
        elif key == "BACK":
            self._view = "ready"
        return None

    def _on_key_error(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            self._view = "gate"
            self._error = None
            threading.Thread(target=self._probe_gate, args=(ctx,), daemon=True).start()
        elif key == "BACK":
            return "BACK"
        return None

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _start_activate(self, ctx: Any) -> None:
        self._view = "activating"

        def _run() -> None:
            try:
                ctx.hal.wifi_nexmon_activate_firmware()
                self._view = "activate_done"
            except FlintHWUnavailableError as e:
                self._error = str(e)
                self._view = "error"

        threading.Thread(target=_run, daemon=True).start()

    def _start_restore(self, ctx: Any) -> None:
        self._view = "restoring"

        def _run() -> None:
            try:
                ctx.hal.wifi_nexmon_restore_firmware()
                self._view = "restore_done"
            except FlintHWUnavailableError as e:
                self._error = str(e)
                self._view = "error"

        threading.Thread(target=_run, daemon=True).start()

    def _start_monitor_on(self, ctx: Any) -> None:
        def _run() -> None:
            try:
                ctx.hal.wifi_nexmon_swap(True)
            except FlintHWUnavailableError as e:
                self._error = str(e)
                self._view = "error"
                return
            self._rate_samples.clear()
            self._stop_event = threading.Event()
            self._view = "live"
            self._sniff_worker(ctx)

        threading.Thread(target=_run, daemon=True).start()

    def _sniff_worker(self, ctx: Any) -> None:
        def _on_tick(_channel: int, count: int) -> None:
            self._rate_samples.append(count)

        threading.Thread(
            target=lambda: self._run_sniff(ctx, _on_tick),
            daemon=True,
        ).start()

    def _run_sniff(self, ctx: Any, on_tick) -> None:
        try:
            ctx.hal.wifi_sniff_packets("wlan0", on_tick, lambda: self._stop_event.is_set())
        except Exception as e:
            if self._view == "live":
                self._error = str(e)
                self._view = "error"

    def _stop_monitor(self, ctx: Any) -> None:
        self._stop_event.set()
        try:
            ctx.hal.wifi_nexmon_swap(False)
        except Exception:
            pass
        self._view = "ready"

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "NATIVE MONITOR", title_color=_t.accent, bg_color=_t.status_bg)

        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        renderers = {
            "gate": self._render_gate,
            "activate_warn": self._render_activate_warn,
            "activating": self._render_activating,
            "activate_done": self._render_activate_done,
            "ready": self._render_ready,
            "live": self._render_live,
            "restore_warn": self._render_restore_warn,
            "restoring": self._render_restoring,
            "restore_done": self._render_restore_done,
            "error": self._render_error,
        }
        renderer = renderers.get(self._view, self._render_gate)
        renderer(c, img, _t, font_sm, font_xs, content_top, content_bottom, w, h)

    def _render_gate(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        c.text((_PAD_X, top + 4), "Checking nexmon state...", fill=_t.muted, font=font_xs)
        render_key_hints(c, img, [("ESC", "Exit")], text_color=_t.muted)

    def _render_warn_body(self, c, img, _t, font_xs, top, bottom, w, lines, steps, current) -> None:
        self._step_tracker.steps = steps
        self._step_tracker.current = current
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        y = top + 20
        for line in lines:
            color = WARNING if line.startswith("Recommended") else _t.muted
            c.text((_PAD_X, y), line, fill=color, font=font_xs)
            y += 10
            if y > bottom - 10:
                break

    def _render_activate_warn(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._render_warn_body(c, img, _t, font_xs, top, bottom, w, _ACTIVATE_LINES, _ACTIVATE_STEPS, 0)
        render_key_hints(c, img, [("OK", "Activate"), ("ESC", "Cancel")], text_color=_t.muted)

    def _render_activating(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._step_tracker.steps = _ACTIVATE_STEPS
        self._step_tracker.current = 1
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        c.text((_PAD_X, top + 24), "Activating...", fill=_t.muted, font=font_xs)
        render_key_hints(c, img, [("ESC", "Exit")], text_color=_t.muted)

    def _render_activate_done(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._step_tracker.steps = _ACTIVATE_STEPS
        self._step_tracker.current = 2
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        draw_alert(
            img, (_PAD_X, top + 22, w - _PAD_X, bottom),
            "REBOOT REQUIRED: WiFi stays disabled until you reboot.",
            draw=c, variant="warning", font=font_xs,
        )
        render_key_hints(c, img, [("OK", "Done")], text_color=_t.muted)

    def _render_ready(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        c.text((_PAD_X, top + 2), "FIRMWARE", fill=_t.accent, font=font_xs)
        c.text((_PAD_X + 60, top + 2), "nexmon active", fill=SUCCESS, font=font_xs)
        c.text((_PAD_X, top + 14), "MONITOR", fill=_t.accent, font=font_xs)
        c.text((_PAD_X + 60, top + 14), "off", fill=_t.muted, font=font_xs)
        c.text((_PAD_X, top + 30), "wlan0 · no radiotap · no injection", fill=_t.muted, font=font_xs)
        render_action_bar(
            c, img, ["On", "Reset"],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def _render_live(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        samples = list(self._rate_samples)
        c.text((_PAD_X, top), "MONITOR ON · wlan0", fill=SUCCESS, font=font_xs)
        if not samples:
            c.text((_PAD_X, top + 14), "Listening...", fill=_t.muted, font=font_xs)
        else:
            self._chart.samples = [float(s) for s in samples]
            self._chart.color = _t.accent
            chart_rect = (_PAD_X, top + 12, w - _PAD_X * 2, bottom - top - 14)
            self._chart.render(c, img, chart_rect)
        render_action_bar(
            c, img, ["Off"],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def _render_restore_warn(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._render_warn_body(c, img, _t, font_xs, top, bottom, w, _RESTORE_LINES, _RESTORE_STEPS, 0)
        render_key_hints(c, img, [("OK", "Restore"), ("ESC", "Cancel")], text_color=_t.muted)

    def _render_restoring(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._step_tracker.steps = _RESTORE_STEPS
        self._step_tracker.current = 1
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        c.text((_PAD_X, top + 24), "Restoring...", fill=_t.muted, font=font_xs)
        render_key_hints(c, img, [("ESC", "Exit")], text_color=_t.muted)

    def _render_restore_done(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._step_tracker.steps = _RESTORE_STEPS
        self._step_tracker.current = 2
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        draw_alert(
            img, (_PAD_X, top + 22, w - _PAD_X, bottom),
            "REBOOT REQUIRED: reboot now to get stock WiFi back.",
            draw=c, variant="warning", font=font_xs,
        )
        render_key_hints(c, img, [("OK", "Done")], text_color=_t.muted)

    def _render_error(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        draw_alert(
            img, (_PAD_X, top, w - _PAD_X, bottom),
            (self._error or "Unknown error")[:120],
            draw=c, variant="error", font=font_xs,
        )
        render_key_hints(c, img, [("OK", "Retry"), ("ESC", "Exit")], text_color=_t.muted)
