import asyncio
import json
import logging
import time
from importlib.metadata import version as pkg_version, PackageNotFoundError
from pathlib import Path
from typing import TYPE_CHECKING, Optional

logging.getLogger("websockets.server").setLevel(logging.CRITICAL)

from websockets.asyncio.server import serve, Server  # noqa: E402
from websockets.http11 import Response  # noqa: E402
from websockets.datastructures import Headers  # noqa: E402

import aiohttp.web as _aio_web  # noqa: E402

from flint.core.registry import Registry  # noqa: E402
from flint.input.remote_input import RemoteInput  # noqa: E402
from flint.web.file_api import make_file_app  # noqa: E402
from flint.web.screen_cast import ScreenCast  # noqa: E402
from flint.web.shell_pty import ShellSession  # noqa: E402

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL

INDEX_HTML = Path(__file__).parent / "index.html"
_WEB_DIR = Path(__file__).parent


class FlintWebServer:
    def __init__(
        self,
        registry: Registry,
        remote_input: RemoteInput,
        port: int = 8080,
        screen_cast: Optional[ScreenCast] = None,
        hal: "Optional[FlintHAL]" = None,
    ):
        self._registry    = registry
        self._remote      = remote_input
        self._port        = port
        self._screen_cast = screen_cast or ScreenCast()
        self._hal         = hal
        self._start_time  = time.time()
        self._server: Optional[Server] = None
        self.port: int    = port
        self._file_runner: "_aio_web.AppRunner | None" = None
        self._file_api_port: int = 0

    async def start(self) -> None:
        def _resp(content_type: str, body: bytes) -> Response:
            hdrs = Headers([
                ("Content-Type", content_type),
                ("Content-Length", str(len(body))),
                ("Connection", "close"),
            ])
            return Response(200, "OK", hdrs, body)

        def _is_ws_upgrade(request) -> bool:
            connection = request.headers.get("Connection", "")
            upgrade = request.headers.get("Upgrade", "")
            return "upgrade" in connection.lower() and upgrade.lower() == "websocket"

        _STATIC: dict[str, tuple[str, Path]] = {
            "/xterm.min.js":        ("application/javascript", _WEB_DIR / "xterm.min.js"),
            "/xterm-addon-fit.min.js": ("application/javascript", _WEB_DIR / "xterm-addon-fit.min.js"),
            "/xterm.css":           ("text/css", _WEB_DIR / "xterm.css"),
        }

        async def process_request(connection, request):
            path = request.path
            if path in ("/", "/index.html"):
                return _resp("text/html; charset=utf-8", INDEX_HTML.read_bytes())
            if path in _STATIC:
                ct, fpath = _STATIC[path]
                return _resp(ct, fpath.read_bytes())
            if path == "/api/tools":
                return _resp("application/json", json.dumps(self._tools_json()).encode())
            if path == "/api/categories":
                return _resp("application/json", json.dumps(self._registry.categories()).encode())
            if path == "/api/status":
                return _resp("application/json", json.dumps(self._status_json()).encode())
            if path == "/api/sysinfo":
                return _resp("application/json", json.dumps(self._sysinfo_json()).encode())
            if path.startswith("/ws/") and not _is_ws_upgrade(request):
                return _resp("text/plain; charset=utf-8", b"WebSocket endpoint")
            if not path.startswith("/ws/"):
                return _resp("text/plain; charset=utf-8", b"Not found")
            return None

        self._server = await serve(
            self._ws_handler, "0.0.0.0", self._port,
            process_request=process_request,
            reuse_address=True,
        )
        sockets: list = list(self._server.sockets or [])
        if sockets:
            self.port = sockets[0].getsockname()[1]

        file_app = make_file_app()
        self._file_runner = _aio_web.AppRunner(file_app)
        await self._file_runner.setup()
        site = _aio_web.TCPSite(self._file_runner, "0.0.0.0", 0)
        await site.start()
        self._file_api_port = site._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        if self._file_runner:
            await self._file_runner.cleanup()
            self._file_runner = None
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    @staticmethod
    def _parse_scale(path: str) -> int:
        import urllib.parse
        qs = urllib.parse.urlparse(path).query
        try:
            s = int(urllib.parse.parse_qs(qs).get("scale", ["1"])[0])
            return max(1, min(s, 16))
        except (ValueError, IndexError):
            return 1

    async def _ws_handler(self, ws) -> None:
        path = ws.request.path if hasattr(ws, "request") else "/"
        if path.startswith("/ws/screen"):
            scale = self._parse_scale(path)
            self._screen_cast.register(ws, scale=scale)
            try:
                async for msg in ws:
                    if isinstance(msg, str):
                        payload = msg if len(msg) == 1 else msg.strip()
                        self._remote.push(payload)
            except Exception:
                pass
            finally:
                self._screen_cast.unregister(ws)
        elif path == "/ws/shell":
            await self._ws_shell_handler(ws)
        elif path == "/ws/events":
            try:
                async for _ in ws:
                    pass
            except Exception:
                pass

    async def _ws_shell_handler(self, ws) -> None:
        import json as _json
        session = ShellSession(ws)
        cols, rows = 80, 24
        try:
            # First message may carry initial terminal size as JSON.
            try:
                first = await asyncio.wait_for(ws.__aiter__().__anext__(), timeout=2.0)
                if isinstance(first, str):
                    try:
                        meta = _json.loads(first)
                        if "cols" in meta and "rows" in meta:
                            cols = int(meta["cols"])
                            rows = int(meta["rows"])
                        else:
                            # treat as raw input after start
                            pass
                    except (ValueError, TypeError):
                        pass
            except (asyncio.TimeoutError, StopAsyncIteration):
                pass

            await session.start(cols=cols, rows=rows)

            async for msg in ws:
                if isinstance(msg, str):
                    try:
                        meta = _json.loads(msg)
                        if "cols" in meta and "rows" in meta:
                            session.resize(int(meta["cols"]), int(meta["rows"]))
                            continue
                    except (ValueError, TypeError):
                        pass
                    await session.send_input(msg.encode())
                elif isinstance(msg, bytes):
                    await session.send_input(msg)
        except Exception:
            pass
        finally:
            await session.close()

    def _tools_json(self) -> list[dict]:
        return [
            {"id": t.id, "name": t.name, "category": t.category}
            for t in self._registry.all()
        ]

    def _status_json(self) -> dict:
        try:
            ver = pkg_version("flint")
        except PackageNotFoundError:
            ver = "dev"
        return {
            "uptime": int(time.time() - self._start_time),
            "tool_count": len(self._registry.all()),
            "version": ver,
            "file_api_port": self._file_api_port,
            "home_dir": str(Path.home()),
        }

    def _sysinfo_json(self) -> dict:
        hal = self._hal
        if hal is None:
            return {}

        def _get(fn):
            try:
                return fn()
            except Exception:
                return None

        cpu_percent = _get(hal.sys_cpu_percent)
        cpu_temp    = _get(hal.sys_temp_celsius)
        mem_used    = _get(hal.sys_memory_mb)
        mem_total   = _get(hal.sys_mem_total_mb)
        mem_percent = round(mem_used / mem_total * 100, 1) if mem_used and mem_total else None
        disk        = _get(hal.sys_disk_gb)
        disk_used   = disk[0] if disk else None
        disk_total  = disk[2] if disk else None
        disk_percent = round(disk_used / disk_total * 100, 1) if disk_used is not None and disk_total else None
        load_avg    = _get(hal.sys_load_avg)
        uptime_sec  = _get(hal.sys_uptime_seconds)
        iface_ips   = _get(hal.sys_iface_ips)
        interfaces  = [{"name": n, "ip": ip} for n, ip in iface_ips] if iface_ips else []

        return {
            "cpu_percent": cpu_percent,
            "cpu_temp": cpu_temp,
            "mem_percent": mem_percent,
            "mem_used_mb": mem_used,
            "mem_total_mb": mem_total,
            "disk_percent": disk_percent,
            "disk_used_gb": disk_used,
            "disk_total_gb": disk_total,
            "load_avg": load_avg,
            "uptime": uptime_sec,
            "interfaces": interfaces,
        }

    @property
    def file_api_port(self) -> int:
        return self._file_api_port

    @property
    def screen_cast(self) -> ScreenCast:
        return self._screen_cast
