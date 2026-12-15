from __future__ import annotations

import threading
from typing import Any

from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import WARNING
from pixie.key_hints import render_key_hints
from pixie.primitives import HEADER_H, draw_tool_header
from flint.core.i18n import tr


_BODY = [
    "This tool requires a USB Wi-Fi",
    "adapter with monitor mode support.",
    "",
    "Connect a dongle:",
    "  • MT7612U",
    "  • AR9271",
    "",
    "Wi-Fi › Settings › Monitor Setup",
    "for details.",
]

_CHECKING = "Checking for a monitor-capable adapter..."
_NEXMON_ALTERNATIVE_BODY = [
    "USB dongle selected, not found.",
    "Nexmon firmware is ready.",
    "To switch: Wi-Fi > Settings",
    "> Monitor > Source (key 4).",
]


class MonitorGate:
    """Live check for a monitor-capable USB dongle.

    Probes ctx.hal.wifi_monitor_iface() in a background thread — that call
    shells out (iw/readlink) so it must never run on the render/init hot path
    directly — so a dongle plugged in after the tool was opened is picked up
    without restarting flint.

    Usage in a tool:
        __init__:  self._gate = MonitorGate()
        init(ctx): self._gate.check(ctx)   # always, unconditionally
        render():  if self._gate.blocked: self._gate.render(c, img, theme); return
        on_key():  if self._gate.blocked: return self._gate.on_key(ctx, key)
    """

    def __init__(self) -> None:
        self._available: bool | None = None  # None = not checked yet / checking
        self._checking = False

    @property
    def blocked(self) -> bool:
        """True unless a monitor-capable dongle has just been confirmed present."""
        return self._available is not True

    def check(self, ctx: Any) -> None:
        """Kick a background probe if one isn't already in flight."""
        if self._checking:
            return
        self._checking = True

        def _probe() -> None:
            try:
                available = ctx.hal.wifi_monitor_iface() is not None
            except Exception:
                available = False
            self._available = available
            self._checking = False

        threading.Thread(target=_probe, daemon=True).start()

    def on_key(self, ctx: Any, key: str) -> "str | None":
        """Handle input while blocked. Returns 'BACK' to exit, None otherwise."""
        if key == "BACK":
            return "BACK"
        if key == "OK" and not self._checking:
            self._available = None
            self.check(ctx)
        return None

    def render(self, draw: ScaledDraw, img: Any, theme: Any) -> None:
        render_no_monitor(draw, img, theme, checking=self._checking)


def render_no_monitor(
    draw: ScaledDraw,
    img,
    theme,
    checking: bool = False,
    nexmon_available: bool = False,
) -> None:
    """Render the monitor mode unavailable screen."""
    t = theme
    draw.rectangle([(0, 0), (getattr(img, "width", 320), getattr(img, "height", 170))], fill=t.bg)
    draw_tool_header(draw, img, "MONITOR MODE", status_text="UNAVAILABLE")

    font = _default_font(t.font_size_xs)
    y = HEADER_H + 4
    if checking:
        draw.text((4, y), _CHECKING, fill=t.muted, font=font)
        y += 16
    body = _NEXMON_ALTERNATIVE_BODY if nexmon_available and not checking else _BODY
    for line in body:
        color = WARNING if line.startswith("Connect") else t.fg
        draw.text((4, y), line, fill=color, font=font)
        y += 12

    render_key_hints(draw, img, [("OK", tr("Check again")), ("ESC", tr("Exit"))], text_color=t.muted)
