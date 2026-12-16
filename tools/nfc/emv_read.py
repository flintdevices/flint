"""EMV Read (issue #67): reads public data from a contactless bank card --
PAN, expiry, cardholder name, country/currency, CVM list, and (when the card
exposes one) a transaction log. No PIN, no key, no crypto: this is the same
public PPSE/GPO/READ RECORD flow any contactless terminal runs, and any
EMV contactless card answers it to any reader that asks -- see
tools/nfc/_emv.py's module docstring.

Built on the nfc_apdu_select/transceive/close() HAL session (same one the
APDU shell tool uses) and the pure tools/nfc/_emv.py parser.
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.ui.theme import Theme
from pixie.screens.detail_screen import DetailField, DetailScreen
from pixie.screens.param_screen import ParamDef
from tools.nfc._emv import EmvResult, mask_pan, read_emv
from tools.nfc._library import Library
from tools.nfc._nfcfile import build_emv_extension
from tools.nfc._visuals import STEPS_H, draw_error, draw_waiting

_STEPS = (N_("Tap"), N_("Read"), N_("Done"))

_SELECT_TIMEOUT_S = 8.0
_APDU_TIMEOUT_S = 3.0
_MAX_TX_SHOWN = 5


def _result_fields(result: EmvResult, found: "dict | None" = None) -> list[DetailField]:
    rows: list[DetailField] = []
    if found is not None:
        # Always shown, PAN or not: this is what apdu_select() got regardless
        # of how far the EMV-specific flow made it.
        rows.append(DetailField(key="uid", label=tr("UID"), value=found["uid"], accent=not result.pan))

    if not result.pan and not result.apps:
        rows.append(DetailField(
            key="status", label=tr("STATUS"), value=tr("no EMV application found")))
        return rows

    if result.pan:
        rows.append(DetailField(key="pan", label=tr("PAN"), value=mask_pan(result.pan), accent=True))
    if result.name:
        rows.append(DetailField(key="name", label=tr("NAME"), value=result.name))
    if result.expiry:
        rows.append(DetailField(key="expiry", label=tr("EXPIRY"), value=result.expiry))
    if result.effective:
        rows.append(DetailField(key="effective", label=tr("EFFECTIVE"), value=result.effective))
    if result.country:
        rows.append(DetailField(key="country", label=tr("COUNTRY"), value=result.country))
    if result.currency:
        rows.append(DetailField(key="currency", label=tr("CURRENCY"), value=result.currency))
    if result.app_version:
        rows.append(DetailField(key="version", label=tr("APP VER"), value=result.app_version))
    if result.atc:
        rows.append(DetailField(key="atc", label=tr("ATC"), value=result.atc))
    if result.pin_tries:
        rows.append(DetailField(key="pin", label=tr("PIN TRIES"), value=result.pin_tries))
    for i, method in enumerate(result.cvm):
        rows.append(DetailField(key=f"cvm{i}", label=tr("CVM") if i == 0 else "", value=method))
    for app in result.apps:
        label = app.label or app.name
        rows.append(DetailField(
            key=f"app-{app.aid}", label=tr("APP"), value=f"{label} ({app.aid})"))
    if not result.pan:
        rows.append(DetailField(
            key="status", label=tr("STATUS"), value=tr("app selected, no PAN read")))
        for i, diag in enumerate(result.diagnostics[-3:]):
            rows.append(DetailField(
                key=f"diag{i}", label=tr("WHY") if i == 0 else "", value=diag[:32]))

    tx_count = len(result.transactions)
    if tx_count:
        rows.append(DetailField(
            key="tx-count", label=tr("TX LOG"),
            value=tr("{n} entries").format(n=tx_count)))
        for i, tx in enumerate(result.transactions[:_MAX_TX_SHOWN]):
            summary = " ".join(f"{k}={v}" for k, v in tx.items())
            rows.append(DetailField(key=f"tx{i}", label=f"{i + 1}", value=summary[:32]))
        if tx_count > _MAX_TX_SHOWN:
            rows.append(DetailField(
                key="tx-more", label="",
                value=tr("+{n} more").format(n=tx_count - _MAX_TX_SHOWN)))
    return rows


def _result_export(result: EmvResult, saved_at: "str | None" = None) -> dict:
    export = {
        "pan": result.pan,
        "expiry": result.expiry,
        "effective": result.effective,
        "name": result.name,
        "pan_seq": result.pan_seq,
        "country": result.country,
        "currency": result.currency,
        "language": result.language,
        "app_version": result.app_version,
        "atc": result.atc,
        "pin_tries": result.pin_tries,
        "service_code": result.service_code,
        "cvm": list(result.cvm),
        "apps": [{"name": a.name, "aid": a.aid, "label": a.label} for a in result.apps],
        "transactions": list(result.transactions),
        "diagnostics": list(result.diagnostics),
    }
    return {"saved_at": saved_at, **export} if saved_at is not None else export


_library_instance: "Library | None" = None


def _library() -> Library:
    global _library_instance
    if _library_instance is None:
        _library_instance = Library()
    return _library_instance


def _save_result(result: EmvResult, found: "dict | None" = None) -> str:
    """Writes the card data as a .nfc file (flint's EMV extension -- see
    tools/nfc/_nfcfile.py) in the Saved library, replacing the former
    loot-JSON export. uid/atqa/sak/ats come from the apdu_select() result
    that led to this read; EmvResult itself never carried those (pure EMV
    parsing, no HAL/UI knowledge)."""
    uid = bytes(int(b, 16) for b in found["uid"].split(":")) if found else b"\x00"
    atqa_raw = (found.get("atqa") or "00 00").replace(":", "").replace(" ", "") if found else "0000"
    atqa = bytes.fromhex(atqa_raw) if atqa_raw else b"\x00\x00"
    sak = (found.get("sak") if found else None) or 0
    ats = (found.get("ats") if found else None) or b""
    nfc_file = build_emv_extension(
        uid=uid, atqa=atqa, sak=sak, ats=ats,
        pan=result.pan, expiry=result.expiry, cardholder=result.name,
        aid=(result.apps[0].aid if result.apps else None),
    )
    pan_suffix = result.pan.replace(" ", "")[-4:] if result.pan else "unknown"
    path = _library().save(f"EMV {pan_suffix}", nfc_file)
    return path.name


@flint_tool
class EmvReadTool:
    id       = "emv_read"
    name     = N_("EMV Read")
    category = N_("NFC")
    icon     = None
    help_text = N_("""\
Reads public data from a contactless bank card: PAN, expiry, cardholder
name, country/currency, CVM list, and a transaction log when the card
exposes one. No PIN, no key -- this is the same public data any
contactless terminal reads, and EMV cards answer it to any reader.

Only ISO 14443-4A (ISO-DEP over NFC-A) cards are reachable with this
hardware.

# Controls
OK      Retry the read; in the details, save the result
ESC     Exit; in the details, back to the retry screen
""")

    cli_params: list[ParamDef] = []

    def __init__(self) -> None:
        self._ctx: Any = None
        self._result: "EmvResult | None" = None
        self._found: "dict | None" = None
        self._error: "str | None" = None
        self._reading = False
        self._save_msg: "tuple[str, str] | None" = None
        self._detail: "DetailScreen | None" = None
        self._show_fields = False   # False = summary picture, True = full field list
        self._started = 0.0
        self._lock = threading.Lock()

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._result = None
        self._found = None
        self._error = None
        self._save_msg = None
        self._detail = None
        self._start_read()

    def deinit(self, ctx: Any) -> None:
        try:
            ctx.hal.nfc_apdu_close()
        except Exception:
            pass

    def _start_read(self) -> None:
        with self._lock:
            if self._reading:
                return
            self._reading = True
        self._error = None
        self._result = None
        self._found = None
        self._detail = None
        self._show_fields = False
        self._save_msg = None
        self._started = time.monotonic()
        threading.Thread(target=self._read_worker, daemon=True).start()

    def _read_worker(self) -> None:
        try:
            found = self._ctx.hal.nfc_apdu_select(timeout_s=_SELECT_TIMEOUT_S)
            if found is None:
                self._error = "no ISO-DEP tag found"
                return
            self._found = found
            try:
                result = read_emv(lambda apdu: self._ctx.hal.nfc_apdu_transceive(apdu, timeout_s=_APDU_TIMEOUT_S))
            finally:
                self._ctx.hal.nfc_apdu_close()
            if result is None:
                self._error = "not an EMV card (PPSE not answered)"
                return
            self._result = result
            self._detail = DetailScreen(
                tr("EMV CARD"), _result_fields(result, found), module_name=tr("EMV Read"),
                key_hints=[("OK", tr("Save")), ("▲▼", tr("Scroll")), ("ESC", tr("Back"))],
            )
        except Exception as exc:
            self._error = str(exc) or type(exc).__name__
        finally:
            self._reading = False

    def _save(self) -> None:
        if self._result is None:
            return
        try:
            self._save_msg = (tr("SAVED"), _save_result(self._result, self._found))
        except Exception as exc:
            err_label = tr("ERR")
            self._save_msg = (tr("SAVE"), f"{err_label}: {exc}"[:64])
        if self._detail is not None:
            extra = []
            if self._save_msg is not None:
                label, value = self._save_msg
                extra.append(DetailField(key="save", label=label, value=value[:32]))
            self._detail.set_fields([*_result_fields(self._result, self._found), *extra])

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        if self._detail is not None and self._show_fields:
            self._detail.render(c, img, _t)
            return
        self._render_status(c, img, _t)

    def _render_status(self, c, img, _t: Theme) -> None:
        from flint.display.config import _default_font
        from flint.ui.key_hints import render_key_hints
        from flint.ui.primitives import draw_alert, draw_tool_header, HEADER_H
        from pixie.widgets import CardGlyph, StepTracker
        from tools.nfc._visuals import anim_phase

        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        draw_tool_header(c, img, tr("EMV READ"), title_color=_t.accent, bg_color=_t.status_bg)
        top = HEADER_H + 4
        body = (4, top + STEPS_H, w - 8, h - 13 - 4 - top - STEPS_H)
        tracker = (4, top, w - 8, STEPS_H)

        if self._error:
            StepTracker([tr(label) for label in _STEPS],
                        0 if self._found is None else 1).render(c, img, tracker)
            draw_error(c, img, _t, body, self._error)
            hints = [("OK", tr("Retry")), ("ESC", tr("Exit"))]
        elif self._reading and self._found is None:
            StepTracker([tr(label) for label in _STEPS], 0).render(c, img, tracker)
            draw_waiting(c, img, _t, body, tr("Tap your card"),
                         [tr("Place a contactless bank"), tr("card flat on the reader.")],
                         elapsed=time.monotonic() - self._started, timeout=_SELECT_TIMEOUT_S)
            hints = [("ESC", tr("Exit"))]
        elif self._reading:
            StepTracker([tr(label) for label in _STEPS], 1).render(c, img, tracker)
            draw_waiting(c, img, _t, body, tr("Reading..."),
                         [tr("Card found. Keep it still"), tr("until the read finishes.")],
                         found=True)
            hints = [("ESC", tr("Exit"))]
        elif self._result is not None:
            StepTracker([tr(label) for label in _STEPS], 3).render(c, img, tracker)
            x, y, bw, _bh = body
            r = self._result
            CardGlyph(found=True, phase=anim_phase()).render(c, img, (x, y + 4, 72, 46))
            big, small = _default_font(_t.font_size_md), _default_font(_t.font_size_xs)
            tx = x + 84
            c.text((tx, y + 4), mask_pan(r.pan) if r.pan else tr("No card number"), font=big, fill=_t.accent)
            c.text((tx, y + 22), (r.name or tr("Name not shared"))[:26], font=small, fill=_t.fg)
            expiry = tr("Expires {expiry}").format(expiry=r.expiry) if r.expiry else tr("Expiry not shared")
            c.text((tx, y + 34), expiry, font=small, fill=_t.muted)
            variant = "success" if r.pan else "warning"
            msg = tr("Card read. OK saves it.") if r.pan else tr("Card answered, no number read.")
            if self._save_msg is not None:
                saved = self._save_msg[0] == tr("SAVED")
                msg = tr("Saved to your loot folder.") if saved else tr("Save failed. Try OK again.")
                variant = "success" if saved else "error"
            draw_alert(img, (x, y + 58, x + bw, y + 76), msg, draw=c, variant=variant)
            hints = [("OK", tr("Save")), ("▼", tr("Details")), ("ESC", tr("Back"))]
        else:
            hints = [("OK", tr("Retry")), ("ESC", tr("Exit"))]
        render_key_hints(c, img, hints=hints, text_color=_t.muted)

    def on_key(self, ctx: Any, key: str) -> "str | None":
        if self._detail is not None:
            if key == "OK":
                self._save()
                return None
            if not self._show_fields:
                if key in ("DOWN", "RIGHT"):
                    self._show_fields = True
                elif key == "BACK":
                    self._detail = None
                return None
            if self._detail.on_key(key) == "BACK":
                self._show_fields = False
            return None

        if key == "OK":
            if not self._reading:
                self._start_read()
            return None
        if key == "BACK":
            return "BACK"
        return None

    # -- CLI support (Track 2) ------------------------------------------------ #

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        self._ctx = ctx
        emit({"type": "line", "text": f"place bank card on reader ({_SELECT_TIMEOUT_S:.0f}s)..."})
        try:
            found = ctx.hal.nfc_apdu_select(timeout_s=_SELECT_TIMEOUT_S)
        except Exception as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"pan": None}})
            return
        if found is None:
            emit({"type": "line", "text": "error: no ISO-DEP tag found"})
            emit({"type": "result", "data": {"pan": None}})
            return
        try:
            result = read_emv(lambda apdu: ctx.hal.nfc_apdu_transceive(apdu, timeout_s=_APDU_TIMEOUT_S))
        except Exception as exc:
            emit({"type": "line", "text": f"error: {exc}"})
            emit({"type": "result", "data": {"pan": None}})
            return
        finally:
            ctx.hal.nfc_apdu_close()
        if result is None:
            emit({"type": "line", "text": "error: not an EMV card (PPSE not answered)"})
            emit({"type": "result", "data": {"pan": None}})
            return
        emit({"type": "line", "text": f"uid={found['uid']} PAN={mask_pan(result.pan)} name={result.name} "
                                       f"expiry={result.expiry} apps={[a.name for a in result.apps]}"})
        if not result.pan and result.diagnostics:
            emit({"type": "line", "text": f"why no PAN: {result.diagnostics}"})
        emit({"type": "result", "data": {"uid": found["uid"], **_result_export(result)}})
