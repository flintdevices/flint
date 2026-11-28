"""NFC NDEF Writer (issue #73): writes a URL, Text, Wi-Fi credential, or
vCard record to a writable Type 2 (Ultralight/NTAG-compatible) tag.

Ported from Raspyjack's nfc_ndef_writer.py (payload template picker + write
flow), rebuilt on flint's FormScreenBase instead of the button-cycling text
editor -- CardputerZero has a real keyboard. Message construction is pure
logic in tools/nfc/_ndef.py; this file only wires the form to
ctx.hal.nfc_write_ndef().
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from flint.core.tool import flint_tool
from pixie.screens.form_screen_base import FormRow, FormScreenBase
from pixie.screens.param_screen import ParamDef
from pixie.widgets import CardGlyph, StepTracker
from tools.nfc._visuals import STEPS_H, anim_phase, draw_error, draw_waiting
from tools.nfc._ndef import NdefBuildError, build_text_record, build_uri_record, build_vcard_record, build_wifi_record

_KINDS = ["URL", "TEXT", "WIFI", "VCARD"]
_AUTH_CHOICES = ["Open", "WPA-Personal", "WPA2-Personal"]
_STEPS = ["Fill", "Tap tag", "Done"]
_WRITE_TIMEOUT_S = 15.0  # generous: the user places the tag after pressing WRITE


def _rows_for_kind(kind: str, status: str) -> list[FormRow]:
    rows = [FormRow("kind", "KIND", "enum", kind, choices=list(_KINDS))]
    if kind == "URL":
        rows.append(FormRow("url", "URL", "string", "https://"))
    elif kind == "TEXT":
        rows.append(FormRow("text", "TEXT", "string", ""))
    elif kind == "WIFI":
        rows += [
            FormRow("ssid", "SSID", "string", ""),
            FormRow("password", "PASSWORD", "string", ""),
            FormRow("auth", "AUTH", "enum", "WPA2-Personal", choices=list(_AUTH_CHOICES)),
        ]
    else:  # VCARD
        rows += [
            FormRow("name", "NAME", "string", ""),
            FormRow("phone", "PHONE", "string", ""),
        ]
    rows.append(FormRow("status", "STATUS", "readonly", status))
    return rows


def _build_message(values: dict) -> bytes:
    """Raises NdefBuildError (with a human-readable reason) for missing
    required fields; caller shows it in the status row without a HAL call."""
    kind = values.get("kind", "URL")
    if kind == "URL":
        return build_uri_record(values.get("url", ""))
    if kind == "TEXT":
        return build_text_record(values.get("text", ""))
    if kind == "WIFI":
        return build_wifi_record(values.get("ssid", ""), values.get("password", ""), values.get("auth", "WPA2-Personal"))
    return build_vcard_record(values.get("name", ""), values.get("phone", ""))


@flint_tool
class NfcNdefWriterTool(FormScreenBase):
    id       = "nfc_ndef_writer"
    name     = "NDEF Writer"
    category = "NFC"
    icon     = None
    help_text = """\
Writes a URL, text, Wi-Fi credential, or vCard as an NDEF record to a
writable Type 2 (Ultralight/NTAG-compatible) tag.

Only overwrites a tag that already has a valid NDEF Capability Container
(most blank NTAG/Ultralight tags ship pre-formatted). Formatting a
completely blank tag is not supported.

# Controls
▲▼      Navigate
◄ ►     Change KIND / AUTH
OK      Edit a field, or WRITE when on the button
BACK    Exit
"""

    cli_params: list[ParamDef] = [
        ParamDef(key="kind", label="Kind", type="enum", default="URL", choices=list(_KINDS)),
        ParamDef(key="url", label="URL", type="string", default="https://"),
        ParamDef(key="text", label="Text", type="string", default=""),
        ParamDef(key="ssid", label="SSID", type="string", default=""),
        ParamDef(key="password", label="Password", type="string", default=""),
        ParamDef(key="auth", label="Auth", type="enum", default="WPA2-Personal", choices=list(_AUTH_CHOICES)),
        ParamDef(key="name", label="Name", type="string", default=""),
        ParamDef(key="phone", label="Phone", type="string", default=""),
    ]

    def __init__(self) -> None:
        super().__init__("NDEF WRITER", _rows_for_kind("URL", "ready"), button_label="WRITE")
        self._ctx: Any = None
        self._writing = False
        self._outcome: "tuple[str, str] | None" = None   # ("ok"|"error", message) once a write ended
        self._started = 0.0
        self._lock = threading.Lock()

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._outcome = None

    def deinit(self, ctx: Any) -> None:
        pass

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("OK", "Edit/Write"), ("◄ ►", "Change"), ("▲▼", "Move"), ("BACK", "Exit")]

    def render(self, c: Any, img: Any, theme: Any = None) -> None:  # type: ignore[override]
        if not self._writing and self._outcome is None:
            super().render(c, img, theme)
            return
        from flint.display.config import _default_font
        from flint.ui.key_hints import render_key_hints
        from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
        from flint.ui.theme import Theme

        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "NDEF WRITER", title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + 4
        body = (4, top + STEPS_H, w - 8, h - 13 - 4 - top - STEPS_H)
        kind = self.values.get("kind", "URL")
        if self._writing:
            StepTracker(_STEPS, 1).render(c, img, (4, top, w - 8, STEPS_H))
            draw_waiting(c, img, t, body, "Tap a tag now",
                         [f"Writing your {kind} record.", "Hold a blank NTAG tag", "flat on the reader."],
                         elapsed=time.monotonic() - self._started, timeout=_WRITE_TIMEOUT_S)
            hints = [("BACK", "Exit")]
        elif self._outcome and self._outcome[0] == "ok":
            StepTracker(_STEPS, 3).render(c, img, (4, top, w - 8, STEPS_H))
            x, y, bw, _bh = body
            CardGlyph(found=True, phase=anim_phase()).render(c, img, (x, y + 4, 72, 46))
            small = _default_font(t.font_size_xs)
            c.text((x + 84, y + 8), f"{kind} written", font=_default_font(t.font_size_md), fill=t.fg)
            c.text((x + 84, y + 26), self._outcome[1][:26], font=small, fill=t.muted)
            draw_alert(img, (x, y + 58, x + bw, y + 76), "Done. Tap the tag on a phone.", draw=c, variant="success")
            hints = [("OK", "Write another"), ("BACK", "Back")]
        else:
            StepTracker(_STEPS, 1).render(c, img, (4, top, w - 8, STEPS_H))
            draw_error(c, img, t, body, self._outcome[1] if self._outcome else None)
            hints = [("OK", "Retry"), ("BACK", "Back")]
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def on_key(self, ctx: Any, key: str) -> str | tuple | None:  # type: ignore[override]
        if self._outcome is not None and not self._writing:
            if key == "BACK":
                self._outcome = None          # back to the form, not out of the tool
                return None
            if key == "OK":
                ok = self._outcome[0] == "ok"
                self._outcome = None
                if not ok:
                    self._start_write()
            return None
        if self._writing:
            return "BACK" if key == "BACK" else None
        if self.at_row("kind") and key in ("LEFT", "RIGHT"):
            prev_kind = self.values["kind"]
            result = super().on_key(key)
            new_kind = self.values["kind"]
            if new_kind != prev_kind:
                self._set_rows(_rows_for_kind(new_kind, "ready"))
            return result

        result = super().on_key(key)
        if result == "SUBMIT":
            self._start_write()
            return None
        return result

    def _start_write(self) -> None:
        with self._lock:
            if self._writing:
                return
            self._writing = True
        try:
            message = _build_message(self.values)
        except NdefBuildError as exc:
            self._writing = False
            self.set_value("status", f"ERR: {exc}"[:48])
            return

        self.set_value("status", "place tag on reader...")
        self._started = time.monotonic()
        threading.Thread(target=self._write_worker, args=(message,), daemon=True).start()

    def _write_worker(self, message: bytes) -> None:
        try:
            result = self._ctx.hal.nfc_write_ndef(message, timeout_s=_WRITE_TIMEOUT_S)
            if result is None:
                self.set_value("status", "no tag presented")
                self._outcome = ("error", "no tag found")
            elif result["written"]:
                self.set_value("status", f"written: {result['uid']}"[:48])
                self._outcome = ("ok", f"UID {result['uid']}")
            else:
                self.set_value("status", f"ERR: {result['reason']}"[:48])
                self._outcome = ("error", str(result["reason"]))
        except Exception as exc:
            self.set_value("status", f"ERR: {exc}"[:48])
            self._outcome = ("error", str(exc))
        finally:
            self._writing = False

    # -- CLI support (Track 2) ------------------------------------------------

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        self._ctx = ctx
        for key in ("kind", "url", "text", "ssid", "password", "auth", "name", "phone"):
            if key in args:
                self.set_value(key, args[key])

        try:
            message = _build_message(self.values)
        except NdefBuildError as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"written": False, "reason": str(exc)}})
            return

        emit({"type": "line", "text": f"place tag on reader ({_WRITE_TIMEOUT_S:.0f}s)..."})
        result = ctx.hal.nfc_write_ndef(message, timeout_s=_WRITE_TIMEOUT_S)
        if result is None:
            emit({"type": "line", "text": "no tag presented"})
            emit({"type": "result", "data": {"written": False, "reason": "no tag presented"}})
            return
        emit({"type": "line", "text": f"written={result['written']} uid={result['uid']} reason={result['reason']}"})
        emit({"type": "result", "data": result})
