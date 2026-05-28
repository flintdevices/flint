import asyncio
import socket
import threading
from PIL import Image
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw, _default_font, DISPLAY_WIDTH, DISPLAY_HEIGHT
from flint.display.theme import THEME, SUCCESS, TEXT_MUTED


@flint_tool
class WebServerTool:
    id = "web_server"
    name = "Web Server"
    category = "System"
    icon = ""  # fa-terminal

    def __init__(self):
        self._running = False
        self._port = 8080
        self._ip = ""
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._srv = None

    def init(self, ctx) -> None:
        self._ctx = ctx

    def deinit(self, ctx) -> None:
        pass

    def _stop_server(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._running = False
        if self._ctx.screen_cast:
            self._ctx.screen_cast.set_loop(None)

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
        self._loop.run_forever()
        self._loop.run_until_complete(srv.stop())
        self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        t = THEME
        y_start = t.status_bar_h + t.padding_y + 4
        font_base = _default_font(t.font_size_sm)
        font_mono = _default_font(t.font_size_xs)

        if self._running:
            draw.text((t.padding_x, y_start), "STATUS: RUNNING", fill=SUCCESS, font=font_base)
            draw.text((t.padding_x, y_start + 20), f"IP: {self._ip}", fill=t.fg, font=font_base)
            draw.text((t.padding_x, y_start + 40), f"PORT: [{self._port}]", fill=t.fg, font=font_base)
            draw.text((t.padding_x, y_start + 60), "REMOTE ACCESS ENABLED", fill=TEXT_MUTED, font=font_mono)
        else:
            draw.text((t.padding_x, y_start), "STATUS: STOPPED", fill=TEXT_MUTED, font=font_base)
            draw.text((t.padding_x, y_start + 20), "PRESS [OK] TO START", fill=t.accent, font=font_base)

        back_text = "[OK] STOP" if self._running else "[OK] START"
        tw = draw._draw.textlength(back_text, font=font_mono)
        draw.text(
            (DISPLAY_WIDTH - tw - t.padding_x, DISPLAY_HEIGHT - t.font_size_xs - 6),
            back_text,
            fill=t.accent,
            font=font_mono,
        )

    def on_key(self, ctx, key: str) -> None:
        if key == "OK":
            if self._running:
                self._stop_server()
            else:
                self._thread = threading.Thread(target=self._run_server, daemon=True)
                self._thread.start()
