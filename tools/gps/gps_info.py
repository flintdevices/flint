from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.context import FlintContext

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import (
    SUCCESS, WARNING, ERROR,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.widgets import StatsGrid, StatCard

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 2
_POLL_INTERVAL_S = 2.0
_GPS_TIMEOUT_S   = 5.0


@flint_tool
class GpsInfoTool:
    id       = "gps_info"
    name     = N_("GPS Info")
    category = N_("GPS")
    icon     = None
    help_text = N_("""\
Displays live GPS coordinates, altitude, and fix quality.

# Controls
OK      Refresh fix
ESC     Exit
""")

    def __init__(self) -> None:
        self._fix: dict | None = None
        self._error: str | None = None
        self._polling: bool = False
        self._stop = threading.Event()
        self._repoll = threading.Event()
        self._ctx: "FlintContext | None" = None

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._fix = None
        self._error = None
        self._stop.clear()
        self._repoll.clear()
        self._polling = True
        threading.Thread(target=self._poll_worker, daemon=True).start()

    def deinit(self, ctx) -> None:
        self._stop.set()
        self._repoll.set()
        self._polling = False

    def render(self, c, img, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm   = _default_font(_t.font_size_sm)
        font_base = _default_font(_t.font_size_md)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        draw_tool_header(c, img, tr("GPS INFO"), title_color=_t.fg, bg_color=_t.status_bg)
        if self._polling:
            status_label = tr("POLLING")
            status_color = WARNING
        elif self._fix:
            status_label = tr("FIX OK")
            status_color = SUCCESS
        else:
            status_label = tr("NO FIX")
            status_color = _t.muted
        c.text((w - 60, 4), status_label, font=font_sm, fill=status_color)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            c.text((_PAD_X, content_top + 4), tr("ERR: {err}").format(err=self._error[:42]), font=font_base, fill=ERROR)
            render_key_hints(c, img, hints=[("OK", tr("Retry")), ("ESC", tr("Exit"))], text_color=_t.muted)
            return

        if self._fix is None:
            # Acquiring state
            acq_y = content_top + (content_bottom - content_top) // 2 - 6
            c.text((_PAD_X, acq_y), tr("Acquiring..."), font=font_base, fill=_t.muted)
            render_key_hints(c, img, hints=[("OK", tr("Re-poll")), ("ESC", tr("Exit"))], text_color=_t.muted)
            return

        fix = self._fix

        # StatsGrid: LAT, LON, ALT, SAT — 4 cards in 2×2 grid
        grid_h = (content_bottom - content_top) - 20  # leave room for HDOP+SPEED row
        grid = StatsGrid(cards=[
            StatCard(label=tr("LAT"),  value=f"{fix['lat']:.4f}",     color=_t.accent),
            StatCard(label=tr("LON"),  value=f"{fix['lon']:.4f}",     color=_t.accent),
            StatCard(label=tr("ALT"),  value=f"{fix['alt_m']:.0f}m",  color=_t.fg),
            StatCard(label=tr("SAT"),  value=str(fix["satellites"]),   color=SUCCESS),
        ])
        grid.render(c, img, (0, content_top, w, grid_h))

        # Second row: HDOP + SPEED as inline text
        row2_y = content_top + grid_h + _PAD_Y
        hdop_str  = tr("HDOP {v:.1f}").format(v=fix['hdop'])
        speed_str = tr("SPD {v:.1f}km/h").format(v=fix['speed_kmh'])
        c.text((_PAD_X, row2_y), hdop_str,  font=font_base, fill=_t.muted)
        c.text((_PAD_X + 90, row2_y), speed_str, font=font_base, fill=_t.muted)

        render_key_hints(c, img, hints=[("OK", tr("Re-poll")), ("ESC", tr("Exit"))], text_color=_t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "OK":
            self._error = None
            self._repoll.set()
            return None

        if key == "BACK":
            self._stop.set()
            self._repoll.set()
            return "BACK"

        return None

    def _poll_worker(self) -> None:
        try:
            while not self._stop.is_set():
                self._repoll.clear()
                try:
                    if self._ctx is None:
                        break
                    fix = self._ctx.hal.gps_read(timeout_s=_GPS_TIMEOUT_S)
                    if fix is not None:
                        self._fix = fix
                        self._error = None
                except Exception as exc:
                    self._error = str(exc)[:48]

                # Wait for poll interval or a forced re-poll trigger
                self._repoll.wait(timeout=_POLL_INTERVAL_S)
        finally:
            self._polling = False
