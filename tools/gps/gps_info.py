from __future__ import annotations

import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flint.core.context import FlintContext

from flint.core.tool import flint_tool
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT,
    SUCCESS, WARNING, ERROR,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets import StatsGrid, StatCard

_HEADER_H = 18
_PAD_X    = 4
_PAD_Y    = 2
_POLL_INTERVAL_S = 2.0
_GPS_TIMEOUT_S   = 5.0


@flint_tool
class GpsInfoTool:
    id       = "gps_info"
    name     = "GPS Info"
    category = "GPS"
    icon     = None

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

    def render(self, draw, img, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm   = load_font("sm")
        font_base = load_font("base")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        # Header bar
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), "GPS INFO", font=font_sm, fill=TEXT_PRIMARY)
        if self._polling:
            status_label = "POLLING"
            status_color = WARNING
        elif self._fix:
            status_label = "FIX OK"
            status_color = SUCCESS
        else:
            status_label = "NO FIX"
            status_color = TEXT_MUTED
        draw.text((w - 60, 4), status_label, font=font_sm, fill=status_color)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            draw.text((_PAD_X, content_top + 4), f"ERR: {self._error[:42]}", font=font_base, fill=ERROR)
            render_key_hints(draw, img, hints=[("TAB", "Retry"), ("BACK", "Exit")])
            return

        if self._fix is None:
            # Acquiring state
            acq_y = content_top + (content_bottom - content_top) // 2 - 6
            draw.text((_PAD_X, acq_y), "Acquiring...", font=font_base, fill=TEXT_MUTED)
            render_key_hints(draw, img, hints=[("TAB", "Re-poll"), ("BACK", "Exit")])
            return

        fix = self._fix

        # StatsGrid: LAT, LON, ALT, SAT — 4 cards in 2×2 grid
        grid_h = (content_bottom - content_top) - 20  # leave room for HDOP+SPEED row
        grid = StatsGrid(cards=[
            StatCard(label="LAT",  value=f"{fix['lat']:.4f}",     color=TEXT_ACCENT),
            StatCard(label="LON",  value=f"{fix['lon']:.4f}",     color=TEXT_ACCENT),
            StatCard(label="ALT",  value=f"{fix['alt_m']:.0f}m",  color=TEXT_PRIMARY),
            StatCard(label="SAT",  value=str(fix["satellites"]),   color=SUCCESS),
        ])
        grid.render(draw, img, (0, content_top, w, grid_h))

        # Second row: HDOP + SPEED as inline text
        row2_y = content_top + grid_h + _PAD_Y
        hdop_str  = f"HDOP {fix['hdop']:.1f}"
        speed_str = f"SPD {fix['speed_kmh']:.1f}km/h"
        draw.text((_PAD_X, row2_y), hdop_str,  font=font_base, fill=TEXT_MUTED)
        draw.text((_PAD_X + 90, row2_y), speed_str, font=font_base, fill=TEXT_MUTED)

        render_key_hints(draw, img, hints=[("TAB", "Re-poll"), ("BACK", "Exit")])

    def on_key(self, ctx, key: str) -> None:
        if key in ("KEY1", "TAB"):
            self._error = None
            self._repoll.set()
            return

        if key == "BACK":
            self._stop.set()
            self._repoll.set()
            return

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
