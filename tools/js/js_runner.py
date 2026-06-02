from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.display.theme import (
    VOID, BG_SECONDARY, STONE_700,
    TEXT_PRIMARY, TEXT_MUTED,
    CYAN_500, WARNING, ERROR, SUCCESS,
    load_font,
)
from flint.ui.key_hints import render_key_hints, HINT_H

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_ASSETS = Path(__file__).parent / "assets" / "scripts"

_HEADER_H = 18
_PAD_X = 4
_PAD_Y = 4
_ROW_H = 14
_MAX_OUTPUT_LINES = 200

# JS shim injected before user script runs
_JS_PRELUDE = """\
function print() {
    var parts = [];
    for (var i = 0; i < arguments.length; i++) parts.push(String(arguments[i]));
    __flint_print(parts.join(' '));
}
var console = { log: print, warn: print, error: print };
function wifiScan() { return JSON.parse(__wifiScan_raw()); }
function btScan() { return JSON.parse(__btScan_raw()); }
function wifiConnect(ssid, pwd) { return __wifiConnect_raw(String(ssid), String(pwd || '')); }
function wifiConnected() { return __wifiConnected_raw(); }
function irSend(hex, freq) { __irSend_raw(String(hex), freq !== undefined ? freq : 38000); }
function storageRead(key) { return __storageRead_raw(String(key)); }
function storageWrite(key, val) { __storageWrite_raw(String(key), String(val)); }
"""


@flint_tool
class JsRunnerTool:
    id = "js_runner"
    name = "JS Runner"
    category = "JS Interpreter"
    icon = chr(0xF121)  # fa-code

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._scripts: list[Path] = []
        self._cursor: int = 0
        self._scroll: int = 0
        self._view: str = "list"  # "list" | "output"
        self._running: bool = False
        self._output_lines: list[str] = []
        self._output_scroll: int = 0
        self._error: str | None = None
        self._current_script: str = ""
        self._lock = threading.Lock()

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._scripts = sorted(_ASSETS.glob("*.js")) if _ASSETS.exists() else []
        self._cursor = 0
        self._scroll = 0
        self._view = "list"
        self._running = False
        self._output_lines = []
        self._output_scroll = 0
        self._error = None
        self._current_script = ""

    def deinit(self, ctx: FlintContext) -> None:
        self._running = False

    def _register_hal_callables(self, qctx: Any) -> None:
        """Register HAL-backed callables into a quickjs.Context via add_callable."""
        flint_ctx = self._ctx
        hal = flint_ctx.hal if flint_ctx else None

        def _wifi_scan_raw() -> str:
            nets = hal.wifi_scan() if hal else []
            return json.dumps(nets)

        def _wifi_connect_raw(ssid: str, pwd: str) -> bool:
            if hal is None:
                return False
            try:
                hal.wifi_connect(ssid, pwd)
                return True
            except Exception:
                return False

        def _wifi_connected_raw() -> bool:
            if hal is None:
                return False
            try:
                return bool(hal.wifi_status().get("connected_ssid"))
            except Exception:
                return False

        def _bt_scan_raw() -> str:
            devices = hal.bt_scan() if hal else []
            return json.dumps(devices)

        def _ir_send_raw(pattern_hex: str, freq: int) -> None:
            if hal is None:
                return
            try:
                hal.ir_send(bytes.fromhex(pattern_hex), int(freq))
            except Exception:
                pass

        def _storage_read_raw(key: str) -> str:
            if hal is None or flint_ctx is None:
                return ""
            return hal.storage_get(flint_ctx, "js_runner", key) or ""

        def _storage_write_raw(key: str, value: str) -> None:
            if hal is None or flint_ctx is None:
                return
            hal.storage_set(flint_ctx, "js_runner", key, value)

        qctx.add_callable("__wifiScan_raw", _wifi_scan_raw)
        qctx.add_callable("__wifiConnect_raw", _wifi_connect_raw)
        qctx.add_callable("__wifiConnected_raw", _wifi_connected_raw)
        qctx.add_callable("__btScan_raw", _bt_scan_raw)
        qctx.add_callable("__irSend_raw", _ir_send_raw)
        qctx.add_callable("__storageRead_raw", _storage_read_raw)
        qctx.add_callable("__storageWrite_raw", _storage_write_raw)

    def _run_script_source(self, source: str) -> None:
        """Run JS source string in a worker thread. Non-blocking."""
        self._running = True
        with self._lock:
            self._output_lines = []
        self._error = None
        self._view = "output"
        self._output_scroll = 0
        threading.Thread(target=self._worker, args=(source,), daemon=True).start()

    def _worker(self, source: str) -> None:
        try:
            import quickjs  # type: ignore[import]
        except ImportError:
            self._output_lines.append("ERROR: quickjs not installed")
            self._output_lines.append("Run: pip install quickjs")
            self._running = False
            return

        output_buf: list[str] = []

        def flint_print(msg: object) -> None:
            output_buf.append(str(msg))
            with self._lock:
                self._output_lines = output_buf[:]

        try:
            qctx = quickjs.Context()
            qctx.add_callable("__flint_print", flint_print)
            self._register_hal_callables(qctx)
            qctx.eval(_JS_PRELUDE)
            qctx.eval(source)

        except Exception as exc:
            self._error = str(exc)
            with self._lock:
                self._output_lines.append(f"ERROR: {exc}")
        finally:
            self._running = False

    def _run_selected(self) -> None:
        if not self._scripts:
            return
        path = self._scripts[self._cursor]
        self._current_script = path.name
        source = path.read_text(encoding="utf-8")
        self._run_script_source(source)

    def on_key(self, ctx: FlintContext, key: str) -> None:
        if self._view == "list":
            self._on_key_list(key)
        else:
            self._on_key_output(key)

    def _on_key_list(self, key: str) -> None:
        n = len(self._scripts)
        if key == "UP" and self._cursor > 0:
            self._cursor -= 1
        elif key == "DOWN" and self._cursor < n - 1:
            self._cursor += 1
        elif key in ("OK", "KEY1", "TAB") and not self._running:
            self._run_selected()
        elif key == "BACK":
            pass  # shell handles navigation

    def _on_key_output(self, key: str) -> None:
        if key == "UP" and self._output_scroll > 0:
            self._output_scroll -= 1
        elif key == "DOWN":
            self._output_scroll += 1
        elif key == "BACK":
            if not self._running:
                self._view = "list"

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        w, h = img.width, img.height
        font = load_font("sm")

        draw.rectangle([(0, 0), (w, h)], fill=VOID)

        if self._view == "list":
            self._render_list(draw, img, w, h, font)
        else:
            self._render_output(draw, img, w, h, font)

    def _render_list(self, draw: ScaledDraw, img: Image.Image, w: int, h: int, font) -> None:
        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        draw.text((_PAD_X, 4), "JS RUNNER", font=font, fill=TEXT_PRIMARY)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        visible_rows = (content_bottom - content_top) // _ROW_H

        if not self._scripts:
            draw.text((_PAD_X, content_top + 4), "No .js files in assets/scripts/", font=font, fill=TEXT_MUTED)
        else:
            # Scroll cursor into view
            if self._cursor < self._scroll:
                self._scroll = self._cursor
            elif self._cursor >= self._scroll + visible_rows:
                self._scroll = self._cursor - visible_rows + 1

            for i, path in enumerate(self._scripts[self._scroll:self._scroll + visible_rows]):
                idx = self._scroll + i
                y = content_top + i * _ROW_H
                focused = idx == self._cursor
                label = path.stem
                color = CYAN_500 if focused else TEXT_PRIMARY
                if focused:
                    draw.rectangle([(0, y), (w, y + _ROW_H - 1)], fill=BG_SECONDARY)
                draw.text((_PAD_X, y + 2), label, font=font, fill=color)

        render_key_hints(draw, img, hints=[("OK", "Run"), ("▲▼", "Scroll"), ("BACK", "Exit")])

    def _render_output(self, draw: ScaledDraw, img: Image.Image, w: int, h: int, font) -> None:
        # Header
        draw.rectangle([(0, 0), (w, _HEADER_H)], fill=BG_SECONDARY)
        title = self._current_script or "JS OUTPUT"
        status_color = WARNING if self._running else (ERROR if self._error else SUCCESS)
        status = "RUN" if self._running else ("ERR" if self._error else "OK")
        draw.text((_PAD_X, 4), title[:28], font=font, fill=TEXT_PRIMARY)
        status_x = w - len(status) * 6 - _PAD_X
        draw.text((status_x, 4), status, font=font, fill=status_color)
        draw.line([(0, _HEADER_H), (w, _HEADER_H)], fill=STONE_700)

        content_top = _HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        visible_rows = (content_bottom - content_top) // _ROW_H

        with self._lock:
            lines = list(self._output_lines)
        # clamp scroll
        max_scroll = max(0, len(lines) - visible_rows)
        if self._output_scroll > max_scroll:
            self._output_scroll = max_scroll

        for i, line in enumerate(lines[self._output_scroll:self._output_scroll + visible_rows]):
            y = content_top + i * _ROW_H
            color = ERROR if line.startswith("ERROR") else TEXT_PRIMARY
            draw.text((_PAD_X, y + 1), line[:52], font=font, fill=color)

        hints: list[tuple[str, str]] = [("▲▼", "Scroll"), ("BACK", "Exit")]
        if not self._running:
            hints.insert(0, ("OK", "Re-run"))
        render_key_hints(draw, img, hints=hints)
