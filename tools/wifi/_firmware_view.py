"""Firmware view for the Settings hub — the old NEXMON tool as a section.

Owns the firmware lifecycle only: Activate (swap to the nexmon-patched
build) and Restore (swap back to stock) — both rare and risky enough to keep
an explicit warning, and both reboot the device automatically because
brcmfmac only loads firmware at boot.

The hub owns the probe and hands this view a snapshot; the view never calls
wifi_nexmon_active() itself. See ADR-0033 and ADR-0035.
"""
from __future__ import annotations
from flint.core.i18n import N_, tr

import threading
import time
from typing import Any, Callable

from flint.core.errors import FlintHWUnavailableError
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING
from flint.ui.key_hints import HINT_H, render_action_bar, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY1
from pixie.widgets import StepTracker

_PAD_X = 4
_PAD_Y = 2

_ACTIVATE_STEPS = [N_("Activate"), N_("Reboot")]
_RESTORE_STEPS = [N_("Restore"), N_("Reboot")]

# brcmfmac only reads firmware at probe time, so the swap is followed by an
# automatic reboot. Keep the "rebooting" frame on screen briefly before the
# display goes dark, otherwise the user sees it flash by without context.
_REBOOT_VISIBLE_S = 1.5

_ACTIVATE_LINES = [
    N_("This swaps the onboard WiFi chip's"),
    N_("firmware for the nexmon-patched"),
    N_("build, then reboots automatically."),
    N_("Monitor mode works after the reboot."),
    "",
    N_("wlan0 keeps using stock firmware"),
    N_("until the reboot completes."),
    "",
    N_("Recommended: keep eth0 connected."),
]

_RESTORE_LINES = [
    N_("This reverts the onboard WiFi chip"),
    N_("back to its stock firmware, then"),
    N_("reboots automatically."),
    N_("Monitor mode stops working."),
    "",
    N_("Recommended: keep eth0 connected."),
]


class FirmwareView:
    def __init__(self) -> None:
        self._view: str = "gate"
        self._error: str | None = None
        self._step_tracker = StepTracker(steps=[], current=0)
        self._action_steps: list[str] = _ACTIVATE_STEPS

    def reset(self) -> None:
        self._view = "gate"
        self._error = None
        self._step_tracker.steps = []
        self._step_tracker.current = 0
        self._action_steps = _ACTIVATE_STEPS

    def apply(self, state: dict) -> None:
        """Map the hub probe to a gate state without clobbering an action."""
        if self._view not in ("gate", "activate_warn", "ready", "pending_reboot"):
            return
        if not state.get("firmware_probed"):
            return
        if state.get("firmware_error"):
            self._error = str(state["firmware_error"])
            self._view = "error"
            return
        if state.get("fw_active"):
            self._view = "ready"
        elif state.get("pending_reboot"):
            self._view = "pending_reboot"
        else:
            self._view = "activate_warn"

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------

    def on_key(self, ctx: Any, key: str, state: dict, refresh: Callable[[], None]) -> str | None:
        self.apply(state)
        if key == "BACK":
            if self._view == "restore_warn":
                self._view = "ready"
                return None
            if self._view in ("activating", "restoring", "rebooting"):
                return None
            return "POP"
        handler = {
            "activate_warn": self._on_activate_warn,
            "ready": self._on_ready,
            "restore_warn": self._on_restore_warn,
            "pending_reboot": self._on_pending_reboot,
            "error": self._on_retry,
        }.get(self._view)
        if handler is None:
            return None
        return handler(ctx, key, refresh)

    def _on_activate_warn(self, ctx: Any, key: str, refresh: Callable[[], None]) -> str | None:
        if key == "OK":
            self._start_activate(ctx, refresh)
        return None

    def _on_ready(self, ctx: Any, key: str, refresh: Callable[[], None]) -> str | None:
        if key == KEY1:
            self._view = "restore_warn"
        return None

    def _on_restore_warn(self, ctx: Any, key: str, refresh: Callable[[], None]) -> str | None:
        if key == "OK":
            self._start_restore(ctx, refresh)
        return None

    def _on_pending_reboot(self, ctx: Any, key: str, refresh: Callable[[], None]) -> str | None:
        if key == "OK":
            self._action_steps = _ACTIVATE_STEPS
            threading.Thread(target=self._reboot, args=(ctx, refresh), daemon=True).start()
        return None

    def _on_retry(self, ctx: Any, key: str, refresh: Callable[[], None]) -> str | None:
        if key == "OK":
            self._view = "gate"
            self._error = None
            refresh()
        return None

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _start_activate(self, ctx: Any, refresh: Callable[[], None]) -> None:
        self._view = "activating"
        self._action_steps = _ACTIVATE_STEPS

        def _run() -> None:
            try:
                ctx.hal.wifi_nexmon_activate_firmware()
            except FlintHWUnavailableError as e:
                self._error = str(e)
                self._view = "error"
                refresh()
                return
            self._reboot(ctx, refresh)

        threading.Thread(target=_run, daemon=True).start()

    def _start_restore(self, ctx: Any, refresh: Callable[[], None]) -> None:
        self._view = "restoring"
        self._action_steps = _RESTORE_STEPS

        def _run() -> None:
            try:
                ctx.hal.wifi_nexmon_restore_firmware()
            except FlintHWUnavailableError as e:
                self._error = str(e)
                self._view = "error"
                refresh()
                return
            self._reboot(ctx, refresh)

        threading.Thread(target=_run, daemon=True).start()

    def _reboot(self, ctx: Any, refresh: Callable[[], None]) -> None:
        """Show the reboot step, then reboot the device automatically."""
        self._view = "rebooting"
        refresh()
        time.sleep(_REBOOT_VISIBLE_S)
        try:
            ctx.hal.sys_reboot()
        except FlintHWUnavailableError as e:
            self._error = f"Reboot failed: {e}"
            self._view = "error"
            refresh()

    # ------------------------------------------------------------------
    # Render
    # ------------------------------------------------------------------

    def render(self, c: ScaledDraw, img, theme: Theme | None, state: dict) -> None:
        self.apply(state)
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)
        font_xs = _default_font(_t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr('FIRMWARE'), title_color=_t.accent, bg_color=_t.status_bg)

        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        renderers = {
            "gate": self._render_gate,
            "activate_warn": self._render_activate_warn,
            "activating": self._render_activating,
            "rebooting": self._render_rebooting,
            "pending_reboot": self._render_pending_reboot,
            "ready": self._render_ready,
            "restore_warn": self._render_restore_warn,
            "restoring": self._render_restoring,
            "error": self._render_error,
        }
        renderer = renderers.get(self._view, self._render_gate)
        renderer(c, img, _t, font_sm, font_xs, content_top, content_bottom, w, h, state)

    def _render_gate(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        c.text((_PAD_X, top + 4), tr('Checking nexmon state...'), fill=_t.muted, font=font_xs)
        render_key_hints(c, img, [("ESC", tr('Exit'))], text_color=_t.muted)

    def _render_warn_body(self, c, img, _t, font_xs, top, bottom, w, lines, steps, current) -> None:
        self._step_tracker.steps = [tr(step) for step in steps]
        self._step_tracker.current = current
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        y = top + 20
        for line in lines:
            color = WARNING if line.startswith("Recommended") else _t.muted
            c.text((_PAD_X, y), tr(line), fill=color, font=font_xs)
            y += 10
            if y > bottom - 10:
                break

    def _render_activate_warn(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        self._render_warn_body(c, img, _t, font_xs, top, bottom, w, _ACTIVATE_LINES, _ACTIVATE_STEPS, 0)
        render_key_hints(c, img, [("OK", tr('Activate')), ("ESC", tr('Cancel'))], text_color=_t.muted)

    def _render_activating(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        self._step_tracker.steps = [tr(step) for step in _ACTIVATE_STEPS]
        self._step_tracker.current = 1
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        c.text((_PAD_X, top + 24), tr('Activating...'), fill=_t.muted, font=font_xs)
        render_key_hints(c, img, [("ESC", tr('Exit'))], text_color=_t.muted)

    def _render_rebooting(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        self._step_tracker.steps = [tr(step) for step in self._action_steps]
        self._step_tracker.current = 2
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        c.text((_PAD_X, top + 24), tr('Rebooting automatically...'), fill=_t.muted, font=font_xs)
        c.text(
            (_PAD_X, top + 38),
            tr('The device restarts to load the firmware.'),
            fill=_t.muted, font=font_xs,
        )

    def _render_pending_reboot(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        self._step_tracker.steps = [tr(step) for step in _ACTIVATE_STEPS]
        self._step_tracker.current = 1
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        draw_alert(
            img, (_PAD_X, top + 22, w - _PAD_X, bottom),
            tr('Firmware copied, but the device has not rebooted yet. Reboot now to load it.'),
            draw=c, variant="warning", font=font_xs,
        )
        render_key_hints(c, img, [("OK", tr('Reboot')), ("ESC", tr('Exit'))], text_color=_t.muted)

    def _render_ready(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        monitor_on = bool(state.get("monitor_on"))
        c.text((_PAD_X, top + 2), tr('FIRMWARE'), fill=_t.accent, font=font_xs)
        c.text((_PAD_X + 60, top + 2), tr('nexmon active'), fill=SUCCESS, font=font_xs)
        c.text((_PAD_X, top + 14), tr('MONITOR'), fill=_t.accent, font=font_xs)
        c.text(
            (_PAD_X + 60, top + 14),
            tr('on') if monitor_on else tr('off'),
            fill=SUCCESS if monitor_on else _t.muted,
            font=font_xs,
        )
        c.text((_PAD_X, top + 30), tr('wlan0 · no radiotap · no injection'), fill=_t.muted, font=font_xs)
        c.text(
            (_PAD_X, top + 44),
            tr('Monitor on/off is per-tool — see'),
            fill=_t.muted, font=font_xs,
        )
        c.text((_PAD_X, top + 54), tr('sniffing tools under WiFi.'), fill=_t.muted, font=font_xs)
        render_action_bar(
            c, img, [tr('Revert')],
            base_centers=state.get("slot_centers"),
            key_labels=state.get("slot_key_labels"),
        )

    def _render_restore_warn(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        self._render_warn_body(c, img, _t, font_xs, top, bottom, w, _RESTORE_LINES, _RESTORE_STEPS, 0)
        render_key_hints(c, img, [("OK", tr('Restore')), ("ESC", tr('Cancel'))], text_color=_t.muted)

    def _render_restoring(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        self._step_tracker.steps = [tr(step) for step in _RESTORE_STEPS]
        self._step_tracker.current = 1
        self._step_tracker.render(c, img, (_PAD_X, top, w - _PAD_X * 2, 16))
        c.text((_PAD_X, top + 24), tr('Restoring...'), fill=_t.muted, font=font_xs)
        render_key_hints(c, img, [("ESC", tr('Exit'))], text_color=_t.muted)

    def _render_error(self, c, img, _t, font_sm, font_xs, top, bottom, w, h, state) -> None:
        draw_alert(
            img, (_PAD_X, top, w - _PAD_X, bottom),
            (self._error or tr("Unknown error"))[:120],
            draw=c, variant="error", font=font_xs,
        )
        render_key_hints(c, img, [("OK", tr('Retry')), ("ESC", tr('Exit'))], text_color=_t.muted)
