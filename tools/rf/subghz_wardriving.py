from __future__ import annotations
import json
import threading
import time

from flint.core.context import FlintContext
from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import ERROR, WARNING
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, draw_badge, HEADER_H
from flint.ui.theme import Theme
from pixie.layout import text_row_height
from pixie.widgets import RadarPulse, ScrollableTable
from tools.rf._visuals import anim_phase
from tools.rf.ism_frequencies import DEFAULT_FREQ_MHZ, find_active_frequency
from tools.rf.protocols import try_decode

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4
# Reserved strip, below the header, for the log-count badge. AppShell draws
# the global status bar *after* the tool renders (pixie/app_shell.py),
# painting over y < theme.status_bar_h — a badge inside draw_tool_header's
# own HEADER_H strip used to be clipped to a sliver. Reserving a row below
# the header keeps it in the content area the status bar never touches.
_BADGE_ROW_H = text_row_height(Theme().font_size_xs)

_STORAGE_KEY = "log"
_RECEIVE_TIMEOUT_S = 2.0
_GPS_TIMEOUT_S = 1.0
_MAX_LOG_ENTRIES = 200  # bounded, matches OutputScreen's own unbounded-growth lesson (#152)
_DEDUP_COOLDOWN_S = 5.0  # skip re-logging the same (freq, key) seen again this soon
_LOOP_DELAY_S = 0.05     # pace the continuous sweep so it doesn't busy-spin

_COL_WIDTHS = [56, 96, 96, 68]


@flint_tool
class SubghzWardrivingTool:
    id       = "subghz_wardriving"
    name     = N_("Sub-GHz Wardriving")
    category = N_("RF")
    icon     = ""  # fa-map-location-dot
    help_text = N_("""# Sub-GHz Wardriving
Logs Sub-GHz transmitters (garage remotes, car keys, sensors) seen while
moving, tagged with GPS coordinates when a fix is available.

# Controls
UP/DOWN  Scroll log
ESC      Exit
""")

    def __init__(self) -> None:
        self._beep_enabled: bool = True
        self._ctx: FlintContext | None = None
        self._log: list[dict] = []
        self._running: bool = False
        self._error: str | None = None
        self._stop = threading.Event()
        self._last_freq_mhz: float = DEFAULT_FREQ_MHZ
        self._table = ScrollableTable(
            columns=[tr('FREQ'), tr('PROTO'), tr('KEY'), tr('GPS')], col_widths=_COL_WIDTHS,
        )
        self._last_seen: dict[tuple[int, int], float] = {}

    # ------------------------------------------------------------------ #
    # Tool contract                                                        #
    # ------------------------------------------------------------------ #

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._beep_enabled = PrefsStore.beep_enabled()
        self._error = None
        self._stop.clear()
        self._log = self._load_log()
        self._running = True
        threading.Thread(target=self._worker, daemon=True).start()

    def deinit(self, ctx: FlintContext) -> None:
        self._stop.set()
        self._running = False

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(_t.font_size_sm)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("SUBGHZ WARDRIVING"), title_color=_t.accent, bg_color=_t.status_bg)

        count_label = str(len(self._log))
        badge_w = int(_default_font(_t.font_size_xs).getlength(count_label)) + 8
        badge_h = _BADGE_ROW_H - 4
        badge_y0 = _HEADER_H + _PAD_Y + 2
        # draw=c is required: without it draw_badge draws straight onto the
        # physical canvas in logical coordinates, which only looks right at
        # scale=1 — under the emulator's HiDPI scale (flint/config.py,
        # EMULATOR_SCALE=2) it lands at the wrong position/size.
        draw_badge(img, (w - badge_w - 4, badge_y0, w - 4, badge_y0 + badge_h),
                   count_label, draw=c, variant="cyan")

        content_top    = _HEADER_H + _PAD_Y + _BADGE_ROW_H
        content_bottom = h - HINT_H - _PAD_Y

        if self._error:
            msg = (tr("RF module not found (CC1101).") if "hardware" in self._error
                   else tr("ERR: {error}").format(error=self._error[:38]))
            c.text((_PAD_X, content_top + 4), msg, font=font_sm, fill=ERROR)
            render_key_hints(c, img, hints=[("ESC", tr("Exit"))], text_color=_t.muted)
            return

        if not self._log:
            RadarPulse(anim_phase(), color=_t.accent, bg=_t.bg).render(
                c, img, (_PAD_X, content_top + 4, 64, 64))
            small = _default_font(_t.font_size_xs)
            c.text((_PAD_X + 76, content_top + 6), tr("Listening..."), font=font_sm, fill=WARNING)
            c.text((_PAD_X + 76, content_top + 24), tr("Every signal heard is logged"), font=small, fill=_t.fg)
            c.text((_PAD_X + 76, content_top + 36), tr("with GPS. Keep moving."), font=small, fill=_t.fg)
            render_key_hints(c, img, hints=[("ESC", tr("Exit"))], text_color=_t.muted)
            return

        self._table.rows = [self._row_for(entry) for entry in self._log]
        self._table.highlight_last = True
        self._table.render(c, img, (_PAD_X, content_top, w - _PAD_X * 2, content_bottom - content_top))

        render_key_hints(c, img, hints=[("▲▼", tr("Scroll")), ("ESC", tr("Exit"))], text_color=_t.muted)

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if key in ("UP", "DOWN"):
            self._table.on_key(key)
            return None

        if key == "BACK":
            self._stop.set()
            self._running = False
            return "BACK"
        return None

    @staticmethod
    def _row_for(entry: dict) -> list[str]:
        freq_mhz = entry["freq_hz"] / 1_000_000
        key_hex = f"0x{entry['key']:X}" if entry["key"] else tr("RAW")
        if entry["lat"] is not None and entry["lon"] is not None:
            gps = f"{entry['lat']:.3f},{entry['lon']:.3f}"
        else:
            gps = tr("NO FIX")
        return [f"{freq_mhz:.3f}", entry["protocol"][:12], key_hex, gps]

    # ------------------------------------------------------------------ #
    # Capture / persistence                                                #
    # ------------------------------------------------------------------ #

    def _load_log(self) -> list[dict]:
        if self._ctx is None:
            return []
        try:
            raw = self._ctx.hal.storage_get(self._ctx, self.id, _STORAGE_KEY)
            return json.loads(raw) if raw else []
        except Exception:
            return []

    def _persist_log(self) -> None:
        if self._ctx is None:
            return
        self._ctx.hal.storage_set(self._ctx, self.id, _STORAGE_KEY, json.dumps(self._log))

    def _capture_once(self) -> bool:
        """One opportunistic capture attempt: sweep for an active
        frequency, receive+decode, tag with the current GPS fix (if any),
        log and persist. Returns True if something was logged.
        """
        if self._ctx is None:
            return False
        hal = self._ctx.hal

        found = find_active_frequency(hal, self._last_freq_mhz, self._stop)
        if found is None:
            return False
        self._last_freq_mhz = found

        signal = hal.rf_receive(found, timeout_s=_RECEIVE_TIMEOUT_S)
        if signal is None:
            return False
        signal = try_decode(signal)

        dedup_key = (signal["freq_hz"], signal["key"])
        now = time.time()
        last_seen_at = self._last_seen.get(dedup_key)
        if last_seen_at is not None and now - last_seen_at < _DEDUP_COOLDOWN_S:
            return False
        self._last_seen[dedup_key] = now
        if self._beep_enabled:
            hal.sound_notify()

        gps = hal.gps_read(timeout_s=_GPS_TIMEOUT_S)

        entry = {
            "freq_hz": signal["freq_hz"],
            "protocol": signal["protocol"],
            "key": signal["key"],
            "lat": gps["lat"] if gps else None,
            "lon": gps["lon"] if gps else None,
            "ts": now,
        }
        self._log.append(entry)
        if len(self._log) > _MAX_LOG_ENTRIES:
            self._log = self._log[-_MAX_LOG_ENTRIES:]
        self._persist_log()
        return True

    def _worker(self) -> None:
        if self._ctx is None:
            return
        try:
            caps = self._ctx.hal.rf_capabilities()
            if not caps.get("has_cc1101") and not caps.get("has_sdr"):
                self._error = "No RF hardware detected"
                self._running = False
                return

            while self._running and not self._stop.is_set():
                self._capture_once()
                time.sleep(_LOOP_DELAY_S)
        except Exception as exc:
            self._error = str(exc)[:50]
            self._running = False
