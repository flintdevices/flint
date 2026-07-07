"""Pixie-compatible screens for the nexmon DKMS installer / restore.

Both screens share a two-phase flow:
  Warning phase: shows a risk notice + OK/BACK.
  Running phase: live output via sys_spawn → OutputScreen.
"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from pixie.screens.output_screen import OutputScreen

from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, WARNING
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.theme import Theme

if TYPE_CHECKING:
    from flint.core.context import FlintContext


class _NexmonActionScreen:
    """Base for the nexmon install/restore screens (pushed directly via PUSH).

    Subclasses set ``module_name``, ``_argv``, ``_warn_title``, ``_warn_lines``
    and ``_ok_hint``. Lifecycle: WARN → RUNNING (output) → DONE (BACK exits).
    """

    module_name = "Nexmon"
    _argv: list[str] = []
    _warn_title = ""
    _warn_lines: list[str] = []
    _ok_hint = "Run"
    # Shown as the last output line on success — prefixed "warn" so
    # OutputScreen renders it in WARNING color instead of blending into the
    # rest of the script's stdout, since it's easy to miss the pre-run
    # warning screen and forget the reboot step once output starts scrolling.
    _done_message = ""

    def __init__(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        self._phase = "WARN"
        self._output = OutputScreen(self.module_name)
        self._killed = False
        self._worker: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Screen protocol
    # ------------------------------------------------------------------

    def on_key(self, key: str) -> str | None:
        if self._phase == "WARN":
            if key == "OK":
                self._start()
                return None
            if key == "BACK":
                return "BACK"
        else:
            result = self._output.on_key(key)
            if result == "BACK":
                self._killed = True
                if self._worker and self._worker.is_alive():
                    self._worker.join(timeout=2.0)
                return "BACK"
        return None

    def render(self, draw: ScaledDraw, img: Any, theme: Any = None) -> None:
        t = theme or Theme()
        if self._phase == "WARN":
            self._render_warn(draw, img, t)
        else:
            self._output.render(draw, img, theme)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _render_warn(self, c: ScaledDraw, img: Any, t: Theme) -> None:
        font_xs = _default_font(t.font_size_xs if hasattr(t, "font_size_xs") else t.font_size_sm - 2)
        font_sm = _default_font(t.font_size_sm)
        x = t.padding_x
        y = t.status_bar_h + t.padding_y

        c.text((x, y), self._warn_title, fill=WARNING, font=font_sm)
        y += 18

        for line in self._warn_lines:
            if line.startswith("RISKS"):
                c.text((x, y), line, fill=ERROR, font=font_xs)
            elif line.startswith("  "):
                c.text((x, y), line, fill=t.muted, font=font_xs)
            elif line:
                c.text((x, y), line, fill=t.fg, font=font_xs)
            y += 11
            if y > img.height - HINT_H - 14:
                break

        render_key_hints(c, img, [("OK", self._ok_hint), ("BACK", "Cancel")], text_color=t.muted)

    def _start(self) -> None:
        self._phase = "RUNNING"
        self._killed = False

        def _run() -> None:
            def on_line(line: str) -> None:
                self._output.push_line(line)

            try:
                rc = self._ctx.hal.sys_spawn(self._argv, on_line, lambda: self._killed)
                if rc == 0 and self._done_message:
                    self._output.push_line(f"warn: {self._done_message}")
                self._output.finish(rc)
            except Exception as exc:
                self._output.push_line(f"error: {exc}")
                self._output.finish(1)
            finally:
                self._phase = "DONE"

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()


class NexmonInstallScreen(_NexmonActionScreen):
    """Install the nexmon DKMS driver + patched firmware on the onboard chip."""

    module_name = "Nexmon Install"
    _argv = ["sudo", "/usr/lib/flint/helpers/flint-nexmon-install"]
    _warn_title = "INSTALL NEXMON"
    _ok_hint = "Install"
    _warn_lines = [
        "This will install nexmon DKMS",
        "firmware on the built-in WiFi chip.",
        "",
        "RISKS:",
        "  Replaces wlan0 firmware.",
        "  Requires reboot to activate.",
        "  May stop wlan0 if install fails.",
        "",
        "Recommended: keep eth0 connected.",
        "",
        "OK to start    BACK to cancel",
    ]


class NexmonActivateScreen(_NexmonActionScreen):
    """Select the nexmon CSI firmware alternative on the onboard chip.

    Firmware is only read at driver probe time, so this alone does not enable
    monitor mode — the device must be rebooted afterward. Enabling monitor
    mode against stock firmware hangs the SDIO bus (confirmed on hardware),
    so this step is mandatory before the first toggle.
    """

    module_name = "Nexmon Activate"
    _argv = ["sudo", "/usr/lib/flint/helpers/flint-nexmon-activate"]
    _warn_title = "ACTIVATE NEXMON FW"
    _ok_hint = "Activate"
    _done_message = (
        "REBOOT REQUIRED: WiFi stays disabled until you reboot. "
        "After rebooting, use Restore to get normal WiFi back."
    )
    _warn_lines = [
        "This selects nexmon CSI firmware",
        "on the onboard WiFi chip. Monitor",
        "mode will NOT work until you",
        "manually reboot afterward.",
        "",
        "RISKS:",
        "  wlan0 keeps using stock firmware",
        "  until reboot — this step alone",
        "  is safe and reversible.",
        "",
        "Recommended: keep eth0 connected.",
        "",
        "OK to start    BACK to cancel",
    ]


class NexmonRestoreScreen(_NexmonActionScreen):
    """Revert the onboard chip from nexmon back to stock Cypress firmware."""

    module_name = "Nexmon Restore"
    _argv = ["sudo", "/usr/lib/flint/helpers/flint-nexmon-restore"]
    _warn_title = "RESTORE STOCK"
    _ok_hint = "Restore"
    _done_message = "REBOOT REQUIRED: reboot now to load stock firmware and get WiFi back."
    _warn_lines = [
        "This reverts the built-in WiFi chip",
        "to stock Cypress firmware and",
        "removes the nexmon DKMS driver.",
        "",
        "RISKS:",
        "  Monitor mode stops working.",
        "  Requires reboot to take effect.",
        "",
        "Recommended: keep eth0 connected.",
        "",
        "OK to start    BACK to cancel",
    ]
