"""NexmonInstallScreen — pixie-compatible screen for the nexmon DKMS installer.

Warning phase: shows risk notice + OK/BACK.
Running phase: live output via sys_spawn → OutputScreen.
"""
from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any

from pixie.screens.output_screen import OutputScreen

from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.theme import Theme

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_INSTALL_ARGV = ["sudo", "/usr/lib/flint/helpers/flint-nexmon-install"]

_WARN_LINES = [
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


class NexmonInstallScreen:
    """Pixie-compatible screen (not a @flint_tool — pushed directly via PUSH).

    Lifecycle: WARN → RUNNING (output) → DONE (output stays, BACK exits).
    """

    module_name = "Nexmon Install"

    def __init__(self, ctx: "FlintContext") -> None:
        self._ctx = ctx
        self._phase = "WARN"
        self._output = OutputScreen("Nexmon Install")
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

    def render(self, draw: ScaledDraw, img: "Image.Image", theme: Any = None) -> None:
        t = theme or Theme()
        if self._phase == "WARN":
            self._render_warn(draw, img, t)
        else:
            self._output.render(draw, img, theme)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    def _render_warn(self, c: ScaledDraw, img: "Image.Image", t: Theme) -> None:
        font_xs = _default_font(t.font_size_xs if hasattr(t, "font_size_xs") else t.font_size_sm - 2)
        font_sm = _default_font(t.font_size_sm)
        x = t.padding_x
        y = t.status_bar_h + t.padding_y

        c.text((x, y), "INSTALL NEXMON", fill=WARNING, font=font_sm)
        y += 18

        for line in _WARN_LINES:
            if line.startswith("RISKS"):
                c.text((x, y), line, fill=ERROR, font=font_xs)
            elif line.startswith("  "):
                c.text((x, y), line, fill=t.muted, font=font_xs)
            elif line:
                c.text((x, y), line, fill=t.fg, font=font_xs)
            y += 11
            if y > img.height - HINT_H - 14:
                break

        render_key_hints(c, img, [("OK", "Install"), ("BACK", "Cancel")], text_color=t.muted)

    def _start(self) -> None:
        self._phase = "RUNNING"
        self._killed = False

        def _run() -> None:
            def on_line(line: str) -> None:
                self._output.push_line(line)

            try:
                rc = self._ctx.hal.sys_spawn(_INSTALL_ARGV, on_line, lambda: self._killed)
                self._output.finish(rc)
            except Exception as exc:
                self._output.push_line(f"error: {exc}")
                self._output.finish(1)
            finally:
                self._phase = "DONE"

        self._worker = threading.Thread(target=_run, daemon=True)
        self._worker.start()
