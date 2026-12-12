"""Manage nexmon-patched firmware on the onboard CYW43439 Wi-Fi chip.

Owns the firmware lifecycle only: Activate (swap to the nexmon-patched
build) and Restore (swap back to stock) — both reboot-gated, rare, and
risky enough to deserve their own screen with an explicit warning.

Deliberately does **not** own the monitor-mode on/off toggle itself: any
tool that needs to sniff turns nexmon monitor mode on for its own capture
session and off when done (via wifi_nexmon_swap), exactly like the existing
USB-dongle tools turn their own monitor mode on/off around a capture session
— see tools/wifi/packet_monitor.py. A tool with that need should gate on
flint.ui.nexmon_unavailable.NexmonGate and point the user here when blocked.
"""
from __future__ import annotations

import threading
from typing import Any

from flint.core.tool import flint_tool
from flint.core.errors import FlintHWUnavailableError
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import render_action_bar, render_key_hints, HINT_H
from flint.ui.primitives import draw_alert, draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import StepTracker

_PAD_X = 4
_PAD_Y = 2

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
class NexmonTool:
    id = "nexmon"
    name = "NEXMON"
    category = "WiFi"
    icon = chr(0xF2DB)  # fa-microchip
    help_text = """\
Activate or restore nexmon-patched firmware on the onboard WiFi
chip (CardputerZero only). This is setup only — tools that sniff
over nexmon turn monitor mode on/off for their own session and
will guide you here first if firmware isn't active yet.

# Controls — firmware not active
OK      Activate nexmon firmware
ESC     Exit

# Controls — firmware active
4       Restore stock firmware
ESC     Exit
"""

    def __init__(self) -> None:
        self._ctx: Any = None
        self._view: str = "gate"
        self._error: str | None = None
        self._monitor_on: bool = False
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
        self._ctx = None

    def _probe_gate(self, ctx: Any) -> None:
        try:
            fw_active = ctx.hal.wifi_nexmon_fw_active()
            monitor_on = ctx.hal.wifi_nexmon_active() if fw_active else False
            pending_reboot = False if fw_active else ctx.hal.wifi_nexmon_activation_pending_reboot()
        except Exception as e:
            self._error = str(e)
            self._view = "error"
            return
        self._monitor_on = monitor_on
        if fw_active:
            self._view = "ready"
        elif pending_reboot:
            self._view = "pending_reboot"
        else:
            self._view = "activate_warn"

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def on_key(self, ctx: Any, key: str) -> str | None:
        handler = {
            "gate": self._on_key_exit_only,
            "activate_warn": self._on_key_activate_warn,
            "activating": self._on_key_exit_only,
            "activate_done": self._on_key_done,
            "pending_reboot": self._on_key_error,
            "ready": self._on_key_ready,
            "restore_warn": self._on_key_restore_warn,
            "restoring": self._on_key_exit_only,
            "restore_done": self._on_key_done,
            "error": self._on_key_error,
        }.get(self._view)
        if handler is None:
            return None
        return handler(ctx, key)

    def _on_key_exit_only(self, ctx: Any, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        return None

    def _on_key_activate_warn(self, ctx: Any, key: str) -> str | None:
        if key == "OK":
            self._start_activate(ctx)
        elif key == "BACK":
            return "BACK"
        return None

    def _on_key_done(self, ctx: Any, key: str) -> str | None:
        if key in ("OK", "BACK"):
            return "BACK"
        return None

    def _on_key_ready(self, ctx: Any, key: str) -> str | None:
        from pixie.keys import KEY1
        if key == "BACK":
            return "BACK"
        if key == KEY1:
            self._view = "restore_warn"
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

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, "NEXMON", title_color=_t.accent, bg_color=_t.status_bg)

        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        renderers = {
            "gate": self._render_gate,
            "activate_warn": self._render_activate_warn,
            "activating": self._render_activating,
            "activate_done": self._render_activate_done,
            "pending_reboot": self._render_pending_reboot,
            "ready": self._render_ready,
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

    def _render_pending_reboot(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        self._step_tracker.steps = _ACTIVATE_STEPS
        self._step_tracker.current = 1
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        draw_alert(
            img, (_PAD_X, top + 22, w - _PAD_X, bottom),
            "Firmware activated. Reboot the device now — "
            "monitor mode will not work until you do.",
            draw=c, variant="warning", font=font_xs,
        )
        render_key_hints(c, img, [("OK", "Check again"), ("ESC", "Exit")], text_color=_t.muted)

    def _render_ready(self, c, img, _t, font_sm, font_xs, top, bottom, w, h) -> None:
        c.text((_PAD_X, top + 2), "FIRMWARE", fill=_t.accent, font=font_xs)
        c.text((_PAD_X + 60, top + 2), "nexmon active", fill=SUCCESS, font=font_xs)
        c.text((_PAD_X, top + 14), "MONITOR", fill=_t.accent, font=font_xs)
        c.text(
            (_PAD_X + 60, top + 14),
            "on" if self._monitor_on else "off",
            fill=SUCCESS if self._monitor_on else _t.muted,
            font=font_xs,
        )
        c.text((_PAD_X, top + 30), "wlan0 · no radiotap · no injection", fill=_t.muted, font=font_xs)
        c.text(
            (_PAD_X, top + 44),
            "Monitor on/off is per-tool — see",
            fill=_t.muted, font=font_xs,
        )
        c.text((_PAD_X, top + 54), "sniffing tools under WiFi.", fill=_t.muted, font=font_xs)
        render_action_bar(
            c, img, ["Reset"],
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
