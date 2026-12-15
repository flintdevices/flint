"""PSA (Peugeot/Citroen) Mode 0x36 key bruteforce tool (issue #276,
ProtoPirate port -- UI on top of the #275 engine).

Ported from ProtoPirate's `BruteForceState` (protocols/bruteforce_types.h)
state machine: IDLE/RUNNING/FOUND/NOT_FOUND/CANCELLED. The real UI reference
(scenes/plugins/protopirate_bruteforce_plugin.c) is Flipper-GUI-specific and
not transliterated; this screen follows flint's own rich-visuals contract
(tools/CLAUDE.md) instead -- a `RadarPulse` + `ProgressBar` while searching
(never a frozen "Searching..." string), and a clear FOUND/NOT_FOUND/CANCELLED
result screen.
"""
from __future__ import annotations

import threading

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.key_hints import HINT_H, render_key_hints
from flint.ui.primitives import HEADER_H, draw_tool_header
from flint.ui.theme import Theme
from pixie.font import load_font
from pixie.render_target import RenderTarget
from pixie.screens.param_screen import ParamDef, ParamScreen
from pixie.widgets.canvas import Canvas
from pixie.widgets.progress_bar import ProgressBar
from pixie.widgets.radar_pulse import RadarPulse
from pixie.widgets.stat_card import StatCard
from pixie.widgets.stats_grid import StatsGrid
from tools.rf._visuals import anim_phase
from tools.rf.psa_bruteforce_engine import (
    STATUS_CANCELLED,
    STATUS_FOUND,
    STATUS_NOT_FOUND,
    run,
)

_MASK64 = (1 << 64) - 1

_PARAMS = [
    ParamDef(
        key="key1",
        label=tr("Key1"),
        type="string",
        default="0" * 16,
        description=tr("Captured frame's 64-bit Key1 (hex) -- from a PSA Mode 0x36 decode"),
    ),
    ParamDef(
        key="key2",
        label=tr("Key2"),
        type="string",
        default="0" * 4,
        description=tr("Captured frame's 16-bit Key2 (hex)"),
    ),
]


def _parse_hex(value: object, mask: int) -> int:
    text = str(value).strip()
    if not text:
        return 0
    try:
        return int(text, 16) & mask
    except ValueError:
        return 0


@flint_tool
class PsaBruteforceTool:
    id = "psa_bruteforce"
    name = N_("PSA Bruteforce")
    category = N_("RF")
    icon = chr(0xF002)  # fa-magnifying-glass
    help_text = N_("""# PSA Bruteforce
Searches two fixed 16.7M-candidate key spaces to recover the serial,
counter and button from a captured PSA (Peugeot/Citroen) Mode 0x36
frame -- for vehicles you are authorized to test. This is CPU-bound and
can take a long time; the bar shows how far along it is.

# Controls
OK      Start search / new search
ESC     Cancel / Exit
""")

    def __init__(self) -> None:
        self._param_screen: ParamScreen | None = None
        self._state = "PARAMS"
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._progress_current = 0
        self._progress_total = 1
        self._result: dict | None = None

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx) -> None:
        has_keyboard = getattr(ctx.capabilities, "has_keyboard", True)
        self._param_screen = ParamScreen(tr("PSA Bruteforce"), list(_PARAMS), has_keyboard=has_keyboard)
        self._state = "PARAMS"
        self._cancel.set()  # release any worker left from a previous visit
        self._cancel = threading.Event()
        self._result = None
        self._progress_current = 0
        self._progress_total = 1

    def deinit(self, ctx) -> None:
        self._cancel.set()
        if self._worker is not None:
            self._worker.join(timeout=2)
            self._worker = None

    def is_text_editing(self, ctx) -> bool:
        if self._state == "PARAMS" and self._param_screen is not None:
            return self._param_screen.is_text_editing()
        return False

    def on_key(self, ctx, key: str) -> str | tuple | None:
        if self._state == "PARAMS":
            if self._param_screen is None:
                return None
            result = self._param_screen.on_key(key)
            if isinstance(result, tuple):
                return result
            if result == "RUN":
                self._start_search()
            elif result == "BACK":
                return "BACK"
            return None

        if self._state == "RUNNING":
            if key == "BACK":
                self._cancel.set()
            return None

        # state == "RESULT"
        if key in ("OK", "BACK"):
            self._state = "PARAMS"
            self._result = None
        return None

    def render(self, draw: "RenderTarget", img, theme: "Theme | None" = None) -> None:
        if self._state == "PARAMS" and self._param_screen is not None:
            self._param_screen.render(draw, img, theme)
            return

        t = theme if theme is not None else Theme()

        def _paint(c: "RenderTarget", canvas_img, rect: tuple[int, int, int, int]) -> None:
            _x0, _y0, w, h = rect
            font_sm = load_font(t.font_size_sm)
            font_xs = load_font(t.font_size_xs)

            c.rectangle([(0, 0), (w, h)], fill=t.bg)
            draw_tool_header(c, canvas_img, tr("PSA BRUTEFORCE"), title_color=t.accent, bg_color=t.status_bg)

            body_top = HEADER_H + 8

            if self._state == "RUNNING":
                total = max(1, self._progress_total)
                frac = min(1.0, self._progress_current / total)

                c.text((8, body_top), tr("Searching key space..."), fill=WARNING, font=font_sm)
                c.text((8, body_top + 18), tr("{current:,} / {total:,} candidates").format(
                    current=self._progress_current, total=total), fill=t.muted, font=font_xs)
                c.text((8, body_top + 32), tr("Progress: {pct}%").format(pct=int(frac * 100)), fill=t.muted, font=font_xs)

                RadarPulse(anim_phase(0.8), color=WARNING, bg=t.bg, outward=True).render(
                    c, canvas_img, (w - 48, body_top, 40, 40))
                ProgressBar(frac, color=WARNING).render(
                    c, canvas_img, (8, body_top + 50, w - 16, 10))
                return

            # state == "RESULT"
            result = self._result or {}
            status = result.get("status")

            if status == STATUS_FOUND:
                c.text((8, body_top), tr("KEY FOUND"), fill=SUCCESS, font=font_sm)
                cards = [
                    StatCard(tr("SERIAL"), f"0x{result.get('decrypted_serial', 0):06X}", SUCCESS),
                    StatCard(tr("COUNTER"), f"0x{result.get('decrypted_counter', 0):07X}", SUCCESS),
                    StatCard(tr("BUTTON"), f"0x{result.get('decrypted_button', 0):X}", SUCCESS),
                    StatCard(tr("CRC"), f"0x{result.get('decrypted_crc', 0):02X}", SUCCESS),
                ]
                StatsGrid(cards).render(c, canvas_img, (8, body_top + 20, w - 16, h - body_top - 20 - HINT_H))
            elif status == STATUS_NOT_FOUND:
                c.text((8, body_top), tr("NOT FOUND"), fill=WARNING, font=font_sm)
                c.text((8, body_top + 18), tr("Key not found in either search space."),
                       fill=t.muted, font=font_xs)
            elif status == STATUS_CANCELLED:
                c.text((8, body_top), tr("CANCELLED"), fill=t.muted, font=font_sm)
                c.text((8, body_top + 18), tr("Search was cancelled."), fill=t.muted, font=font_xs)
            else:
                c.text((8, body_top), tr("NO RESULT"), fill=ERROR, font=font_sm)

        canvas = Canvas(painter=_paint)
        canvas.render(draw, img, (0, 0, img.width, img.height))

        if self._state == "RUNNING":
            render_key_hints(draw, img, hints=[("ESC", tr("Cancel"))], text_color=t.muted)
        else:
            render_key_hints(draw, img, hints=[("OK", tr("New Search")), ("ESC", tr("Back"))], text_color=t.muted)

    # ------------------------------------------------------------------ #
    # Worker thread                                                        #
    # ------------------------------------------------------------------ #

    def _start_search(self) -> None:
        if self._param_screen is None:
            return
        key1 = _parse_hex(self._param_screen.values.get("key1", "0"), _MASK64)
        key2 = _parse_hex(self._param_screen.values.get("key2", "0"), 0xFFFF)

        self._cancel.set()
        self._cancel = threading.Event()
        self._progress_current = 0
        self._progress_total = 1
        self._result = None
        self._state = "RUNNING"
        self._worker = threading.Thread(target=self._worker_run, args=(key1, key2), daemon=True)
        self._worker.start()

    def _worker_run(self, key1: int, key2: int) -> None:
        cancel = self._cancel

        def on_progress(current: int, total: int) -> None:
            self._progress_current = current
            self._progress_total = total

        result = run(key1, key2, cancel=cancel.is_set, on_progress=on_progress)

        if self._cancel is cancel:  # not superseded by a newer run
            self._result = result
            self._state = "RESULT"
