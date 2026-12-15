from __future__ import annotations

import threading
from typing import Any

from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import WARNING
from pixie.key_hints import render_key_hints
from pixie.primitives import HEADER_H, draw_tool_header
from flint.core.i18n import tr


_BODY = [
    "This tool requires nexmon",
    "monitor-mode firmware on the",
    "onboard WiFi chip (no dongle).",
    "",
    "Go activate it:",
    "  Wi-Fi > Settings > Firmware",
    "",
    "A reboot is required after",
    "activating, before this works.",
]

_CHECKING = "Checking nexmon firmware state..."
_DONGLE_ALTERNATIVE_BODY = [
    "Nexmon selected, firmware inactive.",
    "A USB monitor dongle is present.",
    "To switch: Wi-Fi > Settings",
    "> Monitor > Source (key 4).",
]


class NexmonGate:
    """Live check that nexmon-patched firmware is active on the onboard chip.

    Mirrors MonitorGate (flint/ui/monitor_unavailable.py) for the USB-dongle
    path. Probes ctx.hal.wifi_nexmon_fw_active() in a background thread — it
    hashes a firmware file, so it must never run on the render/init hot path
    directly — so activating firmware via Settings > Firmware while this tool
    is open (then coming back) is picked up without restarting flint.

    Usage in a tool:
        __init__:  self._gate = NexmonGate()
        init(ctx): self._gate.check(ctx)   # always, unconditionally
        render():  if self._gate.blocked: self._gate.render(c, img, theme); return
        on_key():  if self._gate.blocked: return self._gate.on_key(ctx, key)
    """

    def __init__(self) -> None:
        self._available: bool | None = None  # None = not checked yet / checking
        self._checking = False

    @property
    def blocked(self) -> bool:
        """True unless nexmon firmware has just been confirmed active."""
        return self._available is not True

    def check(self, ctx: Any) -> None:
        """Kick a background probe if one isn't already in flight."""
        if self._checking:
            return
        self._checking = True

        def _probe() -> None:
            try:
                available = bool(ctx.hal.wifi_nexmon_fw_active())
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
        render_no_nexmon(draw, img, theme, checking=self._checking)


def render_no_nexmon(
    draw: ScaledDraw,
    img,
    theme,
    checking: bool = False,
    dongle_available: bool = False,
) -> None:
    """Render the nexmon-firmware-not-active screen."""
    t = theme
    draw.rectangle([(0, 0), (getattr(img, "width", 320), getattr(img, "height", 170))], fill=t.bg)
    draw_tool_header(draw, img, "NEXMON REQUIRED", status_text="UNAVAILABLE")

    font = _default_font(t.font_size_xs)
    y = HEADER_H + 4
    if checking:
        draw.text((4, y), _CHECKING, fill=t.muted, font=font)
        render_key_hints(draw, img, [("ESC", tr("Exit"))], text_color=t.muted)
        return
    body = _DONGLE_ALTERNATIVE_BODY if dongle_available else _BODY
    for line in body:
        color = WARNING if line.strip().startswith("Wi-Fi") else t.fg
        draw.text((4, y), line, fill=color, font=font)
        y += 12

    render_key_hints(draw, img, [("OK", tr("Check again")), ("ESC", tr("Exit"))], text_color=t.muted)
