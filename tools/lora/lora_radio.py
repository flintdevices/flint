import threading
from PIL import Image

from flint.core.tool import flint_tool
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_MUTED, TEXT_ACCENT,
    SUCCESS, WARNING, ERROR,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.widgets import ScrollableTable

_HEADER_H  = 18
_PAD_X     = 4
_PAD_Y     = 4
_ROW_H     = 14
_MAX_HIST  = 50

_DEFAULT_FREQ  = 915.0
_DEFAULT_SF    = 9
_DEFAULT_BW    = 125.0
_DEFAULT_CR    = 5
_DEFAULT_PWR   = 14


@flint_tool
class LoraRadioTool:
    id       = "lora_radio"
    name     = "LoRa Radio"
    category = "LoRa"
    icon     = ""  # fa-wifi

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

    def render(self, draw, img: Image.Image, theme=None) -> None:
        from flint.ui.theme import Theme  # deferred: avoids display→ui circular import
        _t = theme or Theme()
        w, h = img.width, img.height
        font_sm   = load_font("sm")
        font_base = load_font("base")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        with self._lock:
            history    = list(self._history)
            scroll     = self._scroll
            error      = self._error
            receiving  = self._receiving
            tx_sent    = self._tx_sent
            last_rssi  = self._last_rssi
            last_snr   = self._last_snr

        # Header bar
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), "LORA RADIO", font=font_sm, fill=TEXT_PRIMARY)
        freq_label = f"{self._freq_mhz:.1f}MHz  SF{self._sf}  BW{int(self._bw_khz)}"
        draw.text((w - 110, 4), freq_label, font=font_sm, fill=TEXT_ACCENT)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top    = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y

        # Status row
        status_y = content_top + 2
        if error:
            draw.text((_PAD_X, status_y), f"ERR: {error[:42]}", font=font_base, fill=ERROR)
        elif receiving:
            draw.text((_PAD_X, status_y), "Listening...", font=font_base, fill=WARNING)
        elif tx_sent:
            draw.text((_PAD_X, status_y), "Sent.", font=font_base, fill=SUCCESS)
        elif last_rssi is not None:
            snr_str = f"{last_snr:.1f}" if last_snr is not None else "?"
            draw.text(
                (_PAD_X, status_y),
                f"RSSI {last_rssi}dBm  SNR {snr_str}dB",
                font=font_base, fill=SUCCESS,
            )
        else:
            draw.text((_PAD_X, status_y), "Ready. TAB=RX  OK=TX", font=font_base, fill=TEXT_MUTED)

        # Message history table
        table_top = status_y + _ROW_H + 2
        if history:
            visible_h = content_bottom - table_top
            rows_visible = max(1, visible_h // _ROW_H)
            start = max(0, len(history) - rows_visible - scroll)
            end   = min(len(history), start + rows_visible)
            visible = history[start:end]

            col_headers = ["PAYLOAD",          "RSSI", "SNR"]
            col_widths  = [w - 4 - 52 - 40,    52,      40]
            rows_data: list[list[str]] = []
            for pkt in visible:
                hex_str = pkt["payload"].hex().upper()[:22]
                rows_data.append([hex_str, str(pkt["rssi"]), f"{pkt['snr']:.1f}"])

            table = ScrollableTable(columns=col_headers, col_widths=col_widths, rows=rows_data)
            table.render(draw, img, (0, table_top, w, content_bottom - table_top))
        else:
            draw.text((_PAD_X, table_top + 4), "No messages.", font=font_base, fill=TEXT_MUTED)

        # Key hints
        if self._receiving:
            render_key_hints(draw, img, hints=[("BACK", "Stop")])
        else:
            render_key_hints(draw, img, hints=[
                ("TAB", "Receive"),
                ("OK",  "Send"),
                ("BACK", "Exit"),
            ])

    def on_key(self, ctx, key: str) -> None:
        if key in ("KEY1", "TAB") and not self._receiving:
            self._error = None
            self._tx_sent = False
            self._stop.clear()
            self._receiving = True
            threading.Thread(target=self._rx_worker, daemon=True).start()
            return

        if key == "OK" and not self._receiving:
            self._error = None
            self._tx_sent = False
            threading.Thread(target=self._tx_worker, daemon=True).start()
            return

        if key == "BACK":
            self._stop.set()
            self._receiving = False
            return

        if key == "DOWN":
            with self._lock:
                self._scroll = max(0, self._scroll - 1)
        elif key == "UP":
            with self._lock:
                self._scroll = min(len(self._history), self._scroll + 1)

    def _rx_worker(self) -> None:
        try:
            caps = self._ctx.hal.lora_capabilities()
            if not caps.get("has_lora"):
                self._error = "No LoRa hardware"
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
                self._error = "No LoRa hardware"
                return
            self._ctx.hal.lora_configure(
                self._freq_mhz, sf=self._sf, bw_khz=self._bw_khz,
                cr=_DEFAULT_CR, tx_power=_DEFAULT_PWR,
            )
            self._ctx.hal.lora_send(b"FLINT")
            self._tx_sent = True
        except Exception as exc:
            self._error = str(exc)[:48]
