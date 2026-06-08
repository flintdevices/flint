import asyncio
import socket
import threading
from PIL import Image
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font
from flint.display.theme import SUCCESS, TEXT_MUTED, CYAN_500
from flint.ui.key_hints import render_key_hints
from flint.ui.focus import FocusRing
from flint.ui.widgets.text_input import TextInput
from flint.ui.widgets.button import Button

_FOCUS_USER = 0
_FOCUS_PASS = 1
_FOCUS_SAVE = 2


@flint_tool
class WebServerTool:
    id = "web_server"
    name = "Web Server"
    category = "System"
    icon = chr(0xF120)  # fa-terminal

    def __init__(self):
        self._running = False
        self._port = 8080
        self._ip = ""
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._auth = None  # AuthManager, created in init()

        self._focus = FocusRing(3)
        self._inp_user = TextInput(label="USERNAME", value="")
        self._inp_pass = TextInput(label="PASSWORD", value="")
        self._btn_save = Button(label="SAVE")
        self._save_msg: str = ""

    def init(self, ctx) -> None:
        self._ctx = ctx
        from flint.web.auth import AuthManager
        self._auth = AuthManager(ctx.hal)

    def deinit(self, ctx) -> None:
        pass

    _STATUS_ICON = chr(0xF0AC)  # fa-globe

    def _stop_server(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._running = False
        if self._ctx.screen_cast:
            self._ctx.screen_cast.set_loop(None)
        try:
            self._ctx.status_icons.remove(self._STATUS_ICON)
        except ValueError:
            pass

    def _run_server(self) -> None:
        from flint.web.server import FlintWebServer
        from flint.core.registry import Registry
        screen_cast = self._ctx.screen_cast
        remote_input = self._ctx.remote_input

        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        if screen_cast is not None:
            screen_cast.set_loop(self._loop)

        reg = Registry()
        reg.discover("tools")
        srv = FlintWebServer(
            registry=reg,
            remote_input=remote_input,
            port=self._port,
            screen_cast=screen_cast,
            hal=self._ctx.hal,
            auth=self._auth,
        )

        self._loop.run_until_complete(srv.start())
        self._port = srv.port
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                self._ip = s.getsockname()[0]
        except OSError:
            self._ip = "127.0.0.1"
        self._running = True
        if self._STATUS_ICON not in self._ctx.status_icons:
            self._ctx.status_icons.append(self._STATUS_ICON)
        self._loop.run_forever()
        self._loop.run_until_complete(srv.stop())
        self._running = False
        try:
            self._ctx.status_icons.remove(self._STATUS_ICON)
        except ValueError:
            pass

    def render(self, draw: ScaledDraw, img: Image.Image, theme=None) -> None:
        t = theme
        y = t.status_bar_h + t.padding_y + 4
        font_base = _default_font(t.font_size_sm)
        font_mono = _default_font(t.font_size_xs)
        has_kb = getattr(self._ctx.capabilities, "has_keyboard", True)

        if self._running:
            draw.text((t.padding_x, y), "STATUS: RUNNING", fill=SUCCESS, font=font_base)
            draw.text((t.padding_x, y + 20), f"IP: {self._ip}", fill=t.fg, font=font_base)
            draw.text((t.padding_x, y + 40), f"PORT: [{self._port}]", fill=t.fg, font=font_base)
            cred_label = "CREDENTIALS: SET" if self._auth and self._auth.is_configured() else "CREDENTIALS: NOT SET"
            draw.text((t.padding_x, y + 60), cred_label, fill=TEXT_MUTED, font=font_mono)
            render_key_hints(draw, img, [("OK", "Stop")])
        else:
            draw.text((t.padding_x, y), "STATUS: STOPPED", fill=TEXT_MUTED, font=font_base)
            y += 20

            field_w = img.width - t.padding_x * 2
            row_h = 18

            self._inp_user.render(
                draw, img,
                rect=(t.padding_x, y, field_w, row_h),
                focused=self._focus.is_focused(_FOCUS_USER),
                has_keyboard=has_kb,
            )

            # Render password as masked value when not editing
            orig_val = self._inp_pass.value
            if not self._inp_pass.is_editing():
                self._inp_pass.value = "*" * len(orig_val)
            self._inp_pass.render(
                draw, img,
                rect=(t.padding_x, y + 22, field_w, row_h),
                focused=self._focus.is_focused(_FOCUS_PASS),
                has_keyboard=has_kb,
            )
            self._inp_pass.value = orig_val

            btn_w = 60
            btn_x = t.padding_x + (field_w - btn_w) // 2
            self._btn_save.render(
                draw, img,
                rect=(btn_x, y + 46, btn_w, 16),
                focused=self._focus.is_focused(_FOCUS_SAVE),
            )

            if self._save_msg:
                draw.text((t.padding_x, y + 68), self._save_msg, fill=CYAN_500, font=font_mono)

            cred_label = "CREDENTIALS: SET" if self._auth and self._auth.is_configured() else "CREDENTIALS: NOT SET"
            draw.text((t.padding_x, y + 84), cred_label, fill=TEXT_MUTED, font=font_mono)
            draw.text((t.padding_x, y + 100), "PRESS [OK] TO START", fill=t.accent, font=font_base)

            render_key_hints(draw, img, [("OK", "Start / Select"), ("UP/DN", "Focus")])

    def on_key(self, ctx, key: str) -> str | None:
        if key == "BACK":
            return "BACK"

        if self._running:
            if key == "OK":
                self._stop_server()
            return None

        if self._focus.wrap(key):
            return None

        idx = self._focus.index
        if idx == _FOCUS_USER:
            self._inp_user.on_key(key, has_keyboard=getattr(ctx.capabilities, "has_keyboard", True))
        elif idx == _FOCUS_PASS:
            self._inp_pass.on_key(key, has_keyboard=getattr(ctx.capabilities, "has_keyboard", True))
        elif idx == _FOCUS_SAVE:
            if self._btn_save.on_key(key):
                self._save_credentials()
        else:
            if key == "OK":
                self._thread = threading.Thread(target=self._run_server, daemon=True)
                self._thread.start()

        return None

    def _save_credentials(self) -> None:
        username = self._inp_user.value.strip()
        password = self._inp_pass.value
        if not username or not password:
            self._save_msg = "USERNAME AND PASSWORD REQUIRED"
            return
        if self._auth:
            self._auth.set_credential(username, password)
            self._save_msg = "SAVED"
        else:
            self._save_msg = "ERROR: AUTH NOT READY"
