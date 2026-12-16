from __future__ import annotations
import threading
import time
from typing import Any, Callable

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import _default_font
from flint.display.theme import (
    SUCCESS, WARNING, ERROR,
)
from flint.ui.key_hints import ACTION_BAR_H, render_action_bar, render_key_hints, HINT_H
from pixie.keys import KEY1, KEY2
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ScrollableTable, ROW_H

_HEADER_H  = HEADER_H
_PAD_X     = 4
_PAD_Y     = 4
_ROW_H     = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height
_MAX_HIST  = 50

_DEFAULT_FREQ  = 915.0
_DEFAULT_SF    = 9
_DEFAULT_BW    = 125.0
_DEFAULT_CR    = 5
_DEFAULT_PWR   = 14


@flint_tool
class LoraRadioTool:
    id       = "lora_radio"
    name     = N_("LoRa Radio")
    category = N_("LoRa")
    icon     = None
    help_text = N_("""\
Point-to-point LoRa transceiver using the SX1262 module.

# Controls
OK      Transmit a test packet
5       Listen: start receiving (4 = Send)
ESC     Exit
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="mode", label=tr("Mode"), type="enum", default="receive",
                  choices=["receive", "send"]),
    ]

    def __init__(self) -> None:
        self._receiving: bool = False
        self._history: list[dict] = []
        self._scroll: int = 0
        self._error: str | None = None
        self._tx_sent: bool = False
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._freq_mhz: float = _DEFAULT_FREQ
        self._sf: int = _DEFAULT_SF
        self._bw_khz: float = _DEFAULT_BW
        self._last_rssi: int | None = None
        self._last_snr: float | None = None

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._receiving = False
        self._error = None
        self._tx_sent = False
        self._stop.clear()

    def deinit(self, ctx) -> None:
        self._stop.set()
        self._receiving = False

    def render(self, c, img, theme=None) -> None:
        from flint.ui.theme import Theme
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm   = _default_font(_t.font_size_sm)
        font_base = _default_font(_t.font_size_md)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)

        with self._lock:
            history    = list(self._history)
            scroll     = self._scroll
            error      = self._error
            receiving  = self._receiving
            tx_sent    = self._tx_sent
            last_rssi  = self._last_rssi
            last_snr   = self._last_snr

        draw_tool_header(c, img, tr("LORA RADIO"), title_color=_t.accent, bg_color=_t.status_bg)
        freq_label = f"{self._freq_mhz:.1f}MHz  SF{self._sf}  BW{int(self._bw_khz)}"
        c.text((w - 110, 4), freq_label, font=font_sm, fill=_t.accent)

        content_top    = _HEADER_H + _PAD_Y
        # ADR-0023: the action bar is drawn only while not receiving.
        content_bottom = h - (HINT_H + _PAD_Y if receiving else ACTION_BAR_H + 1)

        # Status row
        status_y = content_top + 2
        if error:
            c.text((_PAD_X, status_y), tr("ERR: {err}").format(err=error[:42]), font=font_base, fill=ERROR)
        elif receiving:
            c.text((_PAD_X, status_y), tr("Listening..."), font=font_base, fill=WARNING)
        elif tx_sent:
            c.text((_PAD_X, status_y), tr("Sent."), font=font_base, fill=SUCCESS)
        elif last_rssi is not None:
            snr_str = f"{last_snr:.1f}" if last_snr is not None else "?"
            c.text(
                (_PAD_X, status_y),
                tr("RSSI {rssi}dBm  SNR {snr}dB").format(rssi=last_rssi, snr=snr_str),
                font=font_base, fill=SUCCESS,
            )
        else:
            c.text((_PAD_X, status_y), tr("Ready. OK=TX  TAB=RX"), font=font_base, fill=_t.muted)

        # Message history table
        table_top = status_y + _ROW_H + 2
        if history:
            visible_h = content_bottom - table_top
            rows_visible = max(1, visible_h // _ROW_H)
            start = max(0, len(history) - rows_visible - scroll)
            end   = min(len(history), start + rows_visible)
            visible = history[start:end]

            col_headers = [tr("PAYLOAD"),       tr("RSSI"), tr("SNR")]
            col_widths  = [w - 4 - 52 - 40,    52,      40]
            rows_data: list[list[str]] = []
            for pkt in visible:
                hex_str = pkt["payload"].hex().upper()[:22]
                rows_data.append([hex_str, str(pkt["rssi"]), f"{pkt['snr']:.1f}"])

            table = ScrollableTable(columns=col_headers, col_widths=col_widths, rows=rows_data)
            table.render(c, img, (0, table_top, w, content_bottom - table_top))
        else:
            c.text((_PAD_X, table_top + 4), tr("No messages."), font=font_base, fill=_t.muted)

        # Key hints
        if self._receiving:
            render_key_hints(c, img, hints=[("ESC", tr("Stop"))], text_color=_t.muted)
        else:
            render_action_bar(c, img, [tr("Send"), tr("Listen")], base_centers=self._ctx.capabilities.action_slot_centers, key_labels=self._ctx.capabilities.action_slot_key_labels)   # keys 4, 5

    def on_key(self, ctx, key: str) -> str | None:
        if key == KEY1:                 # slot 1 mirrors OK (Send) — ADR-0022
            key = "OK"
        if key == KEY2 and not self._receiving:
            self._error = None
            self._tx_sent = False
            self._stop.clear()
            self._receiving = True
            threading.Thread(target=self._rx_worker, daemon=True).start()
            return None

        if key == "OK" and not self._receiving:
            self._error = None
            self._tx_sent = False
            threading.Thread(target=self._tx_worker, daemon=True).start()
            return None

        if key == "BACK":
            self._stop.set()
            self._receiving = False
            return "BACK"

        if key == "DOWN":
            with self._lock:
                self._scroll = max(0, self._scroll - 1)
        elif key == "UP":
            with self._lock:
                self._scroll = min(len(self._history), self._scroll + 1)
        return None

    def _rx_worker(self) -> None:
        try:
            caps = self._ctx.hal.lora_capabilities()
            if not caps.get("has_lora"):
                self._error = tr("No LoRa hardware")
                return

            self._ctx.hal.lora_configure(
                self._freq_mhz, sf=self._sf, bw_khz=self._bw_khz,
                cr=_DEFAULT_CR, tx_power=_DEFAULT_PWR,
            )

            while not self._stop.is_set():
                pkt = self._ctx.hal.lora_receive(timeout_s=2.0)
                if self._stop.is_set():
                    break
                if pkt is None:
                    continue
                with self._lock:
                    self._last_rssi = pkt["rssi"]
                    self._last_snr  = pkt["snr"]
                    if len(self._history) >= _MAX_HIST:
                        self._history.pop(0)
                    self._history.append(pkt)
                    self._scroll = 0
        except Exception as exc:
            self._error = str(exc)[:48]
        finally:
            self._receiving = False

    def _tx_worker(self) -> None:
        try:
            caps = self._ctx.hal.lora_capabilities()
            if not caps.get("has_lora"):
                self._error = tr("No LoRa hardware")
                return
            self._ctx.hal.lora_configure(
                self._freq_mhz, sf=self._sf, bw_khz=self._bw_khz,
                cr=_DEFAULT_CR, tx_power=_DEFAULT_PWR,
            )
            self._ctx.hal.lora_send(b"FLINT")
            self._tx_sent = True
        except Exception as exc:
            self._error = str(exc)[:48]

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
        if self._receiving:
            emit({"type": "line", "text": "lora radio is already running"})
            return

        self._ctx = ctx
        mode = str(args.get("mode", "receive"))

        if mode == "send":
            self._error = None
            self._tx_sent = False
            self._tx_worker()
            if self._error:
                emit({"type": "line", "text": f"error: {self._error}"})
            emit({"type": "result", "data": {"sent": self._tx_sent}})
            return

        self._error = None
        self._tx_sent = False
        self._stop.clear()
        self._receiving = True
        emit({"type": "line", "text": f"listening at {self._freq_mhz:.1f}MHz SF{self._sf}"})

        thread = threading.Thread(target=self._rx_worker, daemon=True)
        thread.start()

        reported = 0
        while self._receiving and not should_stop():
            with self._lock:
                history = list(self._history)
            for pkt in history[reported:]:
                emit({"type": "line",
                      "text": f"rx: {pkt['payload'].hex()} rssi={pkt['rssi']} snr={pkt['snr']}"})
            reported = len(history)
            time.sleep(0.5)

        self._stop.set()
        thread.join(timeout=1.0)
        self._receiving = False

        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})

        with self._lock:
            history = list(self._history)
        emit({"type": "result", "data": {"history": [
            {"payload": p["payload"].hex(), "rssi": p["rssi"], "snr": p["snr"]}
            for p in history
        ]}})
