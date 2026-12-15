from __future__ import annotations
import errno
import queue
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable


from flint.core.i18n import N_, ntr, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    ERROR,
    SUCCESS,
    WARNING,
)
from tools.ir._visuals import anim_phase, clip, durations_of
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_action_bar, render_key_hints
from flint.ui.primitives import draw_alert, draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.keys import KEY1
from pixie.screens.param_screen import ParamDef
from pixie.widgets import (
    ProgressBar, PulseTrain, RadarPulse, SelectField, StatCard, StatsGrid, StepTracker, ROW_H,
)
from tools.ir._parser import parse_ir_file

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 4
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height
_STEPS = [N_("Pick"), N_("Blast"), N_("Done")]
_STEPS_H = 30
_GAP_S = 0.205  # 205 ms inter-code gap
_MAX_CONSECUTIVE_FAILURES = 3   # abort the run when the device keeps failing
_SENT_FLASH_S = 1.2             # how long a manual send while paused shows "Sent!"

_DATA_DIR = Path(__file__).parent / "data"
_REGION_FILE = _DATA_DIR / "tvbgone.ir"
_BRANDS_FILE = _DATA_DIR / "tvbgone_brands.ir"

_REGIONS = ("ALL", "NA", "EU")
_REGION_LABELS = {
    "ALL": N_("NA + EU"),
    "NA": N_("North America / Asia"),
    "EU": N_("Europe / Middle East"),
}
_FOCUS_REGION = 0
_FOCUS_BRAND = 1

# ---------------------------------------------------------------------------
# Brand index builder
# ---------------------------------------------------------------------------

_BRAND_SLUG_RE = re.compile(r"^(.+)_(\d{3})$")


def _build_brand_index(codes: list[dict]) -> dict[str, list[dict]]:
    index: dict[str, list[dict]] = {}
    for code in codes:
        m = _BRAND_SLUG_RE.match(code.get("name", ""))
        brand = m.group(1) if m else "unknown"
        index.setdefault(brand, []).append(code)
    return index


def _brand_display(slug: str) -> str:
    return slug.replace("_", " ")


# ---------------------------------------------------------------------------
# Data loading (once at module level)
# ---------------------------------------------------------------------------

def _dedupe(codes: list[dict]) -> list[dict]:
    """Drop exact duplicates (same carrier + waveform), keeping first occurrence order."""
    seen: set[tuple[int, bytes]] = set()
    out: list[dict] = []
    for code in codes:
        key = (code["freq"], code["data"])
        if key not in seen:
            seen.add(key)
            out.append(code)
    return out


_region_codes: list[dict] = parse_ir_file(_REGION_FILE)
_brand_codes: list[dict] = parse_ir_file(_BRANDS_FILE)
_brand_index: dict[str, list[dict]] = _build_brand_index(_brand_codes)
_brand_list: list[str] = sorted(_brand_index.keys(), key=str.lower)

_REGION_COUNTS = {
    "ALL": len(_dedupe(_region_codes)),
    "NA": sum(1 for c in _region_codes if c["name"].startswith("NA_")),
    "EU": sum(1 for c in _region_codes if c["name"].startswith("EU_")),
}


def _codes_for_region(region: str) -> list[dict]:
    if region == "NA":
        return [c for c in _region_codes if c["name"].startswith("NA_")]
    if region == "EU":
        return [c for c in _region_codes if c["name"].startswith("EU_")]
    return _dedupe(_region_codes)   # NA + EU share a few identical codes: send each waveform once


def _codes_for_brand(brand_slug: str) -> list[dict]:
    return _dedupe(_brand_index.get(brand_slug, []))


def _describe_error(exc: BaseException) -> str:
    """Short, actionable text for an IR send failure (keeps errno name and path)."""
    if isinstance(exc, OSError) and exc.errno:
        name = errno.errorcode.get(exc.errno, str(exc.errno))
        text = f"{name}: {exc.strerror or 'error'}"
        if exc.filename:
            text += f" ({exc.filename})"
        return text
    return str(exc) or type(exc).__name__


def _is_fatal(exc: BaseException) -> bool:
    """Device-level failures that no later code can recover from."""
    return isinstance(exc, (FileNotFoundError, PermissionError))


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------

@flint_tool
class TvBGoneTool:
    id = "tvbgone"
    name = N_("TV-B-Gone")
    category = N_("IR")
    icon = ""
    help_text = N_("""\
Sends IR power-off codes for hundreds of TV models.
Aim the device's IR window at the TV (within a few
metres) and press OK. The TV switches off when it
hears the code made for its brand.

# Controls
OK         Start; pause while sending; send the
           focused code while paused
4          Resume the automatic blast (while paused)
◄ ►        Change selection; fine-tune the focused
           code one at a time while paused
ESC        Cancel a running blast / leave the result screen; exit when idle
▲▼         Switch focus (Region / Brand), when idle

# Notes
The focused row decides what is sent:
Region = every code of the region,
Brand = only that brand's codes.
A code that fails to send is skipped and
counted; the run stops only if the device
keeps failing.
Pausing lets you step through the list with
◄ ► and fire OK on just one code at a time —
useful for zeroing in on the right one once
you've seen the TV react.
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="region", label=tr("Region"), type="enum", default="ALL", choices=list(_REGIONS)),
        ParamDef(key="brand", label=tr("Brand"), type="enum", default="", choices=[""] + _brand_list),
    ]

    def __init__(self) -> None:
        self._region_sel = SelectField(tr("Region"), list(_REGIONS), _REGIONS[0])
        self._brand_sel = SelectField(tr("Brand"), _brand_list, _brand_list[0] if _brand_list else "")
        self._focus = FocusRing(2, _FOCUS_REGION)
        # Run state. Everything below is guarded by _lock: the UI thread and the
        # worker thread both touch it. _run_id identifies the current run — a
        # worker whose id no longer matches has been cancelled/superseded and
        # must stop touching state (this is what prevents a cancelled run from
        # resuming when a new one starts).
        self._lock = threading.RLock()
        self._run_id: int = 0
        self._state: str = "idle"        # idle | running | paused | done | error
        self._index: int = 0
        self._total: int = 0
        self._sent: int = 0
        self._failed: int = 0
        self._cur_name: str = ""
        self._cur_data: bytes = b""
        self._error: str | None = None
        self._ctx: Any = None
        # Pause → fine-tune: _codes is the running list (so a manual send can
        # look up any entry by index); _focus_index is the browse cursor a
        # paused user moves with LEFT/RIGHT, independent of _index (the
        # auto-blast cursor) until KEY1 commits it.
        self._codes: list[dict] = []
        self._focus_index: int = 0
        self._manual_sending: bool = False
        self._manual_sent_at: float | None = None

    # --- run control ---

    def _cancel_run(self) -> None:
        """Invalidate the current run; its worker exits at the next checkpoint."""
        with self._lock:
            self._run_id += 1
            self._state = "idle"

    def _begin_run(
        self,
        ctx: Any,
        codes: list[dict],
        events: "queue.Queue[dict] | None" = None,
    ) -> threading.Thread:
        with self._lock:
            self._run_id += 1
            run_id = self._run_id
            self._codes = codes
            self._total = len(codes)
            self._index = 0
            self._focus_index = 0
            self._sent = 0
            self._failed = 0
            self._cur_name = ""
            self._cur_data = b""
            self._error = None
            self._state = "running"
        thread = threading.Thread(
            target=self._worker, args=(run_id, ctx, codes, events), daemon=True
        )
        thread.start()
        return thread

    def _selected_codes(self) -> list[dict]:
        if self._focus.index == _FOCUS_BRAND:
            return _codes_for_brand(self._brand_slug)
        return _codes_for_region(self._region_sel.value)

    def _start(self) -> None:
        codes = self._selected_codes()
        if not codes:
            with self._lock:
                self._error = N_("No codes for selection")
                self._state = "error"
            return
        if self._ctx is None:
            with self._lock:
                self._error = N_("Tool not initialised")
                self._state = "error"
            return
        self._begin_run(self._ctx, codes)

    def _sleep(self, run_id: int, seconds: float) -> bool:
        """Interruptible sleep. Returns False if the run was cancelled meanwhile."""
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self._run_id != run_id:
                return False
            time.sleep(min(0.02, max(0.0, deadline - time.monotonic())))
        return self._run_id == run_id

    def _transmit(self, ctx: Any, code: dict, run_id: int) -> bool:
        """Send one code. Returns False if the run was cancelled mid-code.

        Raw captures with a gap beyond the uint16 pattern format carry ``parts``:
        each part is sent separately and the exact gap is waited out in between.
        """
        freq = code["freq"]
        duty = code.get("duty")
        for data, gap_us in code.get("parts") or [(code["data"], 0)]:
            ctx.hal.ir_send(data, freq, duty)
            if gap_us and not self._sleep(run_id, gap_us / 1_000_000):
                return False
        return True

    def _worker(
        self,
        run_id: int,
        ctx: Any,
        codes: list[dict],
        events: "queue.Queue[dict] | None",
    ) -> None:
        consecutive = 0
        while True:
            # Read the resume cursor fresh each pass (not a `for` loop's own
            # counter): a KEY1 "Resume" while paused can move it forward or
            # back, and the worker must pick up from wherever it now points.
            with self._lock:
                if self._run_id != run_id:
                    return
                if self._state == "paused":
                    i = None
                else:
                    i = self._index
            if i is None:
                time.sleep(0.05)
                continue
            if i >= len(codes):
                break
            code = codes[i]

            with self._lock:
                if self._run_id != run_id:
                    return
                self._cur_name = code["name"]
                self._cur_data = code["data"]

            error: str | None = None
            fatal = False
            try:
                if not self._transmit(ctx, code, run_id):
                    return                  # cancelled while waiting out a long gap
            except Exception as exc:   # noqa: BLE001 — surfaced to the UI, never swallowed
                error = _describe_error(exc)
                fatal = _is_fatal(exc)

            with self._lock:
                if self._run_id != run_id:
                    return
                if error is None:
                    self._sent += 1
                    consecutive = 0
                else:
                    self._failed += 1
                    self._error = error
                    consecutive += 1
                self._index = i + 1
            if events is not None:
                events.put({"i": i, "name": code["name"], "ok": error is None, "error": error})

            if error is not None and (fatal or consecutive >= _MAX_CONSECUTIVE_FAILURES):
                with self._lock:
                    if self._run_id == run_id:
                        self._state = "error"
                return

            if not self._sleep(run_id, _GAP_S):
                return

        with self._lock:
            if self._run_id != run_id:
                return
            if self._sent == 0:
                self._state = "error"       # nothing went out at all
            else:
                self._state = "done"
                if self._failed == 0:
                    self._error = None

    # --- pause → fine-tune: browse + manual single send ---

    def _move_focus(self, key: str) -> None:
        with self._lock:
            if key == "LEFT":
                self._focus_index = max(0, self._focus_index - 1)
            else:
                self._focus_index = min(max(0, self._total - 1), self._focus_index + 1)

    def _resume_from_focus(self) -> None:
        with self._lock:
            self._index = self._focus_index
            self._state = "running"

    def _send_focused(self, ctx: Any) -> None:
        with self._lock:
            if self._manual_sending or not self._codes or self._focus_index >= len(self._codes):
                return
            code = self._codes[self._focus_index]
            run_id = self._run_id
            self._manual_sending = True
        threading.Thread(
            target=self._manual_send_worker, args=(run_id, ctx, code), daemon=True
        ).start()

    def _manual_send_worker(self, run_id: int, ctx: Any, code: dict) -> None:
        error: str | None = None
        ok = True
        try:
            ok = self._transmit(ctx, code, run_id)
        except Exception as exc:   # noqa: BLE001 — surfaced to the UI, never swallowed
            error = _describe_error(exc)
        with self._lock:
            self._manual_sending = False
            if self._run_id != run_id or not ok:
                return
            if error is None:
                self._sent += 1
                self._manual_sent_at = time.monotonic()
            else:
                self._failed += 1
                self._error = error

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._state in ("running", "paused"):
            emit({"type": "line", "text": "tvbgone is already running"})
            return

        brand = str(args.get("brand") or "")
        region = str(args.get("region") or "ALL")
        if brand:
            codes = _codes_for_brand(brand)
            desc = f"brand={brand}"
        else:
            codes = _codes_for_region(region)
            desc = f"region={region}"

        if not codes:
            emit({"type": "line", "text": f"no codes for {desc}"})
            emit({"type": "result", "data": {"sent": 0, "failed": 0, "total": 0, "state": "error"}})
            return

        self._ctx = ctx
        events: queue.Queue[dict] = queue.Queue()
        emit({"type": "line", "text": f"blasting {len(codes)} codes ({desc})"})
        thread = self._begin_run(ctx, codes, events)
        total = len(codes)

        cancelled = False

        def drain() -> None:
            while True:
                try:
                    ev = events.get_nowait()
                except queue.Empty:
                    return
                if ev["ok"]:
                    emit({"type": "line", "text": f"sent {ev['i'] + 1}/{total}: {ev['name']}"})
                else:
                    emit({"type": "line", "text": f"failed {ev['i'] + 1}/{total}: {ev['name']}: {ev['error']}"})

        while thread.is_alive():
            if not cancelled and should_stop():
                cancelled = True
                self._cancel_run()
            drain()
            thread.join(timeout=0.02)
        drain()

        with self._lock:
            state = self._state
            sent, failed, error = self._sent, self._failed, self._error
            self._state = "idle"
        if cancelled:
            final_state = "cancelled"
        elif state == "done":
            final_state = "done"
        else:
            final_state = "error"

        emit({"type": "result", "data": {
            "sent": sent,
            "failed": failed,
            "total": total,
            "state": final_state,
            "error": error,
        }})

    def init(self, ctx: Any) -> None:
        self._cancel_run()        # a worker from a previous visit must not resume
        with self._lock:
            self._ctx = ctx
            self._state = "idle"
            self._index = 0
            self._total = 0
            self._sent = 0
            self._failed = 0
            self._cur_name = ""
            self._error = None
            self._codes = []
            self._focus_index = 0
            self._manual_sending = False
            self._manual_sent_at = None

    def deinit(self, ctx: Any) -> None:
        self._cancel_run()

    @property
    def _brand_slug(self) -> str:
        return self._brand_sel.value

    # --- input ---

    def on_key(self, ctx: Any, key: str) -> str | None:
        with self._lock:
            state = self._state

        if state == "idle":
            if key in ("UP", "DOWN"):
                self._focus.wrap(key)
            elif key in ("LEFT", "RIGHT") or (len(key) == 1 and key.isalpha()):
                if self._focus.is_focused(_FOCUS_REGION):
                    self._region_sel.on_key(key)
                elif self._focus.is_focused(_FOCUS_BRAND) and _brand_list:
                    self._brand_sel.on_key(key)
            elif key == "OK":
                self._start()
            elif key == "BACK":
                return "BACK"

        elif state == "running":
            if key == "OK":
                with self._lock:
                    self._focus_index = self._index
                    self._state = "paused"
            elif key == "BACK":
                self._cancel_run()

        elif state == "paused":
            if key == "OK":
                self._send_focused(ctx)
            elif key in ("LEFT", "RIGHT"):
                self._move_focus(key)
            elif key == KEY1:
                self._resume_from_focus()
            elif key == "BACK":
                self._cancel_run()

        elif state in ("done", "error"):
            if key == "OK":
                self._start()            # "Again" / "Retry"
            elif key == "BACK":
                self._cancel_run()       # back to the idle (region/brand) screen
        return None

    # --- render ---

    def render(self, c: ScaledDraw, img, theme: Any = None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(t.font_size_sm)
        font_xs = _default_font(t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, tr("TV-B-GONE"), title_color=t.accent, bg_color=t.status_bg)

        if self._state == "idle":
            self._render_idle(c, img, t, w, h, font_sm, font_xs)
        elif self._state in ("running", "paused"):
            self._render_running(c, img, t, w, h, font_sm, font_xs)
        elif self._state == "done":
            self._render_done(c, img, t, w, h, font_sm, font_xs)
        elif self._state == "error":
            self._render_error(c, img, t, w, h, font_sm, font_xs)

    def _steps(self, c, img, current: int, body_top: int, w: int) -> int:
        StepTracker([tr(label) for label in _STEPS], current).render(
            c, img, (_PAD_X, body_top, w - 2 * _PAD_X, _STEPS_H))
        return body_top + _STEPS_H

    def _status(self, c, w: int, text: str, color: Any, font: Any) -> None:
        c.text((w - 8 - int(c.textlength(text, font=font)), 4), text, fill=color, font=font)

    def _target_label(self) -> str:
        if self._focus.index == _FOCUS_BRAND:
            return _brand_display(self._brand_slug)
        return tr("Region {region}").format(region=self._region_sel.value)

    def _render_idle(self, c, img, t, w, h, font_sm, font_xs) -> None:
        y = self._steps(c, img, 0, _HEADER_H + _PAD_Y, w)
        field_h = _ROW_H + 2
        for idx, sel in ((_FOCUS_REGION, self._region_sel), (_FOCUS_BRAND, self._brand_sel)):
            sel.render(
                c, img, (_PAD_X, y, w - _PAD_X * 2, field_h),
                focused=self._focus.is_focused(idx), accent=t.accent, muted=t.muted,
            )
            y += field_h + 1

        if self._focus.index == _FOCUS_BRAND:
            count = len(_codes_for_brand(self._brand_slug))
            desc = ntr("1 code for this brand only", "{n} codes for this brand only", count).format(
                n=count)
        else:
            region = self._region_sel.value
            where = tr(_REGION_LABELS[region])
            count = _REGION_COUNTS[region]
            desc = ntr("1 code  ({where})", "{n} codes  ({where})", count).format(
                n=count, where=where)
        c.text((_PAD_X, y + 1), desc, fill=t.muted, font=font_xs)
        y += _ROW_H
        draw_alert(img, (_PAD_X, y, w - _PAD_X, y + 18),
                   tr("Aim at the TV, then press OK."), draw=c, variant="info")
        render_key_hints(c, img, [("OK", tr("Start")), ("▲▼", tr("Focus")),
                                  ("◄ ►", tr("Select")), ("ESC", tr("Exit"))],
                         text_color=t.muted)

    def _render_running(self, c, img, t, w, h, font_sm, font_xs) -> None:
        if self._state == "paused":
            self._render_paused(c, img, t, w, h, font_sm, font_xs)
            return
        self._status(c, w, tr("SENDING"), t.accent, font_sm)
        y = self._steps(c, img, 1, _HEADER_H + _PAD_Y, w)

        RadarPulse(anim_phase(0.9), color=t.accent, bg=t.bg).render(c, img, (_PAD_X, y, 54, 54))
        tx = _PAD_X + 64
        pct = self._index / max(self._total, 1)
        c.text((tx, y), tr("Trying {target}").format(
            target=clip(self._target_label(), 18)), fill=t.fg, font=font_sm)
        c.text((tx, y + 16), tr("Code {current} of {total}").format(
            current=self._index + 1, total=self._total), fill=t.muted, font=font_xs)
        PulseTrain(durations_of(self._cur_data), color=t.accent).render(
            c, img, (tx, y + 30, w - tx - _PAD_X, 24))
        ProgressBar(pct, color=t.accent).render(c, img, (_PAD_X, y + 60, w - _PAD_X * 2, 8))
        c.text((_PAD_X, y + 72), tr("Keep it aimed at the TV until it finishes."),
               fill=t.muted, font=font_xs)
        render_key_hints(c, img, [("OK", tr("Pause")), ("ESC", tr("Cancel"))],
                         text_color=t.muted)

    def _render_paused(self, c, img, t, w, h, font_sm, font_xs) -> None:
        self._status(c, w, tr("PAUSED"), WARNING, font_sm)
        y = self._steps(c, img, 1, _HEADER_H + _PAD_Y, w)

        focus = self._focus_index
        if self._codes and focus < len(self._codes):
            name, data = self._codes[focus]["name"], self._codes[focus]["data"]
        else:
            name, data = self._cur_name, self._cur_data
        RadarPulse(0.0, color=WARNING, bg=t.bg, outward=False).render(c, img, (_PAD_X, y, 54, 54))
        tx = _PAD_X + 64
        c.text((tx, y), tr("Focused on {name}").format(name=clip(name, 18)),
               fill=t.fg, font=font_sm)
        c.text((tx, y + 16), tr("Code {current} of {total}").format(
            current=focus + 1, total=self._total), fill=t.muted, font=font_xs)
        PulseTrain(durations_of(data), color=WARNING).render(c, img, (tx, y + 30, w - tx - _PAD_X, 24))
        just_sent = (self._manual_sent_at is not None
                     and time.monotonic() - self._manual_sent_at < _SENT_FLASH_S)
        if self._manual_sending:
            msg, color = tr("Sending..."), t.fg
        elif just_sent:
            msg, color = tr("Sent!"), SUCCESS
        else:
            msg, color = tr("OK sends this code. ◄► fine-tunes."), t.muted
        c.text((_PAD_X, y + 60), msg, fill=color, font=font_xs)
        caps = getattr(self._ctx, "capabilities", None)
        render_action_bar(c, img, [tr("Resume")],
                          base_centers=caps.action_slot_centers if caps else None,
                          key_labels=caps.action_slot_key_labels if caps else None)

    def _render_done(self, c, img, t, w, h, font_sm, font_xs) -> None:
        failed = self._failed
        self._status(c, w, tr("DONE"), SUCCESS, font_sm)
        y = self._steps(c, img, 3, _HEADER_H + _PAD_Y, w)
        StatsGrid([
            StatCard(tr("Sent"), str(self._sent), color=SUCCESS),
            StatCard(tr("Failed"), str(failed), color=WARNING if failed else t.muted),
            StatCard(tr("Total"), str(self._total), color=t.fg),
            StatCard(tr("Target"), clip(self._target_label(), 10), color=t.accent),
        ]).render(c, img, (_PAD_X, y, w - _PAD_X * 2, 56))
        y += 58
        if failed:
            msg = clip(ntr(
                "1 code failed: {error}", "{n} codes failed: {error}", failed,
            ).format(n=failed, error=self._error or tr("device error")), 42)
            draw_alert(img, (_PAD_X, y, w - _PAD_X, y + 18), msg, draw=c, variant="warning")
        else:
            draw_alert(img, (_PAD_X, y, w - _PAD_X, y + 18),
                       tr("All sent. Did the TV turn off? OK = again."),
                       draw=c, variant="success")
        render_key_hints(c, img, [("OK", tr("Again")), ("ESC", tr("Back"))],
                         text_color=t.muted)

    def _render_error(self, c, img, t, w, h, font_sm, font_xs) -> None:
        self._status(c, w, tr("ERROR"), ERROR, font_sm)
        y = self._steps(c, img, 1, _HEADER_H + _PAD_Y, w)
        msg = tr(self._error) if self._error else tr("Unknown error")
        draw_alert(img, (_PAD_X, y, w - _PAD_X, y + 18), clip(msg, 42), draw=c, variant="error")
        y += 24
        tried = (tr("Tried {sent} of {total} codes.").format(
            sent=self._sent, total=self._total) if self._total else tr("Nothing was sent."))
        tips = [tried, tr("Check the IR transmitter pin in"),
                tr("IR > Settings, then press OK to retry.")]
        if self._error == "No codes for selection":
            tips = [tr("That brand has no codes."), tr("Pick another brand or a region,"),
                    tr("then press OK.")]
        for i, line in enumerate(tips):
            c.text((_PAD_X, y + i * 14), line, fill=t.fg if i == 0 else t.muted, font=font_xs)
        render_key_hints(c, img, [("OK", tr("Retry")), ("ESC", tr("Back"))],
                         text_color=t.muted)
