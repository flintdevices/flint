"""Sub-GHz: Flipper-style Read, Read RAW and Saved (.sub files) on the CC1101."""
from __future__ import annotations

import threading
import time
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Any, Callable

from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import WARNING
from flint.ui.key_hints import ACTION_BAR_H, HINT_H, render_action_bar, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_badge, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY1, KEY2, KEY3, KEY4, KEY5
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen
from pixie.widgets import (
    ROW_H, FreqDial, Modal, ProgressBar, PulseTrain, RadarPulse,
    SpectrumBars, StepTracker, draw_scrollbar,
)
from pixie.widgets.string_editor import StringEditor
from tools.rf import _subdb, _subsend
from tools.rf._subfile import SubFile, SubFileError, from_signal, load
from tools.rf._subhistory import HistoryEntry, SignalHistory, entry_label, entry_tag
from tools.rf._sublibrary import SubLibrary, clean_name, suggest_name
from tools.rf._visuals import anim_phase, clip, durations_of, fit, protocol_label, signal_detail
from tools.rf.ism_frequencies import (
    DEFAULT_FREQ_MHZ, ISM_FREQUENCIES_MHZ, describe_frequency, next_preset,
)
from tools.rf import protocols
from tools.rf.protocols import try_decode

_PAD_X = 4
_PAD_Y = 4
_STEPS_H = 30
_SCROLL_W = 4
_SLOT_KEYS = (KEY1, KEY2, KEY3, KEY4, KEY5)   # number keys 4–8 (ADR-0022)
_TUNE_STEP_MHZ = 0.05            # matches Bruce's rf_listen.cpp UP/DOWN step
_FREQ_MIN_MHZ = 300.0
_FREQ_MAX_MHZ = 928.0
_LISTEN_SLICE_S = 1.0            # rf_receive timeout per loop, so BACK is honoured quickly
_LISTEN_PACE_S = 0.05            # breather after each hit (mocks return instantly)
_HOP_PAUSE_S = 5.0               # frequency-hop grace period after a catch (issue #277,
                                 # matches ProtoPirate's 50-tick @ ~100ms key_found pause)
_REC_MAX_S = 60.0                # provisional until GDO0 noise is measured on device
_LIVE_TAIL = 400                 # pulses kept for the scrolling REC waveform
_SENT_FLASH_S = 2.0
# Read only (not Read RAW): a frame that matches no registered protocol stays
# "RAW n pulses". hal.rf_receive()'s own floor (_MIN_TRANSITIONS=16 in
# flint/hal/real/rf.py) is tuned low enough that real short-code protocols
# (e.g. Princeton/EV1527, ~50 pulses) still reach try_decode(); confirmed on
# a real Cap CC1101 (2026-12-03) that this also lets through frequent
# unmatched noise bursts (46-108 pulses) a Flipper Zero never shows, because
# Flipper's own generic/unknown fallback (lib/subghz/protocols/bin_raw.c,
# BIN_RAW_BUF_MIN_DATA_COUNT) requires >=128 samples before it will even try
# to classify a signal as real. Only an *unmatched* ("RAW") result is held to
# that bar; a decoded protocol's own (lower) bit count always passes.
_RAW_MIN_PULSES = 128

# Freq Analyzer (issue #141): no ctx.hal.rf_spectrum_scan exists anywhere in
# the HAL (flint/hal/base.py, flint/hal/real/rf.py, flint/hal/mock/rf.py) —
# rf_rssi_at is the documented primitive for exactly this "sweep many
# frequencies to find the strongest one (spectrum views)" use (its own
# docstring in flint/hal/base.py), and tools/rf/rf_spectrum.py already
# sweeps a band the same way. Reusing it here instead of adding a parallel,
# unused HAL method (no second real consumer) per the "no abstractions
# without a current consumer" rule.
_SPEC_N_POINTS = 41                 # sweep points per pass (odd -> a center bin)
_SPEC_DWELL_S = 0.01                # per-point pacing, mirrors rf_spectrum.py's live sweep
_SPEC_ZOOM_SPANS_MHZ: tuple[float, ...] = (20.0, 10.0, 5.0, 2.0, 1.0)  # half-span, coarse->fine
_SPEC_DEFAULT_ZOOM = 1

_HOME, _READ, _DETAIL, _RAW, _BROWSE, _FILE, _NAME, _DOWNLOAD, _SPECTRUM = (
    "home", "read", "detail", "raw", "browse", "file", "name", "download", "spectrum",
)
_HOME_ROWS = (N_("Read"), N_("Read RAW"), N_("Saved"), N_("Freq Analyzer"))
_HOME_BLURBS = (
    N_("Catch a remote and see its code"),
    N_("Record anything, replay it exactly"),
    N_("Your recordings and keys"),
    N_("Live signal strength across the band"),
)
_READ_STEPS = (N_("Tune"), N_("Listen"), N_("Pick"))
_RAW_STEPS = (N_("Tune"), N_("Record"), N_("Result"))
_DL_STEPS = (N_("List"), N_("Download"), N_("Done"))


@flint_tool
class SubGhzTool:
    id = "subghz"
    name = N_("Sub-GHz")
    category = N_("RF")
    icon = ""  # fa-satellite-dish
    help_text = N_("""# Sub-GHz
Record remotes for gates, garages, sockets and sensors, keep them as
Flipper .sub files, and send them again.

# Read
Listens on one frequency and lists every signal it hears. Open one
to send it or save it.

# Read RAW
Records everything on the frequency until you stop. Press the remote
a few times while recording, then save or send the recording.

# Saved
Your .sub files in ~/.flint/subghz. Copy files from a Flipper there.
A RAW recording flint recognizes offers Decode: save its protocol and
key as a separate file instead of just the raw timing.
"Download database" fetches the UberGuidoZ/Flipper community collection
(GPL-3.0) into Community Database/, read-only. Files flint can't send yet
are marked when you browse them.

# Freq Analyzer
A live picture of signal strength around the tuned frequency. OK starts
or stops the sweep; zoom in for a close look, zoom out to see more band
at once.

# Controls
Arrows   Move / tune (LEFT/RIGHT 50 kHz, UP/DOWN band)
OK       Open / start / stop / run the selected action
4        Read: Pause / Resume listening without losing what you caught
         Freq Analyzer: Zoom in
5        Read: Toggle frequency hopping (cycles ISM frequencies while listening)
         Freq Analyzer: Zoom out
4…8      Saved: the actions shown in the footer
         (Download/Update the database, Delete a file)
ESC      Back / stop / exit
h        This help
""")

    def __init__(self, library: SubLibrary | None = None) -> None:
        self._beep_enabled: bool = True
        self._lib = library or SubLibrary()
        self._ctx: Any = None
        self._lock = threading.Lock()       # state shared with worker threads
        self._radio = threading.Lock()      # one HAL radio call at a time
        self._gen = 0                       # bumped to orphan running workers
        self._screen = _HOME
        self._sel = 0
        self._home_items = [ListItem(label=tr(label), sublabel=tr(blurb))
                            for label, blurb in zip(_HOME_ROWS, _HOME_BLURBS)]
        self._home_menu = ListMenuScreen(
            items=self._home_items, on_select=self._home_select, module_name=tr("Sub-GHz"))
        self._modal: Modal | None = None
        self._notice: str | None = None
        self._notice_variant = "error"
        self._freq_mhz = DEFAULT_FREQ_MHZ
        self._has_radio: bool | None = None  # None until the probe worker answers
        # sending
        self._sending = False
        self._sent_at: float | None = None
        # one-row action bar (detail / raw result / file view)
        self._action_labels: list[str] = []   # slot actions, left to right (ADR-0022)
        # save / rename
        self._editor = StringEditor("")
        self._pending: SubFile | None = None
        self._rename: Path | None = None
        self._after_name = _HOME
        self._name_prev_sel = 0
        self._on_saved: Callable[[Path], None] | None = None
        # read
        self._history = SignalHistory()
        self._listening = False
        self._paused = False
        self._detail: HistoryEntry | None = None
        self._read_sel = 0
        # read: frequency hopping (issue #277 — ported from ProtoPirate's
        # ProtoPirateHopperState / protopirate_hopper_update, see _advance_hop_frequency)
        self._hopping = False
        self._hop_pause_until = 0.0
        # read raw
        self._recording = False
        self._rec_stop = threading.Event()
        self._rec_started = 0.0
        self._rec_elapsed = 0.0
        self._live: list[int] = []
        self._live_count = 0
        self._recorded: SubFile | None = None
        self._rec_truncated = False
        self._rec_saved = False
        # saved
        self._browse_screen = FileBrowserScreen(
            root=self._lib.user_root, on_select=self._open_file, mode="file",
            filter=".sub", title=tr("Saved"), bounded=True)
        self._path: Path | None = None
        self._file: SubFile | None = None
        self._file_error: str | None = None
        # saved: database download
        self._dl: dict[str, Any] = {"state": "confirm", "stage": "", "done": 0,
                                     "total": None, "files": 0, "error": None}
        # freq analyzer
        self._spec_running = False
        self._spec_error: str | None = None
        self._spec_zoom_idx = _SPEC_DEFAULT_ZOOM
        self._spec_values: list[float | None] = [None] * _SPEC_N_POINTS
        self._spec_peak_idx: int | None = None
        self._spec_lo = 0.0
        self._spec_hi = 0.0

    # ------------------------------------------------------------------ #
    # Contract                                                            #
    # ------------------------------------------------------------------ #

    def init(self, ctx: Any) -> None:
        gen = self._orphan()
        self._ctx = ctx
        self._beep_enabled = PrefsStore.beep_enabled()
        self._screen, self._sel, self._modal, self._notice = _HOME, 0, None, None
        self._sending = self._listening = self._recording = False
        self._sent_at = None
        self._history.clear()
        self._has_radio = None
        self._spec_running = False
        # capabilities() powers up and probes the CC1101 (> 250 ms): never in init().
        threading.Thread(target=self._probe_worker, args=(gen,), daemon=True).start()

    def deinit(self, ctx: Any) -> None:
        self._orphan()
        self._rec_stop.set()
        self._sending = self._listening = self._recording = False
        self._spec_running = False

    def _orphan(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

    def _probe_worker(self, gen: int) -> None:
        try:
            with self._radio:
                ok = bool(self._ctx.hal.rf_capabilities().get("has_cc1101"))
        except Exception:  # noqa: BLE001 — treated as "no radio"
            ok = False
        with self._lock:
            if gen == self._gen:
                self._has_radio = ok

    # ------------------------------------------------------------------ #
    # Input                                                               #
    # ------------------------------------------------------------------ #

    def is_text_editing(self, ctx: Any) -> bool:
        """True while a text field has focus, so the input filter leaves
        f/x/z/c, 4–8 and h as typed characters (ADR-0022)."""
        return self._screen == _NAME

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            if not self._modal.active:
                self._modal = None
            return None
        handler = {
            _HOME: self._key_home, _NAME: self._key_name,
            _BROWSE: self._key_browse, _FILE: self._key_file, _DOWNLOAD: self._key_download,
            _RAW: self._key_raw, _READ: self._key_read, _DETAIL: self._key_detail,
            _SPECTRUM: self._key_spectrum,
        }[self._screen]
        return handler(key)

    def _move(self, key: str, count: int) -> None:
        if count and key == "UP":
            self._sel = (self._sel - 1) % count
        elif count and key == "DOWN":
            self._sel = (self._sel + 1) % count
        elif count and key == "LEFT":
            self._sel = max(0, self._sel - 5)
        elif count and key == "RIGHT":
            self._sel = min(count - 1, self._sel + 5)

    def _goto(self, screen: str, sel: int = 0) -> None:
        self._screen, self._sel, self._notice = screen, sel, None
        self._notice_variant = "error"

    def _tune(self, key: str) -> bool:
        if key in ("LEFT", "RIGHT"):
            step = _TUNE_STEP_MHZ if key == "RIGHT" else -_TUNE_STEP_MHZ
            self._freq_mhz = round(
                min(_FREQ_MAX_MHZ, max(_FREQ_MIN_MHZ, self._freq_mhz + step)), 3)
            return True
        if key in ("UP", "DOWN"):
            self._freq_mhz = next_preset(self._freq_mhz, 1 if key == "UP" else -1)
            return True
        return False

    def _set_actions(self, labels: list[str]) -> None:
        self._action_labels = list(labels)

    def _action_key(self, key: str) -> str | None:
        """Map a key to the screen's action (ADR-0022).

        Slot keys 4–8 pick the action under them in the footer; OK runs the
        first one, which every screen orders as its primary action (Send).
        """
        labels = self._action_labels
        if key == "OK":
            return labels[0] if labels else None
        if key in _SLOT_KEYS:
            slot = _SLOT_KEYS.index(key)
            return labels[slot] if slot < len(labels) else None
        return None

    def _leave_unsaved(self, unsaved: bool, then: Callable[[], None]) -> None:
        if not unsaved:
            then()
            return
        self._modal = Modal(tr("Discard?"), tr("Not saved yet."),
                            on_result=lambda yes: then() if yes else None)

    # --- home --------------------------------------------------------------

    def _key_home(self, key: str) -> str | None:
        self._home_menu.select(self._sel)
        result = self._home_menu.on_key(key)
        if self._screen == _HOME:            # OK may have left Home; _sel is now
            self._sel = self._home_menu.index  # the new screen's own selection
        return result

    def _home_select(self, i: int) -> None:
        self._sel = i
        if i in (0, 1, 3) and self._has_radio is False:
            return                           # the alert on screen says why
        if i == 0:
            self._enter_read()
        elif i == 1:
            self._enter_raw()
        elif i == 3:
            self._enter_spectrum()
        else:
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)

    # Filled in by Tasks 8-10. Kept as no-ops so Home is testable on its own.
    def _enter_read(self) -> None:
        self._history.clear()
        self._listening = False
        self._paused = False
        self._hopping = False
        self._hop_pause_until = 0.0
        self._set_actions([])
        self._goto(_READ)

    def _key_read(self, key: str) -> str | None:
        if not self._listening:
            if self._sending or self._tune(key):
                return None
            if key == "OK":
                self._start_listen()
            elif key == "BACK":
                self._goto(_HOME, 0)
            return None
        if key == KEY1:
            self._toggle_pause()
            return None
        if key == KEY2:
            self._toggle_hop()
            return None
        n = len(self._history)
        if key in ("UP", "DOWN"):
            self._move(key, n)
        elif key == "OK" and n:
            self._open_detail(min(self._sel, n - 1))
        elif key == "BACK":
            self._leave_unsaved(self._history.has_unsaved(), self._stop_listen)
        return None

    def _stop_listen(self) -> None:
        self._orphan()
        self._listening = False
        self._paused = False
        self._hopping = False
        self._history.clear()
        self._sel = 0
        self._set_actions([])

    def _read_actions(self) -> list[str]:
        return [(N_("Resume") if self._paused else N_("Pause")),
                (N_("No Hop") if self._hopping else N_("Hop"))]

    def _start_listen(self) -> None:
        gen = self._orphan()
        self._listening, self._paused, self._notice = True, False, None
        self._set_actions(self._read_actions())
        threading.Thread(target=self._listen_loop, args=(gen,), daemon=True).start()

    def _toggle_pause(self) -> None:
        if self._paused:
            gen = self._orphan()
            self._paused = False
            self._set_actions(self._read_actions())
            threading.Thread(target=self._listen_loop, args=(gen,), daemon=True).start()
        else:
            self._orphan()           # stops the running listen loop
            self._paused = True
            self._set_actions(self._read_actions())

    def _toggle_hop(self) -> None:
        """ADR-0022 slot action — ported from ProtoPirate's Hopping config
        toggle (scenes/plugins/protopirate_config_plugin.c:
        protopirate_scene_receiver_config_set_hopping_running), which starts
        the hopper at the first entry of its frequency table on enable."""
        self._hopping = not self._hopping
        if self._hopping:
            self._freq_mhz = ISM_FREQUENCIES_MHZ[0]
            self._hop_pause_until = 0.0
        self._set_actions(self._read_actions())

    def _advance_hop_frequency(self) -> None:
        """Round-robin step to the next frequency in the curated ISM table —
        ported from protopirate_txrx.c's protopirate_hopper_update, which
        advances hopper_idx_frequency through subghz_setting's hopper table
        each time no signal is caught. flint's rf_receive() already blocks
        and demodulates for one dwell (_LISTEN_SLICE_S) per call, taking the
        place of the origin's per-tick RSSI pre-check (ProtoPirateHopperState
        RSSITimeOut) — there is no separate mid-dwell RSSI poll here."""
        freqs = ISM_FREQUENCIES_MHZ
        try:
            idx = freqs.index(self._freq_mhz)
        except ValueError:
            idx = -1
        self._freq_mhz = freqs[(idx + 1) % len(freqs)]

    def _open_detail(self, i: int) -> None:
        self._read_sel = i
        self._detail = self._history.entries[i]
        self._set_actions([N_("Send"), N_("Save")])
        self._sent_at = None
        self._goto(_DETAIL)

    def _key_detail(self, key: str) -> str | None:
        e = self._detail
        if key == "BACK":
            self._goto(_READ, self._read_sel)
            return None
        if self._sending or e is None:
            return None
        action = self._action_key(key)
        if action == "Send":
            self._start_send(from_signal(e.signal), resume_listen=self._listening)
        elif action == "Save":
            self._save_entry(e)
        return None

    def _save_entry(self, e: HistoryEntry) -> None:
        sub = from_signal(e.signal)

        def mark(path: Path) -> None:
            e.saved = True

        self._ask_name(sub, suggest_name(sub), _DETAIL, on_saved=mark)

    def _enter_raw(self) -> None:
        self._recorded, self._recording, self._rec_saved = None, False, False
        self._live, self._live_count = [], 0
        self._goto(_RAW)

    def _key_raw(self, key: str) -> str | None:
        if self._recording:
            if key == "OK":
                self._rec_stop.set()
            elif key == "BACK":
                self._orphan()
                self._rec_stop.set()
                self._recording, self._recorded, self._live = False, None, []
            return None
        if self._recorded is None:                       # idle: tune, then REC
            if self._sending or self._tune(key):
                return None
            if key == "OK":
                self._start_record()
            elif key == "BACK":
                self._goto(_HOME, 1)
            return None
        if key == "BACK":                                # stopped
            self._leave_unsaved(not self._rec_saved, lambda: self._goto(_HOME, 1))
            return None
        if self._sending:
            return None
        action = self._action_key(key)
        if action == "Send":
            self._start_send(self._recorded)
        elif action == "Save":
            self._save_recording()
        elif action == "New":
            self._leave_unsaved(not self._rec_saved, self._enter_raw)
        return None

    def _save_recording(self) -> None:
        if self._recorded is not None:
            self._ask_name(self._recorded, suggest_name(self._recorded), _RAW,
                           on_saved=self._recording_saved)

    def _recording_saved(self, path: Path) -> None:
        self._rec_saved = True

    def _start_record(self) -> None:
        gen = self._orphan()
        self._rec_stop = threading.Event()
        self._recording, self._recorded, self._rec_truncated, self._rec_saved = True, None, False, False
        self._live, self._live_count, self._notice = [], 0, None
        self._rec_started = time.monotonic()
        threading.Thread(target=self._record_worker,
                         args=(gen, self._rec_stop, self._freq_mhz), daemon=True).start()

    def _record_worker(self, gen: int, stop_ev: threading.Event, freq_mhz: float) -> None:
        def on_pulses(batch: list[int]) -> None:
            with self._lock:
                if gen == self._gen:
                    self._live.extend(batch)
                    del self._live[:-_LIVE_TAIL]
                    self._live_count += len(batch)

        sig, error = None, None
        try:
            with self._radio:
                sig = self._ctx.hal.rf_record(
                    freq_mhz, stop=lambda: stop_ev.is_set() or gen != self._gen,
                    on_pulses=on_pulses, max_s=_REC_MAX_S)
        except Exception as exc:  # noqa: BLE001 — shown on screen
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._recording = False
            self._rec_elapsed = time.monotonic() - self._rec_started
            if sig:
                self._recorded = from_signal(sig)
                self._rec_truncated = bool(sig.get("truncated"))
                self._set_actions([N_("Send"), N_("Save"), N_("New")])
            elif error:
                self._notice, self._notice_variant = tr("Radio error, OK retries: {error}").format(error=error), "error"
            else:
                self._notice = tr("Nothing heard. Hold the remote closer.")
                self._notice_variant = "warning"
        if sig and self._beep_enabled:
            self._ctx.hal.sound_notify()

    # --- freq analyzer -------------------------------------------------------

    def _enter_spectrum(self) -> None:
        self._spec_running = False
        self._spec_error = None
        self._spec_values = [None] * _SPEC_N_POINTS
        self._spec_peak_idx = None
        self._update_spec_range()
        self._set_actions([N_("Zoom+"), N_("Zoom-")])
        self._goto(_SPECTRUM)

    def _update_spec_range(self) -> None:
        span = _SPEC_ZOOM_SPANS_MHZ[self._spec_zoom_idx]
        self._spec_lo = max(_FREQ_MIN_MHZ, self._freq_mhz - span)
        self._spec_hi = min(_FREQ_MAX_MHZ, self._freq_mhz + span)

    def _key_spectrum(self, key: str) -> str | None:
        if key == "OK":
            self._toggle_spectrum()
            return None
        if key == KEY1:                      # zoom in (ADR-0022 slot 1)
            self._spec_zoom_idx = min(len(_SPEC_ZOOM_SPANS_MHZ) - 1, self._spec_zoom_idx + 1)
            self._update_spec_range()
            return None
        if key == KEY2:                      # zoom out (ADR-0022 slot 2)
            self._spec_zoom_idx = max(0, self._spec_zoom_idx - 1)
            self._update_spec_range()
            return None
        if key == "BACK":
            self._stop_spectrum()
            self._set_actions([])
            self._goto(_HOME, 3)
            return None
        return None

    def _toggle_spectrum(self) -> None:
        if self._spec_running:
            self._stop_spectrum()
        else:
            self._start_spectrum()

    def _start_spectrum(self) -> None:
        gen = self._orphan()
        self._spec_running, self._spec_error = True, None
        threading.Thread(target=self._spectrum_worker, args=(gen,), daemon=True).start()

    def _stop_spectrum(self) -> None:
        self._orphan()
        self._spec_running = False

    def _spectrum_worker(self, gen: int) -> None:
        """Freq Analyzer: repeatedly sweep the zoomed band around the tuned
        frequency with rf_rssi_at (one radio call at a time, via
        self._radio — shared with Read/RAW), publishing a fresh snapshot
        each pass for render() to pick up. No rf_spectrum_scan exists on the
        HAL (see the module-level comment above _SPEC_N_POINTS); this mirrors
        tools/rf/rf_spectrum.py's own live-sweep loop."""
        while True:
            with self._lock:
                if gen != self._gen:
                    return
                span = _SPEC_ZOOM_SPANS_MHZ[self._spec_zoom_idx]
                center = self._freq_mhz
            lo = max(_FREQ_MIN_MHZ, center - span)
            hi = min(_FREQ_MAX_MHZ, center + span)
            step = (hi - lo) / (_SPEC_N_POINTS - 1) if _SPEC_N_POINTS > 1 else 0.0
            values: list[float | None] = [None] * _SPEC_N_POINTS
            peak_idx: int | None = None
            peak_val: float | None = None
            for i in range(_SPEC_N_POINTS):
                with self._lock:
                    if gen != self._gen:
                        return
                freq = lo + i * step
                try:
                    with self._radio:
                        rssi = self._ctx.hal.rf_rssi_at(freq)
                except Exception as exc:  # noqa: BLE001 — shown on screen
                    with self._lock:
                        if gen == self._gen:
                            self._spec_error = str(exc)[:50]
                            self._spec_running = False
                    return
                values[i] = rssi
                if peak_val is None or rssi > peak_val:
                    peak_val, peak_idx = rssi, i
                time.sleep(_SPEC_DWELL_S)
            with self._lock:
                if gen != self._gen:
                    return
                self._spec_values = values
                self._spec_peak_idx = peak_idx
                self._spec_lo, self._spec_hi = lo, hi

    def _key_browse(self, key: str) -> str | None:
        # Action slots (number keys 4–8) are handled here; everything else —
        # navigation, OK, BACK — goes to FileBrowserScreen (ADR-0022).
        if key in _SLOT_KEYS:
            actions = self._browse_actions()
            slot = _SLOT_KEYS.index(key)
            if slot < len(actions):
                actions[slot][1]()
            return None
        result = self._browse_screen.on_key(key)
        if result == "BACK":
            self._goto(_HOME, 2)
        return None

    def _browse_actions(self) -> list[tuple[str, Callable[[], None]]]:
        """Slot actions for the focused Saved entry, left to right.

        Download/Update lives at the Saved root; Delete only appears for the
        user's own files (downloaded database files are read-only).
        """
        actions: list[tuple[str, Callable[[], None]]] = []
        if self._browse_screen.cwd == self._lib.user_root:
            label = N_("Update") if self._lib.has_database() else N_("Get DB")
            actions.append((label, self._open_download))
        entry = self._browse_screen.focused_entry
        if entry is not None and not entry.is_dir and self._lib.is_user_file(entry.path):
            actions.append((N_("Delete"), self._browse_delete))
        return actions

    def _open_download(self) -> None:
        self._dl = {"state": "confirm", "stage": "", "done": 0, "total": None,
                    "files": 0, "error": None}
        self._goto(_DOWNLOAD)

    def _browse_delete(self) -> None:
        entry = self._browse_screen.focused_entry
        if entry is None or entry.is_dir:
            return
        if self._lib.is_user_file(entry.path):
            self._confirm_delete(entry.path)
        else:
            self._notice, self._notice_variant = tr("Downloaded files can't be deleted."), "error"

    def _open_file(self, path: Path) -> None:
        self._path = path
        try:
            self._file, self._file_error = load(path), None
        except SubFileError as exc:
            self._file, self._file_error = None, str(exc)
        labels: list[str] = []
        if self._file is not None:
            if _subsend.signal_for(self._file)[0] is not None:
                labels.append(N_("Send"))          # first = OK = primary action
            if self._decode_candidate(self._file) is not None:
                labels.append(N_("Decode"))
        if self._lib.is_user_file(path):
            labels += [N_("Rename"), N_("Delete")]
        self._set_actions(labels)
        self._sent_at = None
        self._goto(_FILE)

    def _key_file(self, key: str) -> str | None:
        if key == "BACK":
            self._orphan()
            self._sending = False
            if self._path is not None:
                self._browse_screen.open_path(self._path.parent)
            self._goto(_BROWSE)
            return None
        if self._sending or self._path is None:
            return None
        action = self._action_key(key)
        if action == "Send" and self._file is not None:
            self._start_send(self._file)
        elif action == "Decode":
            self._decode_file()
        elif action == "Rename":
            self._ask_name(None, self._path.stem, _FILE, rename=self._path,
                           on_saved=self._renamed)
        elif action == "Delete":
            self._confirm_delete(self._path)
        return None

    def _decode_candidate(self, sub: SubFile) -> dict | None:
        """A RAW file's decode result (Momentum's "Decode" on a saved RAW
        recording, absorbed into #216), or None if it isn't RAW or nothing
        in the registry recognizes it."""
        if not sub.is_raw or not sub.raw:
            return None
        return protocols.decode(" ".join(str(d) for d in sub.raw))

    def _decode_file(self) -> None:
        if self._file is None:
            return
        decoded = self._decode_candidate(self._file)
        if decoded is None:
            self._notice = tr("No known protocol matched this recording.")
            self._notice_variant = "warning"
            return
        protocol = protocols.canonical_name(str(decoded["protocol"]))
        key = decoded.get("key")
        if key is None:
            # A rolling-code match (tools/rf/protocols.py's _RollingProtocol,
            # issue #260's work and earlier): its serial/counter don't fit
            # the flat Key-file "Key" field the way a static code's single
            # value does. Saving it as a Key file anyway would write an
            # all-zero key (SubFile.key defaults to 0) -- an unsendable file
            # that also destroys the only copy of the actual capture. Surface
            # the recognition to the user instead and leave the RAW file
            # untouched, so it's still re-sendable exactly as captured.
            serial = decoded.get("serial", 0)
            counter = decoded.get("counter", 0)
            self._notice = tr("Recognized: {protocol} (serial={serial:X} counter={counter})").format(protocol=protocol, serial=serial, counter=counter)
            self._notice_variant = "success"
            return
        sub = SubFile(frequency=self._file.frequency, preset=self._file.preset,
                      protocol=protocol, bits=decoded.get("bit_len"), key=key,
                      te=decoded.get("te"))
        self._ask_name(sub, suggest_name(sub), _FILE)

    def _renamed(self, path: Path) -> None:
        self._path = path

    def _confirm_delete(self, path: Path) -> None:
        self._modal = Modal(tr("Delete file?"), clip(path.stem, 24),
                            on_result=partial(self._do_delete, path=path))

    def _do_delete(self, yes: bool, *, path: Path) -> None:
        if not yes:
            return
        self._lib.delete(path)
        self._browse_screen.open_path(path.parent)
        self._goto(_BROWSE)

    # --- saved: database download -------------------------------------------

    def _key_download(self, key: str) -> str | None:
        state = self._dl["state"]
        if key == "BACK":
            self._orphan()
            if state == "running":
                self._dl["state"] = "confirm"
                return None
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        elif key == "OK" and state in ("confirm", "error"):
            gen = self._orphan()
            self._dl = {"state": "running", "stage": "list", "done": 0, "total": None,
                        "files": 0, "error": None}
            threading.Thread(target=self._download_worker, args=(gen,), daemon=True).start()
        elif key == "OK" and state == "done":
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        return None

    def _download_worker(self, gen: int) -> None:
        def progress(stage: str, done: int, total: int | None) -> None:
            with self._lock:
                if gen == self._gen:
                    self._dl.update(stage=stage, done=done, total=total)

        try:
            count = _subdb.download_database(
                self._lib.db_dir, progress, should_stop=lambda: gen != self._gen)
            result: dict[str, Any] = {"state": "done", "files": count}
        except _subdb.Cancelled:
            return
        except _subdb.DownloadError as exc:
            result = {"state": "error", "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 — never leave the screen stuck on "running"
            result = {"state": "error", "error": str(exc) or type(exc).__name__}
        with self._lock:
            if gen == self._gen:
                self._dl.update(result)

    # --- naming (save / rename) -------------------------------------------

    def _ask_name(self, sub: SubFile | None, initial: str, back_to: str, *,
                  rename: Path | None = None,
                  on_saved: Callable[[Path], None] | None = None) -> None:
        self._pending, self._rename, self._after_name = sub, rename, back_to
        self._on_saved, self._name_prev_sel = on_saved, self._sel
        self._editor = StringEditor(initial)
        self._goto(_NAME)

    def _key_name(self, key: str) -> str | None:
        result = self._editor.on_key(key)
        if result is True:
            name = clean_name(self._editor.value)
            if name:
                self._commit_name(name, overwrite=False)
        elif result is False:
            self._goto(self._after_name, self._name_prev_sel)
        return None

    def _commit_name(self, name: str, *, overwrite: bool) -> None:
        try:
            if self._rename is not None:
                path = self._lib.rename(self._rename, name)
            elif self._pending is not None:
                path = self._lib.save(self._pending, name, overwrite=overwrite)
            else:
                return
        except FileExistsError:
            if self._rename is not None:
                self._notice, self._notice_variant = tr("A file with that name exists."), "warning"
            else:
                self._modal = Modal(tr("Replace file?"), clip(name, 24),
                                    on_result=partial(self._replace_answer, name=name))
            return
        except (OSError, ValueError) as exc:
            self._notice, self._notice_variant = tr("Could not save: {error}").format(error=exc), "error"
            return
        renamed = self._rename is not None
        self._goto(self._after_name, self._name_prev_sel)
        if self._on_saved is not None:
            self._on_saved(path)
        self._notice = (tr("Renamed to {name}") if renamed else tr("Saved as {name}")).format(name=path.stem)
        self._notice_variant = "success"

    def _replace_answer(self, yes: bool, *, name: str) -> None:
        if yes:
            self._commit_name(name, overwrite=True)

    # --- sending (shared by every screen) ---------------------------------

    def _start_send(self, sub: SubFile, resume_listen: bool = False) -> None:
        if self._sending:
            return
        signal, reason = _subsend.signal_for(sub)
        if signal is None:
            self._notice, self._notice_variant = reason, "warning"
            return
        gen = self._orphan()                 # pauses a running listen loop (one radio)
        self._listening = False
        self._sending, self._sent_at, self._notice = True, None, None
        threading.Thread(target=self._send_worker,
                         args=(gen, signal, sub.freq_mhz, resume_listen), daemon=True).start()

    def _send_worker(self, gen: int, signal: dict, freq_mhz: float, resume_listen: bool) -> None:
        error = None
        try:
            with self._radio:
                self._ctx.hal.rf_transmit(signal, freq_mhz)
        except Exception as exc:  # noqa: BLE001 — shown on screen
            error = str(exc) or type(exc).__name__
        with self._lock:
            if gen != self._gen:
                return
            self._sending = False
            if error:
                self._notice, self._notice_variant = tr("Send failed, try again: {error}").format(error=error), "error"
            else:
                self._sent_at = time.monotonic()
            if resume_listen:
                self._listening = True
        if resume_listen:
            self._listen_loop(gen)

    def _listen_loop(self, gen: int) -> None:
        """Read: keep calling rf_receive and fold every hit into the history."""
        while True:
            with self._lock:
                if gen != self._gen:
                    return
            try:
                with self._radio:
                    if gen != self._gen:
                        return
                    sig = self._ctx.hal.rf_receive(self._freq_mhz, timeout_s=_LISTEN_SLICE_S)
            except Exception as exc:  # noqa: BLE001 — shown on screen
                with self._lock:
                    if gen == self._gen:
                        self._listening = False
                        self._notice = tr("Radio error, OK retries: {error}").format(error=str(exc) or type(exc).__name__)
                        self._notice_variant = "error"
                return
            if sig:
                decoded = try_decode(sig)
                if decoded.get("protocol") == "RAW" and decoded.get("bit_len", 0) < _RAW_MIN_PULSES:
                    continue   # unmatched, short — a noise burst, not a remote (see _RAW_MIN_PULSES)
                with self._lock:
                    if gen == self._gen:
                        self._history.add(decoded, time.monotonic())
                        if self._hopping:
                            # Hold this frequency for a while after a catch —
                            # ported from protopirate_txrx.c's key_found ->
                            # ProtoPirateHopperStatePause (50 ticks @ ~100ms
                            # each ≈ 5s), so repeated remote presses land here.
                            self._hop_pause_until = time.monotonic() + _HOP_PAUSE_S
                if self._beep_enabled:
                    self._ctx.hal.sound_notify()
                time.sleep(_LISTEN_PACE_S)
            elif self._hopping:
                with self._lock:
                    if gen == self._gen and time.monotonic() >= self._hop_pause_until:
                        self._advance_hop_frequency()

    def _sent_recently(self) -> bool:
        return self._sent_at is not None and time.monotonic() - self._sent_at < _SENT_FLASH_S

    # ------------------------------------------------------------------ #
    # Render                                                              #
    # ------------------------------------------------------------------ #

    def render(self, c, img, theme=None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("SUB-GHZ"), title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        # ADR-0023: self._action_labels is already set for this frame by the
        # time render() dispatches, matching _action_footer's own condition.
        footer_reserve = ACTION_BAR_H + 1 if self._action_labels else HINT_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - footer_reserve - top)
        {
            _HOME: self._render_home, _NAME: self._render_name,
            _BROWSE: self._render_browse, _FILE: self._render_file,
            _DOWNLOAD: self._render_download,
            _RAW: self._render_raw, _READ: self._render_read, _DETAIL: self._render_detail,
            _SPECTRUM: self._render_spectrum,
        }[self._screen](c, img, t, body)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def _hints(self, c, img, t, hints) -> None:
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def _action_footer(self, c, img, t) -> None:
        """Positional footer for the current actions (keys 4–8), or ESC alone."""
        if self._action_labels:
            render_action_bar(c, img, [tr(lbl) for lbl in self._action_labels], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)
        else:
            self._hints(c, img, t, [("ESC", tr("Back"))])

    def _badge(self, c, img, t, label: str, *, y: int, height: int = 14) -> int:
        """Draw the right-aligned frequency/filename badge in the content
        area and return its pixel width, so the caller can narrow whatever
        else shares that row instead of overlapping it.

        Not drawn in the header: AppShell paints the global status bar over
        y < theme.status_bar_h *after* the tool renders (pixie/app_shell.py),
        so a badge inside draw_tool_header's own HEADER_H strip is clipped
        to a sliver. ``y``/``height`` place it on the caller's own first
        content row instead.
        """
        bw = int(_default_font(t.font_size_xs).getlength(label)) + 8
        draw_badge(img, (img.width - bw - 4, y, img.width - 4, y + height), label,
                   draw=c, variant="cyan")
        return bw

    def _render_list(self, c, t, body, rows: list[tuple[str, str]], sel: int) -> None:
        x, y, w, h = body
        font, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        visible = max(1, h // (ROW_H + 2))
        start = max(0, min(sel - visible // 2, len(rows) - visible))
        if len(rows) > visible:
            draw_scrollbar(c, x=x + w - 2, y_top=y, height=visible * (ROW_H + 2) - 2,
                           total=len(rows), visible=visible, offset=start,
                           accent=t.accent, track=t.muted)
            w -= _SCROLL_W
        for i, (label, tag) in enumerate(rows[start:start + visible]):
            ry = y + i * (ROW_H + 2)
            active = start + i == sel
            if active:
                c.rectangle([(x, ry), (x + w - 1, ry + ROW_H)], outline=t.accent)
            tag_w = int(xs.getlength(tag)) + 8 if tag else 0
            c.text((x + 4, ry + 2), fit(font, label, w - 8 - tag_w), font=font,
                   fill=t.accent if active else t.fg)
            if tag:
                c.text((x + w - 4 - int(xs.getlength(tag)), ry + 3), tag, font=xs, fill=t.muted)

    def _notice_bar(self, c, img, t, body) -> None:
        x, y, w, h = body
        if self._notice:
            font = _default_font(t.font_size_sm)
            draw_alert(img, (x, y + h - 18, x + w, y + h), fit(font, self._notice, w - 8),
                       draw=c, variant=self._notice_variant)

    def _send_status(self, c, img, t, x: int, y: int, w: int, idle: str) -> None:
        box = (x, y, x + w, y + 18)
        if self._notice and not self._sending:
            return                       # the notice bar owns this line
        if self._sending:
            draw_alert(img, (x, y, x + w - 22, y + 18), tr("Sending..."), draw=c, variant="warning")
            RadarPulse(anim_phase(0.9), color=WARNING, bg=t.bg).render(
                c, img, (x + w - 18, y, 18, 18))
        elif self._sent_recently():
            draw_alert(img, box, tr("Sent! Check your receiver."), draw=c, variant="success")
        else:
            xs = _default_font(t.font_size_xs)
            c.text((x, y + 3), fit(xs, idle, w), font=xs, fill=t.muted)

    def _render_tune(self, c, img, t, x: int, y: int, w: int, prompt: str) -> None:
        """FreqDial + plain-language band note + what to do next (Read and Read RAW)."""
        FreqDial(self._freq_mhz, 20.0, list(ISM_FREQUENCIES_MHZ)).render(c, img, (x, y, w, 46))
        xs = _default_font(t.font_size_xs)
        note = describe_frequency(self._freq_mhz)
        c.text((x + (w - int(xs.getlength(note))) // 2, y + 48), note, font=xs, fill=t.muted)
        if not self._notice:                 # a notice takes this slot (see _notice_bar)
            draw_alert(img, (x, y + 64, x + w, y + 82), prompt, draw=c, variant="info")

    # --- home --------------------------------------------------------------

    def _render_home(self, c, img, t, body) -> None:
        x, y, w, h = body
        radio_ok = self._has_radio is not False
        for i, item in enumerate(self._home_items):
            item.badge = tr("no radio") if (not radio_ok and i in (0, 1, 3)) else None
        self._home_menu.select(self._sel)
        # same vertical rhythm as every other screen in this tool: reserve
        # HEADER_H (not ListMenuScreen's own default status_bar_h) below the
        # (dead, painted-over-by-the-shell) header this tool draws in render().
        self._home_menu.render(c, img, replace(t, status_bar_h=HEADER_H))
        if not radio_ok:
            xs = _default_font(t.font_size_xs)
            draw_alert(img, (x, y + h - 32, x + w, y + h - 14), tr("Sub-GHz radio not found."),
                       draw=c, variant="error")
            c.text((x, y + h - 11), fit(xs, tr("Attach the CC1101 Cap; see RF Settings."), w),
                   font=xs, fill=t.muted)

    # --- saved -------------------------------------------------------------

    def _render_browse(self, c, img, t, body) -> None:
        # same vertical rhythm as every other screen in this tool: reserve HEADER_H
        # (not FileBrowserScreen's own default status_bar_h) below the (dead,
        # painted-over-by-the-shell) header this tool draws in render().
        labels = [tr(label) for label, _ in self._browse_actions()]
        self._browse_screen.render(c, img, replace(t, status_bar_h=HEADER_H),
                                   hints=[("OK", tr("Open")), ("ESC", tr("Back"))],
                                   actions=labels or None)
        self._notice_bar(c, img, t, body)

    def _render_download(self, c, img, t, body) -> None:
        x, y, w, h = body
        d = self._dl
        small = _default_font(t.font_size_xs)
        step = {"confirm": 0, "error": 0, "done": 2}.get(
            d["state"], 1 if d["stage"] == "download" else 0)
        StepTracker([tr(s) for s in _DL_STEPS], step).render(c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        if d["state"] == "confirm":
            draw_alert(img, (x, y, x + w, y + 18), tr("Needs Wi-Fi. ~150 MB, many files."),
                       draw=c, variant="info")
            c.text((x, y + 26), tr("Gets thousands of community Sub-GHz"), font=small, fill=t.fg)
            c.text((x, y + 38), tr("signals (UberGuidoZ/Flipper, GPL-3.0)"), font=small, fill=t.muted)
            c.text((x, y + 50), tr("into ~/.flint/subghz/Community Database."), font=small, fill=t.muted)
            c.text((x, y + 62), tr("Unsendable files are marked later."), font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Download")), ("ESC", tr("Cancel"))])
        elif d["state"] == "running":
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg, outward=False).render(
                c, img, (x, y, 56, 56))
            tx = x + 68
            listing = d["stage"] == "list"
            c.text((tx, y + 2), tr("Listing files...") if listing else tr("Downloading..."),
                   font=_default_font(t.font_size_md), fill=WARNING)
            total = d["total"]
            if not listing:
                c.text((tx, y + 22), tr("{done} of {total} files").format(done=d['done'], total=total) if total
                       else tr("{done} files").format(done=d['done']), font=small, fill=t.fg)
            frac = (d["done"] / total) if (total and not listing) else anim_phase(1.6)
            ProgressBar(frac, color=t.accent).render(c, img, (tx, y + 40, w - 68, 8))
            self._hints(c, img, t, [("ESC", tr("Cancel"))])
        elif d["state"] == "done":
            draw_alert(img, (x, y, x + w, y + 18), tr("Done! {n} files saved.").format(n=d["files"]),
                       draw=c, variant="success")
            c.text((x, y + 26), tr("Open Saved > Community Database and"), font=small, fill=t.fg)
            c.text((x, y + 38), tr("pick a category. Unsupported files are marked."),
                   font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Browse")), ("ESC", tr("Back"))])
        else:
            draw_alert(img, (x, y, x + w, y + 18), clip(str(d["error"]), 40),
                       draw=c, variant="error")
            tips = (tr("Check the Wi-Fi connection (the device"),
                    tr("must reach github.com), then press OK."))
            for i, line in enumerate(tips):
                c.text((x, y + 26 + i * 12), line, font=small, fill=t.muted)
            self._hints(c, img, t, [("OK", tr("Retry")), ("ESC", tr("Back"))])

    def _render_file(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        # Name on its own first row, text rows next, waveform last.
        c.text((x, y + 1), fit(sm, self._path.stem if self._path else "", w), font=sm, fill=t.accent)
        if self._file is None:
            draw_alert(img, (x, y + 18, x + w, y + 36), tr("Can't read this file."), draw=c, variant="error")
            c.text((x, y + 44), fit(xs, self._file_error or "", w), font=xs, fill=t.fg)
            c.text((x, y + 56), tr("Is it a Flipper Sub-GHz .sub file?"), font=xs, fill=t.muted)
        else:
            sub = self._file
            signal, reason = _subsend.signal_for(sub)
            preview = durations_of(signal) if signal is not None else sub.raw
            kind = tr("RAW recording") if sub.is_raw else f"{sub.protocol} · {sub.bits} bit"
            c.text((x, y + 17), fit(sm, f"{sub.freq_mhz:.2f} MHz · {kind}", w), font=sm, fill=t.fg)
            c.text((x, y + 32), fit(xs, describe_frequency(sub.freq_mhz), w), font=xs, fill=t.muted)
            # Status sits where the on-screen action row used to be: the
            # actions now live on the positional footer (ADR-0022).
            if reason:
                draw_alert(img, (x, y + 44, x + w, y + 62), fit(sm, reason, w - 8),
                           draw=c, variant="warning")
            else:
                self._send_status(c, img, t, x, y + 44, w, tr("OK sends it. Stand near the receiver."))
            if preview:
                PulseTrain(preview, color=t.accent).render(c, img, (x, y + 66, w, 30))
            else:
                c.text((x, y + 72), fit(xs, tr("No waveform for this protocol yet."), w),
                       font=xs, fill=t.muted)
        self._notice_bar(c, img, t, body)
        self._action_footer(c, img, t)

    # --- read raw ----------------------------------------------------------

    def _render_raw(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        bw = self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz", y=y + (_STEPS_H - 14) // 2)
        step = 1 if self._recording else (2 if self._recorded is not None else 0)
        StepTracker([tr(s) for s in _RAW_STEPS], step).render(c, img, (x, y, w - bw - 6, _STEPS_H))
        y, h = y + _STEPS_H, h - _STEPS_H
        if self._recording:
            elapsed = time.monotonic() - self._rec_started
            if anim_phase(1.0) < 0.5:                    # blinking REC dot
                c.ellipse([(x, y + 3), (x + 9, y + 12)], fill=WARNING)
            c.text((x + 14, y + 1), tr("REC {elapsed:4.1f}s").format(elapsed=elapsed), font=sm, fill=WARNING)
            count = tr("{n:,} pulses").format(n=self._live_count)
            c.text((x + w - int(xs.getlength(count)), y + 3), count, font=xs, fill=t.muted)
            PulseTrain(list(self._live), color=t.accent).render(c, img, (x, y + 18, w, 30))
            ProgressBar(min(1.0, elapsed / _REC_MAX_S), color=WARNING).render(
                c, img, (x, y + 52, w, 6))
            c.text((x, y + 62), tr("Press your remote a few times,"), font=xs, fill=t.fg)
            c.text((x, y + 74), tr("then OK to stop."), font=xs, fill=t.muted)
            hints = [("OK", tr("Stop")), ("ESC", tr("Discard"))]
        elif self._recorded is not None:
            rec = self._recorded
            PulseTrain(rec.raw, color=t.accent).render(c, img, (x, y, w, 24))
            c.text((x, y + 27), fit(sm, tr("{secs:.1f} s · {n:,} pulses").format(secs=self._rec_elapsed, n=len(rec.raw)), w),
                   font=sm, fill=t.fg)
            if self._rec_saved:
                idle = tr("Saved.")
            elif self._rec_truncated:
                idle = tr("Limit reached. Send it, or save it.")
            else:
                idle = tr("Send it now, or save it for later.")
            self._send_status(c, img, t, x, y + 53, w, idle)
            hints = None                  # action bar (Send / Save / New)
        else:
            self._render_tune(c, img, t, x, y, w, tr("OK records. Press the remote a few times."))
            hints = [("OK", tr("Record")), ("ESC", tr("Back"))]
        self._notice_bar(c, img, t, (x, y, w, h))
        if hints is None:
            self._action_footer(c, img, t)
        else:
            self._hints(c, img, t, hints)

    # --- read --------------------------------------------------------------

    def _render_read(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        bw = self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz", y=y + (_STEPS_H - 14) // 2)
        StepTracker([tr(s) for s in _READ_STEPS], 1 if self._listening else 0).render(c, img, (x, y, w - bw - 6, _STEPS_H))
        y, h = y + _STEPS_H, h - _STEPS_H
        if not self._listening:
            self._render_tune(c, img, t, x, y, w, tr("Press OK, then press your remote."))
            self._notice_bar(c, img, t, (x, y, w, h))
            self._hints(c, img, t, [("OK", tr("Listen")), ("ESC", tr("Back"))])
            return
        if self._paused:
            c.ellipse([(x + 5, y + 5), (x + 15, y + 15)], outline=t.muted)
            c.text((x + 26, y + 3), tr("Paused on {freq:.2f} MHz").format(freq=self._freq_mhz), font=sm, fill=t.muted)
        else:
            RadarPulse(anim_phase(), color=t.accent, bg=t.bg).render(c, img, (x, y, 20, 20))
            label = (tr("Hopping · {freq:.2f} MHz") if self._hopping
                      else tr("Listening on {freq:.2f} MHz")).format(freq=self._freq_mhz)
            c.text((x + 26, y + 3), label, font=sm, fill=WARNING)
        now = time.monotonic()
        rows = [(entry_label(e), entry_tag(e, now)) for e in self._history.entries]
        list_h = h - 24 - (18 if self._notice else 0)
        if rows:
            self._render_list(c, t, (x, y + 24, w, list_h), rows, self._sel)
        else:
            draw_alert(img, (x, y + 26, x + w, y + 44), tr("Press buttons on your remote."),
                       draw=c, variant="info")
            c.text((x, y + 50), tr("Each signal it hears shows up here."), font=xs, fill=t.muted)
        self._notice_bar(c, img, t, (x, y, w, h))
        self._action_footer(c, img, t)

    def _render_detail(self, c, img, t, body) -> None:
        x, y, w, h = body
        sm, xs = _default_font(t.font_size_sm), _default_font(t.font_size_xs)
        bw = self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz", y=y + (_STEPS_H - 14) // 2)
        StepTracker([tr(s) for s in _READ_STEPS], 2).render(c, img, (x, y, w - bw - 6, _STEPS_H))
        y, h = y + _STEPS_H, h - _STEPS_H
        e = self._detail
        if e is not None:
            sig = e.signal
            PulseTrain(durations_of(sig), color=t.accent).render(c, img, (x, y, w, 18))
            c.text((x, y + 20), fit(sm, protocol_label(sig), w), font=sm, fill=t.fg)
            more = tr("  heard x{n}").format(n=e.count) if e.count > 1 else ""
            c.text((x, y + 34), fit(xs, signal_detail(sig) + more, w), font=xs, fill=t.muted)
            idle = tr("Saved.") if e.saved else tr("Send it, or save it for later.")
            self._send_status(c, img, t, x, y + 52, w, idle)
        self._notice_bar(c, img, t, (x, y, w, h))
        self._action_footer(c, img, t)

    # --- freq analyzer -------------------------------------------------------

    def _render_spectrum(self, c, img, t, body) -> None:
        x, y, w, h = body
        xs = _default_font(t.font_size_xs)
        bw = self._badge(c, img, t, f"{self._freq_mhz:.2f} MHz", y=y + 2)
        if self._spec_error:
            draw_alert(img, (x, y + 4, x + w - bw - 6, y + 22),
                       tr("Error: {error}").format(error=self._spec_error[:28]), draw=c, variant="error")
            self._action_footer(c, img, t)
            return
        info_h = 28     # two text rows + a little breathing room
        bars_h = h - info_h - 2
        n = len(self._spec_values)
        SpectrumBars(
            values=list(self._spec_values),
            peak_idx=self._spec_peak_idx,
            x_labels=[(0, f"{self._spec_lo:.1f}"), (n - 1, f"{self._spec_hi:.1f}")],
        ).render(c, img, (x, y, w, bars_h))
        info_y = y + bars_h + 2
        if self._spec_running:
            RadarPulse(anim_phase(0.8), color=t.accent, bg=t.bg, outward=True).render(
                c, img, (x, info_y - 2, 18, 18))
            c.text((x + 22, info_y), tr("Sweeping..."), font=xs, fill=t.accent)
        else:
            c.text((x, info_y), tr("Stopped. Press OK to sweep."), font=xs, fill=t.muted)
        if self._spec_peak_idx is not None and self._spec_values[self._spec_peak_idx] is not None:
            span = self._spec_hi - self._spec_lo
            step = span / max(1, n - 1)
            peak_freq = self._spec_lo + self._spec_peak_idx * step
            peak_rssi = self._spec_values[self._spec_peak_idx]
            c.text((x, info_y + 13), tr("Peak {freq:.3f} MHz  {rssi:.0f} dBm").format(freq=peak_freq, rssi=peak_rssi),
                   font=xs, fill=t.fg)
        self._action_footer(c, img, t)

    # --- naming ------------------------------------------------------------

    def _render_name(self, c, img, t, body) -> None:
        x, y, w, h = body
        xs = _default_font(t.font_size_xs)
        title = tr("Rename file") if self._rename is not None else tr("Save signal")
        c.text((x, y + 2), title, font=_default_font(t.font_size_sm), fill=t.fg)
        c.rectangle([(x, y + 22), (x + w - 1, y + 44)], outline=t.accent)
        c.text((x + 6, y + 27), fit(_default_font(t.font_size_md), self._editor.display, w - 12),
               font=_default_font(t.font_size_md), fill=t.fg)
        c.text((x, y + 52), tr("Type a name, or UP/DOWN to pick letters."), font=xs, fill=t.muted)
        c.text((x, y + 64), tr("Kept in ~/.flint/subghz as a Flipper .sub."), font=xs, fill=t.muted)
        self._notice_bar(c, img, t, body)
        self._hints(c, img, t, [("OK", tr("Save")), ("ESC", tr("Cancel"))])
