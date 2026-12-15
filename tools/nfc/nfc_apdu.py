"""NFC APDU Shell (issue #130): an interactive shell for sending raw ISO 7816
APDU commands to a selected ISO-DEP tag and inspecting the raw R-APDU.

Only ISO 14443-4A (ISO-DEP over NFC-A) is supported -- the only transport
this HAL's chip driver implements (see flint/hal/real/nfc.py). ISO 14443-4B
and ISO 15693-3, both listed in the original feature request, would need a
PHY-layer driver this HAL does not have; out of scope here.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import ERROR, SUCCESS, WARNING
from flint.ui.key_hints import ACTION_BAR_H, HINT_H, render_action_bar, render_key_hints
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import HEADER_H, draw_tool_header
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.text_entry import open_text_entry
from pixie.widgets.canvas import Canvas
from pixie.widgets import ProgressBar, StepTracker
from pixie.widgets.string_editor import StringEditor
from tools.nfc._visuals import STEPS_H, anim_phase, draw_error, draw_waiting

_HEADER_H = HEADER_H
_PAD_X    = 4
_PAD_Y    = 4

_SELECT_TIMEOUT_S = 8.0     # generous: the user places the tag after triggering select
_APDU_TIMEOUT_S   = 3.0
_MAX_LINES        = 500     # transcript is trimmed, not unbounded
_STEPS            = (N_("Select"), N_("Send"), N_("Reply"))


def _is_hex_apdu(text: str) -> "bytes | None":
    """Parses a whitespace-tolerant hex string into bytes, or None if it is
    not valid (odd length, non-hex characters, or empty)."""
    compact = "".join(text.split())
    if not compact or len(compact) % 2 != 0:
        return None
    try:
        return bytes.fromhex(compact)
    except ValueError:
        return None


@flint_tool
class NfcApduTool:
    id       = "nfc_apdu"
    name     = N_("APDU Shell")
    category = N_("NFC")
    icon     = None
    help_text = N_("""\
Sends raw ISO 7816 APDU commands to a selected ISO-DEP (14443-4A) tag --
DESFire, EMV, MIFARE Plus SL3, NTAG 4xx, and other ISO-DEP-compatible cards.
Manual exploration: no protocol above ISO-DEP is assumed.

Only ISO 14443-4A is supported (this HAL's only implemented transport).

# Controls
OK      Select a tag; once selected, enter and send an APDU (hex)
5       Clear the transcript (4 = Send)
ESC     Cancel text entry, else close the session and exit

APDU input accepts spaces ("00 A4 04 00 ...") or a bare hex string.
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="apdu", label=N_("APDU (hex)"), type="string", default="00A4040000"),
    ]

    def __init__(self) -> None:
        self._ctx: Any = None
        self._selected: "dict | None" = None
        self._busy = False
        self._started = 0.0
        self._replied = False
        self._error: "str | None" = None
        self._lines: list[tuple[str, Any]] = []
        self._editor: "StringEditor | None" = None
        self._lock = threading.Lock()

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._selected = None
        self._busy = False
        self._error = None
        self._lines = []
        self._editor = None
        threading.Thread(target=self._select_worker, daemon=True).start()

    def deinit(self, ctx: Any) -> None:
        try:
            ctx.hal.nfc_apdu_close()
        except Exception:
            pass  # deinit must be idempotent / never raise even after a partial init

    # -- transcript -------------------------------------------------------- #

    def _log(self, text: str, color: Any) -> None:
        self._lines.append((text, color))
        if len(self._lines) > _MAX_LINES:
            del self._lines[:len(self._lines) - _MAX_LINES]

    # -- select / send worker threads --------------------------------------- #

    def _select_worker(self) -> None:
        with self._lock:
            if self._busy:
                return
            self._busy = True
        self._error = None
        self._started = time.monotonic()
        self._log(tr("selecting an ISO-DEP tag..."), None)
        try:
            found = self._ctx.hal.nfc_apdu_select(timeout_s=_SELECT_TIMEOUT_S)
        except Exception as exc:
            self._error = str(exc) or type(exc).__name__
            self._busy = False
            return
        if found is None:
            self._error = "no ISO-DEP tag found"
            self._busy = False
            return
        self._selected = found
        ats_hex = found["ats"].hex(" ").upper() if found.get("ats") else "-"
        self._log(f"selected UID={found['uid']} SAK=0x{found['sak']:02X}", SUCCESS)
        self._log(f"ATS: {ats_hex}", None)
        self._busy = False

    def _send_apdu(self, text: str) -> None:
        apdu = _is_hex_apdu(text)
        if apdu is None:
            self._log(tr("invalid hex: {value}").format(value=text)[:64], ERROR)
            return
        with self._lock:
            if self._busy:
                return
            self._busy = True
        self._replied = False
        self._log(f"> {apdu.hex(' ').upper()}", None)
        threading.Thread(target=self._send_worker, args=(apdu,), daemon=True).start()

    def _send_worker(self, apdu: bytes) -> None:
        try:
            response = self._ctx.hal.nfc_apdu_transceive(apdu, timeout_s=_APDU_TIMEOUT_S)
        except Exception as exc:
            self._log(tr("error: {value}").format(value=exc)[:64], ERROR)
            self._error = str(exc) or type(exc).__name__
            self._selected = None  # the session broke; the tag must be re-selected
            self._busy = False
            return
        if response is None:
            self._log(tr("no response (tag lost?)"), ERROR)
            self._error = "no tag found (tag lost?)"
            self._selected = None
            self._busy = False
            return
        if len(response) >= 2:
            data, sw = response[:-2], response[-2:]
            if data:
                self._log(f"< {data.hex(' ').upper()}", None)
            ok = sw == b"\x90\x00"
            self._log(f"SW: {sw.hex().upper()}", SUCCESS if ok else WARNING)
            self._replied = True
        else:
            self._log(f"< {response.hex(' ').upper()}", None)
        self._busy = False

    # -- input --------------------------------------------------------------- #

    def _begin_entry(self) -> "tuple | None":
        def _on_submit(value: str) -> None:
            self._send_apdu(value)

        push = open_text_entry(
            tr("APDU (hex)"), "", _on_submit, self._ctx.capabilities.has_keyboard,
            context=tr("NFC APDU"),
        )
        if push is not None:
            return push
        self._editor = StringEditor("")
        return None

    def is_text_editing(self, ctx: Any) -> bool:
        """True while the APDU hex field has focus, so the input filter leaves
        f/x/z/c, 4–8 and h as typed characters (ADR-0022)."""
        return self._editor is not None

    def on_key(self, ctx: Any, key: str) -> str | tuple | None:
        if self._editor is not None:
            result = self._editor.on_key(key)
            if result is True:
                value = self._editor.value
                self._editor = None
                self._send_apdu(value)
            elif result is False:
                self._editor = None
            return None

        if key == "BACK":
            return "BACK"

        if key == KEY1:                 # slot 1 mirrors OK (Send APDU) — ADR-0022
            key = "OK"
        if key == KEY2:
            self._lines = []
            return None

        if key == "OK":
            if self._selected is None:
                if not self._busy:
                    threading.Thread(target=self._select_worker, daemon=True).start()
                return None
            if not self._busy:
                return self._begin_entry()
            return None

        return None

    # -- render -------------------------------------------------------------- #

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("NFC APDU"), title_color=_t.accent, bg_color=_t.status_bg)

        content_top = _HEADER_H + _PAD_Y
        # ADR-0023: matches _render_footer's own condition for drawing the
        # (taller) action bar instead of the text-hint footer.
        shows_action_bar = self._selected is not None and self._editor is None
        content_bottom = h - (ACTION_BAR_H + 1 if shows_action_bar else HINT_H + _PAD_Y)

        if self._selected is None:   # nothing selected yet: wait for a tag, or explain why not
            body = (_PAD_X, content_top, w - 2 * _PAD_X, content_bottom - content_top)
            if self._error:
                draw_error(c, img, _t, body, self._error)
            else:
                draw_waiting(c, img, _t, body, tr("Tap a tag"),
                             [tr("Place an ISO-DEP card"), tr("(bank card, DESFire...)"),
                              tr("flat on the reader.")],
                             elapsed=time.monotonic() - self._started, timeout=_SELECT_TIMEOUT_S)
            self._render_footer(c, img, _t)
            return

        step = 2 if self._replied else 1
        StepTracker([tr(label) for label in _STEPS], step).render(
            c, img, (_PAD_X, content_top, w - 2 * _PAD_X, STEPS_H))
        if self._busy:   # a command is in flight: moving bar, never a frozen screen
            ProgressBar(anim_phase(), color=_t.accent).render(
                c, img, (_PAD_X, content_top + STEPS_H, w - 2 * _PAD_X, 4))
        content_top += STEPS_H + 6

        if self._editor is not None:
            entry_h = 2 * (_t.font_size_sm + 4)
            Canvas(painter=lambda cc, im, rect: self._paint_entry(cc, _t)).render(
                c, img, (0, content_top, w, entry_h),
            )
            entry_bottom = content_top + entry_h
        else:
            entry_bottom = content_top

        Canvas(painter=lambda cc, im, rect: self._paint_transcript(cc, rect, _t)).render(
            c, img, (0, entry_bottom, w, content_bottom - entry_bottom),
        )

        self._render_footer(c, img, _t)

    def _paint_entry(self, cc, _t: Theme) -> None:
        font_sm = _default_font(_t.font_size_sm)
        cc.text((_PAD_X, 0), tr("APDU (hex):"), font=font_sm, fill=_t.muted)
        assert self._editor is not None
        cc.text((_PAD_X, _t.font_size_sm + 4), self._editor.display, font=font_sm, fill=_t.fg)

    def _paint_transcript(self, cc, rect, _t: Theme) -> None:
        _x, _y, w, h = rect
        font_xs = _default_font(_t.font_size_xs)
        line_h = _t.font_size_xs + 2
        visible = max(1, h // line_h)

        for i, (text, color) in enumerate(self._lines[-visible:]):
            cc.text((2, i * line_h), text[:56], font=font_xs, fill=color or _t.fg)

    def _render_footer(self, c, img, _t: Theme) -> None:
        # ADR-0022: the action bar (Send/Clear on keys 4/5) only once a tag is
        # selected and no APDU is being typed; text hints otherwise.
        if self._editor is not None:
            render_key_hints(c, img, [("OK", tr("Send")), ("ESC", tr("Cancel"))], text_color=_t.muted)
        elif self._selected is None:
            render_key_hints(c, img, [("OK", tr("Select")), ("ESC", tr("Exit"))], text_color=_t.muted)
        else:
            render_action_bar(
                c, img, [tr("Send"), tr("Clear")],
                base_centers=self._ctx.capabilities.action_slot_centers,
                key_labels=self._ctx.capabilities.action_slot_key_labels,
            )

    # -- CLI support (Track 2) ------------------------------------------------ #

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        self._ctx = ctx
        emit({"type": "line", "text": f"selecting an ISO-DEP tag ({_SELECT_TIMEOUT_S:.0f}s)..."})
        try:
            found = ctx.hal.nfc_apdu_select(timeout_s=_SELECT_TIMEOUT_S)
        except Exception as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"selected": None, "response_hex": None}})
            return
        if found is None:
            emit({"type": "line", "text": "no ISO-DEP tag found"})
            emit({"type": "result", "data": {"selected": None, "response_hex": None}})
            return
        emit({"type": "line", "text": f"selected UID={found['uid']} ATS={found['ats'].hex()}"})

        apdu = _is_hex_apdu(str(args.get("apdu", "")))
        if apdu is None:
            emit({"type": "line", "text": "error: invalid hex APDU"})
            ctx.hal.nfc_apdu_close()
            emit({"type": "result", "data": {"selected": found["uid"], "response_hex": None}})
            return

        emit({"type": "line", "text": f"> {apdu.hex()}"})
        try:
            response = ctx.hal.nfc_apdu_transceive(apdu, timeout_s=_APDU_TIMEOUT_S)
        finally:
            ctx.hal.nfc_apdu_close()

        if response is None:
            emit({"type": "line", "text": "no response"})
            emit({"type": "result", "data": {"selected": found["uid"], "response_hex": None}})
            return
        emit({"type": "line", "text": f"< {response.hex()}"})
        emit({"type": "result", "data": {"selected": found["uid"], "response_hex": response.hex()}})
