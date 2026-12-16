from __future__ import annotations
from flint.core.i18n import N_, ntr, tr
import threading
import time
from typing import Any, Callable

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING, ERROR
from flint.ui.theme import Theme
from flint.ui.key_hints import render_key_hints
from pixie.screens.param_screen import ParamDef


def _ssid_label(ssid: "str | None") -> str:
    return ssid if ssid else "<hidden>"


@flint_tool
class WifiScan:
    id = "wifi_scan"
    name = N_('Scan')
    category = N_('WiFi')
    icon = chr(0xF1EB)  # fa-wifi
    help_text = N_('Scans for nearby Wi-Fi access points and displays their details.\n\n# Controls\nOK      Scan\n▲▼      Scroll results\nESC     Exit\n')

    cli_params: list[ParamDef] = []

    def __init__(self):
        self._aps: list[dict] = []
        self._scanning = False
        self._error: str | None = None

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: "Callable[[dict], None]",
        should_stop: "Callable[[], bool]",
    ) -> None:
        if self._scanning:
            emit({"type": "line", "text": "wifi scan already running"})
            return

        self._ctx = ctx
        self._aps = []
        self._error = None
        self._scanning = True
        t = threading.Thread(target=self._scan_worker, daemon=True)
        t.start()
        emit({"type": "line", "text": "scanning..."})

        while self._scanning and not should_stop():
            time.sleep(0.5)

        self._scanning = False
        t.join(timeout=2.0)

        if self._error:
            emit({"type": "line", "text": f"error: {self._error}"})
        emit({"type": "result", "data": {"aps": self._aps, "error": self._error}})

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._aps = []
        self._scanning = True
        self._error = None
        t = threading.Thread(target=self._scan_worker, daemon=True)
        t.start()

    def _scan_worker(self) -> None:
        try:
            self._aps = self._ctx.hal.wifi_scan()
        except Exception as e:
            self._error = str(e)
        finally:
            self._scanning = False

    def deinit(self, ctx) -> None:
        self._scanning = False
        self._aps = []

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        t = theme or Theme()
        # Content starts below header (AppShell handles header)
        y_start = t.status_bar_h + t.padding_y + 4
        font_base = _default_font(t.font_size_sm)
        font_mono = _default_font(t.font_size_xs)

        if self._scanning:
            c.text((t.padding_x, y_start), tr('SCANNING NETWORKS...'), fill=WARNING, font=font_base)
            return

        if self._error:
            c.text((t.padding_x, y_start), tr('ERROR: {value_0}').format(value_0=self._error[:40]), fill=ERROR, font=font_base)
            return

        if not self._aps:
            c.text((t.padding_x, y_start), tr('NO NETWORKS FOUND.'), fill=t.muted, font=font_base)
            render_key_hints(c, img, [("OK", tr('Rescan'))], text_color=t.muted)
            return

        count = len(self._aps)
        c.text(
            (t.padding_x, y_start),
            ntr("FOUND {n} NETWORK:", "FOUND {n} NETWORKS:", count).format(n=count),
            fill=SUCCESS,
            font=font_base,
        )

        y = y_start + 18
        for i, ap in enumerate(self._aps[:7]):
            ssid = _ssid_label(ap.get("ssid"))[:16]
            rssi = ap.get("rssi", 0)
            sec  = ap.get("security", "?")[:4]
            c.text((t.padding_x, y), tr('{ssid:<16} {rssi:>4}dBm {sec}').format(ssid=ssid, rssi=rssi, sec=sec), fill=t.fg, font=font_mono)
            y += t.font_size_xs + 4

        render_key_hints(c, img, [("OK", tr('Rescan'))], text_color=t.muted)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"
        if key == "OK" and not self._scanning:
            self._scanning = True
            self._error = None
            t = threading.Thread(target=self._scan_worker, daemon=True)
            t.start()
        return None
