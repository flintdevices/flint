from __future__ import annotations

from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import WARNING
from pixie.key_hints import render_key_hints
from pixie.primitives import HEADER_H, draw_tool_header


_BODY = [
    "This tool requires a Wi-Fi adapter",
    "with monitor mode support.",
    "",
    "Options:",
    "  \u2022 Install nexmon (native chip)",
    "  \u2022 Connect a USB dongle",
    "    (MT7612U or AR9271)",
    "",
    "Wi-Fi \u203a Settings \u203a Monitor Setup",
    "for install instructions.",
]


def render_no_monitor(draw: ScaledDraw, img, theme) -> None:
    """Render the monitor mode unavailable screen."""
    t = theme
    draw.rectangle([(0, 0), (getattr(img, "width", 320), getattr(img, "height", 170))], fill=t.bg)
    draw_tool_header(draw, img, "MONITOR MODE", status_text="UNAVAILABLE")

    font = _default_font(t.font_size_xs)
    y = HEADER_H + 4
    for line in _BODY:
        color = WARNING if line.startswith("Options") else t.fg
        draw.text((4, y), line, fill=color, font=font)
        y += 12

    render_key_hints(draw, img, [("BACK", "Exit")], text_color=t.muted)
