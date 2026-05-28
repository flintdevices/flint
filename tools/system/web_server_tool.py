import asyncio
import threading
from PIL import Image
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw


@flint_tool
class WebServerTool:
    id = "web_server"
    name = "Web Server"
    category = "System"
    icon = None

    def __init__(self):
        self._running = False
        self._port = 8080
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None

    def init(self, ctx) -> None:
        self._ctx = ctx

    def deinit(self, ctx) -> None:
        self._stop_server()

    def _stop_server(self) -> None:
        if self._loop and self._running:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._running = False

    def _run_server(self) -> None:
        from flint.web.server import FlintWebServer
        from flint.input.remote_input import RemoteInput
        from flint.core.registry import Registry
        reg = Registry()
        reg.discover("tools")
        remote = RemoteInput()
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        srv = FlintWebServer(registry=reg, remote_input=remote, port=self._port)
        self._loop.run_until_complete(srv.start())
        self._running = True
        self._loop.run_forever()
        self._loop.run_until_complete(srv.stop())
        self._running = False

    def render(self, draw: ScaledDraw, img: Image.Image) -> None:
        draw.rectangle([0, 0, img.width, img.height], fill=(5, 20, 5))
        draw.text((4, 4), "Web Server", fill=(100, 255, 100))
        if self._running:
            draw.text((4, 24), f"Running on port {self._port}", fill=(180, 255, 180))
            draw.text((4, 44), "Open browser to access UI", fill=(200, 200, 200))
            draw.text((4, 148), "OK=stop  BACK=exit", fill=(120, 120, 120))
        else:
            draw.text((4, 24), "Web server stopped", fill=(180, 180, 180))
            draw.text((4, 148), "OK=start  BACK=exit", fill=(120, 120, 120))

    def on_key(self, ctx, key: str) -> None:
        if key == "OK":
            if self._running:
                self._stop_server()
            else:
                self._thread = threading.Thread(target=self._run_server, daemon=True)
                self._thread.start()
