from __future__ import annotations
import threading
import time
from typing import Any, Callable
from flint.core.i18n import N_, tr
from flint.core.prefs import PrefsStore
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import (
    WARNING, ERROR,
)
from flint.ui.primitives import draw_alert
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints, HINT_H
from pixie.keys import KEY1, KEY2
from flint.ui.theme import Theme
from pixie.screens.param_screen import ParamDef
from pixie.text_entry import open_text_entry
from pixie.widgets import ScrollableTable, StringEditor
from pixie.layout import text_row_height

# Custom flat header (title text at y=3, no gradient chrome); height derived
# from font metrics instead of a hand-picked literal (ADR-0020). Theme(), not
# pixie.tokens.TEXT_SIZE, is the source here — raw_color_guard bans tools/
# from importing raw tokens directly (Theme.font_size_xs == TEXT_SIZE["xs"]).
_HEADER_H = 3 + text_row_height(Theme().font_size_xs)
_PAD_X    = 4
_PAD_Y    = 2

_STATE_IDLE        = "idle"
_STATE_SCANNING    = "scanning"
_STATE_TARGETS     = "targets"
_STATE_INJECT      = "inject"
_STATE_UNAVAILABLE = "unavailable"


@flint_tool
class Nrf24MousejackTool:
    id       = "nrf24_mousejack"
    name     = N_("MouseJack")
    category = N_("RF")
    icon     = ""  # fa-wifi

    help_text = N_("""\
Exploits the MouseJack vulnerability in wireless mice (nRF24L01+).

The target you will inject into is always highlighted in cyan in the
list, and shown in the badge above it.

# Controls
▲▼      Select target device
OK      Inject keystrokes
5       Re-scan for devices (4 = Inject)
ESC     Exit
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="payload", label=tr('Payload'), type="string", default=""),
        ParamDef(key="target_index", label=tr('Target Index'), type="int", default=0, min=0),
    ]

    def __init__(self) -> None:
        self._beep_enabled: bool = True
        self._state     = _STATE_IDLE
        self._targets: list[dict] = []
        self._scan_stop = threading.Event()
        self._error: str | None = None
        self._table: ScrollableTable | None = None
        self._editor: StringEditor | None = None
        self._selected_idx: int = 0

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._beep_enabled = PrefsStore.beep_enabled()
        self._targets = []
        self._error = None
        self._selected_idx = 0
        self._scan_stop = threading.Event()

        if not ctx.hal.nrf24_capabilities().get("has_nrf24"):
            self._state = _STATE_UNAVAILABLE
            return

        self._state = _STATE_SCANNING
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self) -> None:
        try:
            self._ctx.hal.nrf24_scan(
                on_target=self._on_target,
                stop_flag=lambda: self._scan_stop.is_set(),
            )
        except Exception as e:
            self._error = str(e)
        finally:
            if self._state == _STATE_SCANNING:
                self._state = _STATE_TARGETS
                self._rebuild_table()

    def _on_target(self, target: dict) -> None:
        addr = target.get("address", "??")
        if not any(t["address"] == addr for t in self._targets):
            self._targets.append(target)
            self._rebuild_table()
            if self._beep_enabled:
                self._ctx.hal.sound_notify()

    def _rebuild_table(self) -> None:
        rows = [
            [t.get("device_type", "??").upper()[:5], t.get("address", "??"), str(t.get("channel", "?"))]
            for t in self._targets
        ]
        self._table = ScrollableTable(
            columns=[tr("TYPE"), tr("ADDRESS"), tr("CH")],
            rows=rows,
            col_widths=[44, 142, 24],
            selected_index=0,
        )

    def deinit(self, ctx) -> None:
        self._scan_stop.set()
        self._state = _STATE_IDLE

    def render(self, c, img, theme=None) -> None:
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm   = _default_font(_t.font_size_sm)
        font_xs   = _default_font(_t.font_size_xs)

        # Background
        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        # Header
        c.rectangle([(0, 0), (w, _HEADER_H)], fill=_t.status_bg)
        c.text((_PAD_X, 3), tr("NRF24 MOUSEJACK"), font=font_sm, fill=_t.accent)
        c.line([(0, _HEADER_H), (w, _HEADER_H)], fill=_t.muted)

        content_top    = _HEADER_H + _PAD_Y
        # ADR-0023: only _STATE_TARGETS draws the (taller) action bar below.
        content_bottom = h - (ACTION_BAR_H + 1 if self._state == _STATE_TARGETS else HINT_H + _PAD_Y)

        if self._state == _STATE_SCANNING:
            self._render_scanning(c, w, content_top, content_bottom, font_sm, _t)
        elif self._state == _STATE_TARGETS:
            self._render_targets(c, img, w, content_top, content_bottom, font_sm, font_xs, _t)
        elif self._state == _STATE_INJECT:
            self._render_inject(c, img, w, content_top, content_bottom, font_sm, font_xs, _t)
        elif self._state == _STATE_UNAVAILABLE:
            self._render_unavailable(c, img, w, content_top, content_bottom)

        # Footer
        if self._state == _STATE_SCANNING:
            render_key_hints(c, img, hints=[("ESC", tr("Stop"))], text_color=_t.muted)
        elif self._state == _STATE_TARGETS:
            render_action_bar(c, img, [tr("Inject"), tr("Rescan")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5
        elif self._state == _STATE_INJECT:
            render_key_hints(c, img, hints=[("OK", tr("Send")), ("ESC", tr("Cancel"))], text_color=_t.muted)
        else:
            render_key_hints(c, img, hints=[("ESC", tr("Exit"))], text_color=_t.muted)

    def _render_scanning(self, c, w, top, bottom, font_sm, _t) -> None:
        mid_y = top + (bottom - top) // 2 - 6
        c.text((_PAD_X, mid_y), tr("SCANNING 2.4GHz..."), font=font_sm, fill=WARNING)
        count_y = mid_y + 14
        c.text((_PAD_X, count_y), tr("Targets: {n}").format(n=len(self._targets)), font=font_sm, fill=_t.muted)
        if self._error:
            c.text((_PAD_X, count_y + 14), self._error[:40], font=font_sm, fill=ERROR)

    def _render_unavailable(self, c, img, w, top, bottom) -> None:
        draw_alert(
            img,
            (_PAD_X, top, w - _PAD_X, top + 36),
            tr("nRF24 hardware not available on this device."),
            draw=c,
            variant="warning",
        )

    def _render_targets(self, c, img, w, top, bottom, font_sm, font_xs, _t) -> None:
        if not self._targets:
            mid_y = top + (bottom - top) // 2 - 6
            c.text((_PAD_X, mid_y), tr("No targets found."), font=font_sm, fill=_t.muted)
            return

        if self._table is not None:
            # rect = (x, y, width, height)
            rect = (_PAD_X, top, w - _PAD_X * 2, bottom - top)
            self._table.render(c, img, rect)

    def _render_inject(self, c, img, w, top, bottom, font_sm, font_xs, _t) -> None:
        if self._selected_idx < len(self._targets):
            t = self._targets[self._selected_idx]
            label = f"[{t.get('device_type','?').upper()[:3]}] {t.get('address','??')} CH{t.get('channel','?')}"
            c.text((_PAD_X, top + 2), label, font=font_sm, fill=_t.accent)

        if self._editor is not None:
            # StringEditor is logic-only; render the display string manually
            display = self._editor.display
            c.text((_PAD_X, top + 16), tr("Text:"), font=font_xs, fill=_t.muted)
            c.text((_PAD_X, top + 28), display[:40], font=font_sm, fill=_t.fg)

    def is_text_editing(self, ctx) -> bool:
        return self._editor is not None

    def on_key(self, ctx, key: str) -> str | tuple | None:
        if self._state == _STATE_SCANNING:
            if key == "BACK":
                self._scan_stop.set()
                self._state = _STATE_TARGETS
                self._rebuild_table()

        elif self._state == _STATE_TARGETS:
            if key == "BACK":
                return "BACK"

            elif key in ("OK", KEY1) and self._targets:   # slot 1 mirrors OK (Inject)
                self._selected_idx = self._table.scroll_offset if self._table else 0
                push = open_text_entry(
                    tr("Payload"), "",
                    self._do_inject,
                    ctx.capabilities.has_keyboard,
                    context="MouseJack",
                )
                if push is not None:
                    return push
                self._editor = StringEditor(initial="")
                self._state = _STATE_INJECT

            elif key == KEY2:
                self._targets = []
                self._table = None
                self._error = None
                self._scan_stop = threading.Event()
                self._state = _STATE_SCANNING
                threading.Thread(target=self._scan_worker, daemon=True).start()

            elif key == "UP" and self._table:
                self._table.on_key(key)
                self._table.selected_index = self._table.scroll_offset

            elif key == "DOWN" and self._table:
                self._table.on_key(key)
                self._table.selected_index = self._table.scroll_offset

        elif self._state == _STATE_INJECT:
            if key == "BACK":
                self._state = _STATE_TARGETS
                self._editor = None

            elif key == "OK":
                self._do_inject(self._editor.value if self._editor else "")

            elif self._editor:
                self._editor.on_key(key)
        return None

    def _do_inject(self, text: str) -> None:
        if text and self._selected_idx < len(self._targets):
            target = self._targets[self._selected_idx]
            threading.Thread(
                target=self._inject_worker,
                args=(target, text),
                daemon=True,
            ).start()
        self._state = _STATE_TARGETS
        self._editor = None

    def _inject_worker(self, target: dict, text: str) -> None:
        try:
            self._ctx.hal.nrf24_inject(target=target, text=text)
        except Exception as e:
            self._error = str(e)

    # ------------------------------------------------------------------ #
    # CLI support (Track 2)                                                #
    # ------------------------------------------------------------------ #

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if self._state == _STATE_SCANNING:
            emit({"type": "line", "text": "nrf24 mousejack is already scanning"})
            return

        if not ctx.hal.nrf24_capabilities().get("has_nrf24"):
            emit({"type": "line", "text": "nRF24 hardware not available on this device"})
            emit({"type": "result", "data": {"targets": [], "injected": False}})
            return

        self._ctx = ctx
        self._targets = []
        self._error = None
        self._scan_stop = threading.Event()
        self._state = _STATE_SCANNING
        emit({"type": "line", "text": "scanning 2.4GHz for targets"})

        thread = threading.Thread(target=self._scan_worker, daemon=True)
        thread.start()

        reported = 0
        while self._state == _STATE_SCANNING and not should_stop():
            for t in self._targets[reported:]:
                emit({"type": "line",
                      "text": f"target found: {t.get('device_type', '??')} "
                              f"{t.get('address', '??')} ch{t.get('channel', '?')}"})
            reported = len(self._targets)
            time.sleep(0.5)

        if self._state == _STATE_SCANNING:
            self._scan_stop.set()
        thread.join(timeout=1.0)
        if self._state == _STATE_SCANNING:
            self._state = _STATE_TARGETS
            self._rebuild_table()

        for t in self._targets[reported:]:
            emit({"type": "line",
                  "text": f"target found: {t.get('device_type', '??')} "
                          f"{t.get('address', '??')} ch{t.get('channel', '?')}"})

        payload = str(args.get("payload", ""))
        target_index = int(args.get("target_index", 0))
        injected = False

        if payload and 0 <= target_index < len(self._targets):
            target = self._targets[target_index]
            self._error = None
            self._inject_worker(target, payload)
            injected = self._error is None
            if self._error:
                emit({"type": "line", "text": f"error: {self._error}"})

        emit({"type": "result", "data": {"targets": self._targets, "injected": injected}})
