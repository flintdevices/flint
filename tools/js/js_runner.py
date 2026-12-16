from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable


from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import (
    WARNING, ERROR, SUCCESS,
)
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.param_screen import ParamDef
from pixie.widgets import ROW_H
from flint.ui.theme import Theme

if TYPE_CHECKING:
    from flint.core.context import FlintContext

_PAD_X = 4
_PAD_Y = 4
_ROW_H = ROW_H  # ADR-0020: tracks pixie.widgets.scrollable_table's row height
_MAX_OUTPUT_LINES = 200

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
    name = N_("JS Runner")
    category = N_("JS Interpreter")
    icon = chr(0xF121)  # fa-code
    help_text = N_("""\
Runs JavaScript payloads via a Ducky-style HID attack.

# Controls
OK      Run selected script
▲▼      Navigate scripts
ESC     Exit
""")

    cli_params: list[ParamDef] = [
        ParamDef(key="path", label=tr("Script path"), type="string", default=""),
        ParamDef(key="script", label=tr("Inline script"), type="string", default=""),
    ]

    def __init__(self) -> None:
        self._ctx: FlintContext | None = None
        self._running: bool = False
        self._output_lines: list[str] = []
        self._output_scroll: int = 0
        self._error: str | None = None
        self._current_script: str = ""
        self._last_source: str = ""
        self._lock = threading.Lock()
        self._browser: FileBrowserScreen | None = None
        self._browser_requested: bool = False

    def cli_run(
        self,
        ctx: FlintContext,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        path_str = str(args.get("path") or "").strip()
        script = str(args.get("script") or "")

        if path_str:
            path = Path(path_str).expanduser()
            try:
                source = path.read_text(encoding="utf-8")
            except OSError as exc:
                emit({"type": "line", "text": f"error reading {path}: {exc}"})
                emit({"type": "result", "data": {"error": str(exc)}})
                return
            script_name = path.name
        elif script:
            source = script
            script_name = "<inline>"
        else:
            emit({"type": "line", "text": "no script or path provided"})
            emit({"type": "result", "data": {"error": "missing script"}})
            return

        self._current_script = script_name
        self._last_source = source
        self._run_script_source(source)

        reported = 0
        stopped = False
        while self._running:
            with self._lock:
                lines = list(self._output_lines)
            for line in lines[reported:]:
                emit({"type": "line", "text": line})
            reported = len(lines)
            if should_stop():
                stopped = True
                break
            time.sleep(0.02)

        if stopped:
            emit({"type": "line",
                  "text": "stop requested — script continues in background "
                          "(quickjs eval cannot be interrupted mid-run)"})

        with self._lock:
            lines = list(self._output_lines)
        for line in lines[reported:]:
            emit({"type": "line", "text": line})

        emit({"type": "result", "data": {
            "script": script_name,
            "output": lines,
            "error": self._error,
            "running": self._running,
        }})

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._running = False
        self._output_lines = []
        self._output_scroll = 0
        self._error = None
        self._current_script = ""
        self._browser = None
        self._browser_requested = True

    def deinit(self, ctx: FlintContext) -> None:
        self._running = False

    def _get_browser(self) -> FileBrowserScreen:
        if self._browser is None:
            self._browser = FileBrowserScreen(
                root=Path.home(),
                on_select=self._on_script_selected,
                mode="file",
                filter=".js",
                title=tr("JS RUNNER"),
            )
        return self._browser

    def _on_script_selected(self, path: Path) -> None:
        self._browser_requested = False
        self._browser = None
        self._current_script = path.name
        source = path.read_text(encoding="utf-8")
        self._last_source = source
        self._run_script_source(source)

    def _register_hal_callables(self, qctx: Any) -> None:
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
        self._running = True
        with self._lock:
            self._output_lines = []
        self._error = None
        self._output_scroll = 0
        threading.Thread(target=self._worker, args=(source,), daemon=True).start()

    def _worker(self, source: str) -> None:
        try:
            import quickjs  # type: ignore[import]
        except ImportError:
            self._output_lines.append(tr("ERROR: quickjs not installed"))
            self._output_lines.append(tr("Run: pip install quickjs"))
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

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._browser_requested:
            result = self._get_browser().on_key(key)
            if result == "BACK":
                return "BACK"
            return None
        if key == "OK" and self._last_source and not self._running:
            self._run_script_source(self._last_source)
        elif key == "UP" and self._output_scroll > 0:
            self._output_scroll -= 1
        elif key == "DOWN":
            self._output_scroll += 1
        return None

    def render(self, c: ScaledDraw, img, theme: Theme | None = None) -> None:
        _t = theme or Theme()
        if self._browser_requested:
            self._get_browser().render(c, img, _t)
            return
        w, h = img.width, img.height
        font = _default_font(_t.font_size_sm)

        c.rectangle([(0, 0), (w, h)], fill=_t.bg)
        self._render_output(c, img, w, h, font, _t)

    def _render_output(self, c: ScaledDraw, img, w: int, h: int, font, _t: Theme) -> None:
        title = self._current_script or tr("JS OUTPUT")
        status_color = WARNING if self._running else (ERROR if self._error else SUCCESS)
        status = tr("RUN") if self._running else (tr("ERR") if self._error else tr("OK"))
        draw_tool_header(c, img, title[:28])
        # Measured against the live font instead of a flat "6px per char"
        # guess (ADR-0020).
        try:
            status_w = int(c.textlength(status, font=font))
        except Exception:
            status_w = len(status) * 6
        status_x = w - status_w - _PAD_X
        c.text((status_x, 4), status, font=font, fill=status_color)

        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        visible_rows = (content_bottom - content_top) // _ROW_H

        with self._lock:
            lines = list(self._output_lines)
        max_scroll = max(0, len(lines) - visible_rows)
        if self._output_scroll > max_scroll:
            self._output_scroll = max_scroll

        for i, line in enumerate(lines[self._output_scroll:self._output_scroll + visible_rows]):
            y = content_top + i * _ROW_H
            color = ERROR if line.startswith("ERROR") else _t.fg
            c.text((_PAD_X, y + 1), line[:52], font=font, fill=color)

        hints: list[tuple[str, str]] = [("▲▼", tr("Scroll")), ("OK", tr("Re-run")), ("ESC", tr("Exit"))]
        render_key_hints(c, img, hints=hints, text_color=_t.muted)
