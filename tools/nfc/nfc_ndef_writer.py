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
from typing import Any, Callable

from flint.core.tool import flint_tool
from pixie.screens.form_screen_base import FormRow, FormScreenBase
from pixie.screens.param_screen import ParamDef
from tools.nfc._ndef import NdefBuildError, build_text_record, build_uri_record, build_vcard_record, build_wifi_record

_KINDS = ["URL", "TEXT", "WIFI", "VCARD"]
_AUTH_CHOICES = ["Open", "WPA-Personal", "WPA2-Personal"]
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
        self._lock = threading.Lock()

    def init(self, ctx: Any) -> None:
        self._ctx = ctx

    def deinit(self, ctx: Any) -> None:
        pass

    def _key_hints(self) -> list[tuple[str, str]]:
        return [("OK", "Edit/Write"), ("◄ ►", "Change"), ("▲▼", "Move"), ("BACK", "Exit")]

    def on_key(self, ctx: Any, key: str) -> str | tuple | None:  # type: ignore[override]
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
        threading.Thread(target=self._write_worker, args=(message,), daemon=True).start()

    def _write_worker(self, message: bytes) -> None:
        try:
            result = self._ctx.hal.nfc_write_ndef(message, timeout_s=_WRITE_TIMEOUT_S)
            if result is None:
                self.set_value("status", "no tag presented")
            elif result["written"]:
                self.set_value("status", f"written: {result['uid']}"[:48])
            else:
                self.set_value("status", f"ERR: {result['reason']}"[:48])
        except Exception as exc:
            self.set_value("status", f"ERR: {exc}"[:48])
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
