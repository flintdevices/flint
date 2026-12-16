from __future__ import annotations
import asyncio
import socket
import threading
import time
from typing import Any, Callable
from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, WARNING, ERROR
from flint.ui.theme import Theme
from flint.web.auth import AuthManager
from flint.web.runtime import PORT_KEY, RUNTIME, configured_port, parse_port
from flint.ui.key_hints import render_key_hints, render_action_bar
from flint.ui.focus import FocusRing
from pixie.keys import KEY1, KEY2
from pixie.screens.param_screen import ParamDef
from pixie.widgets.text_input import TextInput
from pixie.widgets.select_field import SelectField
from pixie.layout import text_row_height

_FOCUS_USER = 0
_FOCUS_PASS = 1
_FOCUS_AUTO = 2
_FOCUS_PORT = 3

_AUTOSTART_KEY = "autostart"
# Field pitch: one 18px text row + 1px gap. Four fields + a status line must
# fit above the action-bar footer on the 170px display.
_ROW_PITCH = 19


@flint_tool
class WebServerTool:
    id = "web_server"
    name = N_("Web Server")
    category = N_("System")
    icon = chr(0xF120)  # fa-terminal
    help_text = N_("""\
Starts the flint web interface for browser-based control.

PORT is saved as soon as you leave the field and applies
the next time the server starts (also on autostart).

# Controls
4       Save credentials
5       Start server
OK      Stop server (while running)
ESC     Exit
""")

    cli_params: list[ParamDef] = []

    def cli_run(
        self,
        ctx: Any,
        args: dict,
        emit: Callable[[dict], None],
        should_stop: Callable[[], bool],
    ) -> None:
        if RUNTIME.running:
            emit({"type": "line", "text": "web server is already running"})
            return

        self._start_server()
        emit({"type": "line", "text": "web server starting..."})

        while not RUNTIME.running and not self._error_msg and not should_stop():
            time.sleep(0.1)

        if self._error_msg:
            emit({"type": "line", "text": f"error: {self._error_msg}"})
            emit({"type": "result", "data": {"running": False}})
            return

        if RUNTIME.running:
            emit({"type": "line", "text": f"running at http://{RUNTIME.ip}:{RUNTIME.port}"})

        while RUNTIME.running and not should_stop():
            time.sleep(0.5)

        if RUNTIME.running:
            RUNTIME.request_stop()

        emit({"type": "result", "data": {
            "running": RUNTIME.running, "ip": RUNTIME.ip, "port": RUNTIME.port,
        }})

    def __init__(self):
        self._error_msg: str = ""
        self._thread: threading.Thread | None = None
        self._auth: AuthManager | None = None  # created in init()

        self._focus = FocusRing(4)
        self._inp_user = TextInput(label=tr("USERNAME"), value="", context=tr("Web Server"))
        self._inp_pass = TextInput(label=tr("PASSWORD"), value="", mask=True, context=tr("Web Server"))
        self._sel_auto = SelectField(label=tr("AUTOSTART"), choices=[tr("OFF"), tr("ON")])
        self._inp_port = TextInput(label=tr("PORT"), value="", context=tr("Web Server"))
        self._saved_port = ""  # last persisted/effective port, as text
        self._save_msg: str = ""
        self._save_color = SUCCESS

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._auth = AuthManager(ctx.hal)
        RUNTIME.bind_status_icons(ctx.status_icons)
        # Reflect persisted state so the form never contradicts storage.
        self._inp_user.value = self._auth.username or ""
        self._sel_auto.value = tr("ON") if self._read_autostart() else tr("OFF")
        self._saved_port = str(configured_port(ctx.hal))
        self._inp_port.value = self._saved_port

    def deinit(self, ctx) -> None:
        pass

    def _read_autostart(self) -> bool:
        try:
            return self._ctx.hal.storage_get(None, self.id, _AUTOSTART_KEY) == "1"
        except Exception:
            return False

    def _set_msg(self, text: str, color: tuple[int, int, int]) -> None:
        self._save_msg = text
        self._save_color = color

    def _start_server(self) -> None:
        if RUNTIME.running or (self._thread and self._thread.is_alive()):
            self._set_msg(tr("ALREADY RUNNING"), WARNING)
            return
        if not (self._auth and self._auth.is_configured()):
            self._set_msg(tr("NOT SET: WEB SETUP ON 1ST LOGIN"), WARNING)
        self._thread = threading.Thread(target=self._run_server, daemon=True)
        self._thread.start()

    def _run_server(self) -> None:
        # Deferred imports: the registry discovers this tool, so importing the
        # server/registry at module load would be circular.
        from flint.web.server import FlintWebServer
        from flint.core.registry import Registry
        screen_cast = self._ctx.screen_cast
        remote_input = self._ctx.remote_input

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)

        if screen_cast is not None:
            screen_cast.set_loop(loop)

        try:
            reg = Registry()
            reg.discover("tools")
            srv = FlintWebServer(
                registry=reg,
                remote_input=remote_input,
                port=configured_port(self._ctx.hal),
                screen_cast=screen_cast,
                hal=self._ctx.hal,
                auth=self._auth,
            )
            loop.run_until_complete(srv.start())
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.connect(("8.8.8.8", 80))
                    ip = s.getsockname()[0]
            except OSError:
                ip = "127.0.0.1"
            self._error_msg = ""
            RUNTIME.mark_running(loop, ip, srv.port)
            try:
                loop.run_forever()
                loop.run_until_complete(srv.stop())
            finally:
                RUNTIME.mark_stopped()
        except Exception as exc:
            self._error_msg = str(exc)
        finally:
            if screen_cast is not None:
                screen_cast.set_loop(None)

    def render(self, c: ScaledDraw, img, theme=None) -> None:
        t = theme or Theme()
        y0 = t.status_bar_h + t.padding_y + 4
        font_base = _default_font(t.font_size_sm)
        font_mono = _default_font(t.font_size_xs)
        has_kb = getattr(self._ctx.capabilities, "has_keyboard", True)

        configured = bool(self._auth and self._auth.is_configured())
        cred_label = tr("CREDENTIALS: SET") if configured else tr("CREDENTIALS: NOT SET")
        cred_color = t.muted if configured else WARNING

        if RUNTIME.running:
            c.text((t.padding_x, y0), tr("STATUS: RUNNING"), fill=SUCCESS, font=font_base)
            c.text((t.padding_x, y0 + 16), tr("IP: {ip}").format(ip=RUNTIME.ip), fill=t.fg, font=font_base)
            c.text((t.padding_x, y0 + 32), tr("PORT: {port}").format(port=RUNTIME.port), fill=t.fg, font=font_base)
            c.text((t.padding_x, y0 + 52), cred_label, fill=cred_color, font=font_mono)
            render_key_hints(c, img, [("OK", tr("Stop")), ("ESC", tr("Exit"))], text_color=t.muted)
            return

        if self._error_msg:
            err = tr("ERR: {error}").format(error=self._error_msg)
            if len(err) > 48:
                err = err[:45] + "..."
            c.text((t.padding_x, y0), err, fill=ERROR, font=font_mono)
        else:
            c.text((t.padding_x, y0), tr("STATUS: STOPPED"), fill=t.muted, font=font_base)

        fy = y0 + 16
        field_w = img.width - t.padding_x * 2
        row_h = text_row_height(t.font_size_sm)  # ADR-0020

        self._inp_user.render(
            c, img,
            rect=(t.padding_x, fy, field_w, row_h),
            focused=self._focus.is_focused(_FOCUS_USER),
            has_keyboard=has_kb,
        )
        self._inp_pass.render(
            c, img,
            rect=(t.padding_x, fy + _ROW_PITCH, field_w, row_h),
            focused=self._focus.is_focused(_FOCUS_PASS),
            has_keyboard=has_kb,
        )
        self._sel_auto.render(
            c, img,
            rect=(t.padding_x, fy + _ROW_PITCH * 2, field_w, row_h),
            focused=self._focus.is_focused(_FOCUS_AUTO),
        )

        self._inp_port.render(
            c, img,
            rect=(t.padding_x, fy + _ROW_PITCH * 3, field_w, row_h),
            focused=self._focus.is_focused(_FOCUS_PORT),
            has_keyboard=has_kb,
        )

        # One status line: a fresh action message takes precedence over the
        # credentials reminder (no vertical room for both with the PORT row).
        msg_y = fy + _ROW_PITCH * 4 + 2
        if self._save_msg:
            c.text((t.padding_x, msg_y), self._save_msg, fill=self._save_color, font=font_mono)
        else:
            c.text((t.padding_x, msg_y), cred_label, fill=cred_color, font=font_mono)

        render_action_bar(
            c, img, [tr("Save"), tr("Start")],
            base_centers=self._ctx.capabilities.action_slot_centers,
            key_labels=self._ctx.capabilities.action_slot_key_labels,
        )

    def is_text_editing(self, ctx) -> bool:
        return (
            self._inp_user.is_editing()
            or self._inp_pass.is_editing()
            or self._inp_port.is_editing()
        )

    def on_key(self, ctx, key: str) -> str | tuple | None:
        if key == "BACK":
            return "BACK"

        if RUNTIME.running:
            if key == "OK":
                RUNTIME.request_stop()
            return None

        # The on-screen keyboard writes the port via callback while this screen
        # is covered, so commit any pending edit before handling the next key.
        committed = self._commit_port()

        if key == KEY1:
            self._save_credentials()
            return None
        if key == KEY2:
            self._start_server()
            return None

        if self._focus.wrap(key):
            if not committed:
                self._save_msg = ""
            return None

        idx = self._focus.index

        has_kb = getattr(ctx.capabilities, "has_keyboard", True)
        if idx == _FOCUS_USER:
            r = self._inp_user.on_key(key, has_keyboard=has_kb)
            if isinstance(r, tuple):
                return r
            if r:
                self._save_msg = ""
        elif idx == _FOCUS_PASS:
            r = self._inp_pass.on_key(key, has_keyboard=has_kb)
            if isinstance(r, tuple):
                return r
            if r:
                self._save_msg = ""
        elif idx == _FOCUS_AUTO:
            if self._sel_auto.on_key(key):
                self._persist_autostart()
        elif idx == _FOCUS_PORT:
            r = self._inp_port.on_key(key, has_keyboard=has_kb)
            if isinstance(r, tuple):
                return r
            if r:
                self._save_msg = ""
                self._commit_port()

        return None

    def _persist_autostart(self) -> None:
        value = "1" if self._sel_auto.value == tr("ON") else "0"
        self._ctx.hal.storage_set(None, self.id, _AUTOSTART_KEY, value)

    def _commit_port(self) -> bool:
        """Persist an edited port, or revert it if it is not a valid port.

        Returns True when it acted (and set a status message).
        """
        if self._inp_port.is_editing() or self._inp_port.value == self._saved_port:
            return False
        port = parse_port(self._inp_port.value)
        if port is None:
            self._inp_port.value = self._saved_port
            self._set_msg(tr("PORT: 1-65535"), ERROR)
            return True
        self._ctx.hal.storage_set(None, self.id, PORT_KEY, str(port))
        self._saved_port = self._inp_port.value = str(port)
        self._set_msg(tr("PORT SAVED"), SUCCESS)
        return True

    def _save_credentials(self) -> None:
        username = self._inp_user.value.strip()
        password = self._inp_pass.value
        if not username or not password:
            self._set_msg(tr("USER + PASS REQUIRED"), ERROR)
            return
        if self._auth:
            self._auth.set_credential(username, password)
            self._set_msg(tr("SAVED"), SUCCESS)
        else:
            self._set_msg(tr("ERROR: AUTH NOT READY"), ERROR)
