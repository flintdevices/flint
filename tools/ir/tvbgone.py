from __future__ import annotations
import errno
import queue
import re
import textwrap
import threading
import time
from pathlib import Path
from typing import Any, Callable


from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    ERROR,
    SUCCESS,
    WARNING,
)
from flint.ui.focus import FocusRing
from flint.ui.key_hints import render_key_hints
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.widgets import SelectField, ROW_H
from tools.ir._parser import parse_ir_file

_HEADER_H = HEADER_H
_PAD_X = 4
_PAD_Y = 4
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height
_BAR_H = 6
_GAP_S = 0.205  # 205 ms inter-code gap
_MAX_CONSECUTIVE_FAILURES = 3   # abort the run when the device keeps failing
_ERR_LINE_CHARS = 36
_ERR_MAX_LINES = 3

_DATA_DIR = Path(__file__).parent / "data"
_REGION_FILE = _DATA_DIR / "tvbgone.ir"
_BRANDS_FILE = _DATA_DIR / "tvbgone_brands.ir"

_REGIONS = ("ALL", "NA", "EU")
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
    name = "TV-B-Gone"
    category = "IR"
    icon = ""
    help_text = """\
Sends IR power-off codes for hundreds of TV models.

# Controls
OK / TAB   Start; pause / resume while sending
BACK       Cancel a running blast; exit when idle
▲▼         Switch focus (Region / Brand)
◄ ►        Change selection

# Notes
The focused row decides what is sent:
Region = every code of the region,
Brand = only that brand's codes.
A code that fails to send is skipped and
counted; the run stops only if the device
keeps failing.
"""

    cli_params: list[ParamDef] = [
        ParamDef(key="region", label="Region", type="enum", default="ALL", choices=list(_REGIONS)),
        ParamDef(key="brand", label="Brand", type="enum", default="", choices=[""] + _brand_list),
    ]

    def __init__(self) -> None:
        self._region_sel = SelectField("Region", list(_REGIONS), _REGIONS[0])
        self._brand_sel = SelectField("Brand", _brand_list, _brand_list[0] if _brand_list else "")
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
        self._error: str | None = None
        self._ctx: Any = None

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
            self._total = len(codes)
            self._index = 0
            self._sent = 0
            self._failed = 0
            self._cur_name = ""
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
                self._error = "No codes for selection"
                self._state = "error"
            return
        if self._ctx is None:
            with self._lock:
                self._error = "Tool not initialised"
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
        for i, code in enumerate(codes):
            while True:   # honour pause between codes
                with self._lock:
                    if self._run_id != run_id:
                        return
                    paused = self._state == "paused"
                if not paused:
                    break
                time.sleep(0.05)

            with self._lock:
                if self._run_id != run_id:
                    return
                self._index = i
                self._cur_name = code["name"]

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
            elif key in ("OK", "TAB"):
                self._start()
            elif key == "BACK":
                return "BACK"

        elif state in ("running", "paused"):
            if key in ("OK", "TAB"):
                with self._lock:
                    if self._state == "running":
                        self._state = "paused"
                    elif self._state == "paused":
                        self._state = "running"
            elif key == "BACK":
                self._cancel_run()

        elif state in ("done", "error"):
            if key in ("OK", "TAB"):
                self._start()            # "Again" / "Retry"
            elif key == "BACK":
                self._cancel_run()
                return "BACK"
        return None

    # --- render ---

    def render(self, c: ScaledDraw, img, theme: Any = None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        font_sm = _default_font(t.font_size_sm)
        font_xs = _default_font(t.font_size_xs)

        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "TV-B-GONE", title_color=t.accent, bg_color=t.status_bg)

        if self._state == "idle":
            self._render_idle(c, img, t, w, h, font_sm, font_xs)
        elif self._state in ("running", "paused"):
            self._render_running(c, img, t, w, h, font_sm, font_xs)
        elif self._state == "done":
            self._render_done(c, img, t, w, h, font_sm, font_xs)
        elif self._state == "error":
            self._render_error(c, img, t, w, h, font_sm, font_xs)

    def _render_idle(
        self,
        c: ScaledDraw,
        img,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        y = _HEADER_H + _PAD_Y + 4
        field_h = _ROW_H + 2

        self._region_sel.render(
            c, img,
            (_PAD_X, y, w - _PAD_X * 2, field_h),
            focused=self._focus.is_focused(_FOCUS_REGION),
            accent=t.accent, muted=t.muted,
        )
        y += field_h + 2

        region = self._region_sel.value
        if region == "ALL":
            desc = f"{_REGION_COUNTS['ALL']} codes  (NA + EU)"
        elif region == "NA":
            desc = f"{_REGION_COUNTS['NA']} codes  (North America / Asia)"
        else:
            desc = f"{_REGION_COUNTS['EU']} codes  (Europe / Middle East)"
        c.text((_PAD_X, y), desc, fill=t.muted, font=font_xs)
        y += _ROW_H + 6

        c.line([(0, y), (w, y)], fill=t.muted)
        y += 4

        self._brand_sel.render(
            c, img,
            (_PAD_X, y, w - _PAD_X * 2, field_h),
            focused=self._focus.is_focused(_FOCUS_BRAND),
            accent=t.accent, muted=t.muted,
        )
        y += field_h + 2

        count = len(_codes_for_brand(self._brand_slug))
        c.text((_PAD_X, y), f"{count} power codes", fill=t.muted, font=font_xs)

        render_key_hints(c, img, [("OK", "Start"), ("▲▼", "Focus"), ("◄ ►", "Select"), ("BACK", "Exit")], text_color=t.muted)

    def _render_running(
        self,
        c: ScaledDraw,
        img,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        is_paused = self._state == "paused"
        status_txt = "PAUSED" if is_paused else "SENDING"
        status_color = WARNING if is_paused else t.accent

        c.text((w - 70, 4), status_txt, fill=status_color, font=font_sm)

        y = _HEADER_H + _PAD_Y + 4

        if self._focus.index == _FOCUS_BRAND:
            info = f"Brand: {_brand_display(self._brand_slug)}"
        else:
            info = f"Region: {self._region_sel.value}"
        c.text((_PAD_X, y), info, fill=t.muted, font=font_xs)
        y += _ROW_H

        pct = int((self._index / max(self._total, 1)) * 100)
        c.text((_PAD_X, y), f"Code {self._index + 1}/{self._total}", fill=t.fg, font=font_sm)
        pct_str = f"{pct}%"
        pct_x = w - _PAD_X - c.textlength(pct_str, font=font_sm)
        c.text((pct_x, y), pct_str, fill=t.muted, font=font_xs)
        y += _ROW_H + 2

        c.text((_PAD_X, y), self._cur_name[:36], fill=t.muted, font=font_xs)
        y += _ROW_H + 4

        bar_x = _PAD_X
        bar_w = w - _PAD_X * 2
        c.rectangle([bar_x, y, bar_x + bar_w, y + _BAR_H], fill=t.muted)
        fill_w = int(bar_w * pct / 100)
        if fill_w > 0:
            c.rectangle([bar_x, y, bar_x + fill_w, y + _BAR_H], fill=t.accent)

        pause_label = "Resume" if is_paused else "Pause"
        render_key_hints(c, img, [("OK", pause_label), ("BACK", "Cancel")], text_color=t.muted)

    def _render_done(
        self,
        c: ScaledDraw,
        img,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        failed = self._failed
        c.text((w - 52, 4), "DONE", fill=SUCCESS, font=font_sm)
        y = _HEADER_H + _PAD_Y + 12
        if failed:
            c.text((_PAD_X, y), "DONE WITH ERRORS", fill=WARNING, font=font_sm)
        else:
            c.text((_PAD_X, y), "ALL CODES SENT", fill=SUCCESS, font=font_sm)
        y += _ROW_H + 4
        if self._focus.index == _FOCUS_BRAND:
            summary = f"{self._total} codes  ({_brand_display(self._brand_slug)})"
        else:
            summary = f"{self._total} codes  (Region: {self._region_sel.value})"
        c.text((_PAD_X, y), summary, fill=t.muted, font=font_xs)
        if failed:
            y += _ROW_H
            c.text((_PAD_X, y), f"{self._sent} sent, {failed} failed", fill=WARNING, font=font_xs)
            if self._error:
                y += _ROW_H
                c.text((_PAD_X, y), self._error[:_ERR_LINE_CHARS], fill=ERROR, font=font_xs)
        render_key_hints(c, img, [("OK", "Again"), ("BACK", "Exit")], text_color=t.muted)

    def _render_error(
        self,
        c: ScaledDraw,
        img,
        t: Any,
        w: int,
        h: int,
        font_sm: Any,
        font_xs: Any,
    ) -> None:
        c.text((w - 52, 4), "ERROR", fill=ERROR, font=font_sm)
        y = _HEADER_H + _PAD_Y + 12
        msg = self._error or "Unknown error"
        lines = textwrap.wrap(msg, _ERR_LINE_CHARS, break_long_words=True) or [msg]
        for i, line in enumerate(lines[:_ERR_MAX_LINES]):
            c.text((_PAD_X, y), line, fill=ERROR, font=font_sm if i == 0 else font_xs)
            y += _ROW_H
        if self._total:
            c.text((_PAD_X, y + 2), f"{self._sent} of {self._total} sent", fill=t.muted, font=font_xs)
        render_key_hints(c, img, [("OK", "Retry"), ("BACK", "Exit")], text_color=t.muted)
