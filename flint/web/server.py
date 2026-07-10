import asyncio
import json
import logging
import time
import urllib.parse
from importlib.metadata import version as pkg_version, PackageNotFoundError
from pathlib import Path
from typing import TYPE_CHECKING, Optional

logging.getLogger("websockets.server").setLevel(logging.WARNING)

from websockets.asyncio.server import serve, Server  # noqa: E402
from websockets.http11 import Response  # noqa: E402
from websockets.datastructures import Headers  # noqa: E402

import aiohttp.web as _aio_web  # noqa: E402

from flint.core.registry import Registry  # noqa: E402
from flint.input.remote_input import RemoteInput  # noqa: E402
from flint.web.cli_api import CliDispatcher, CliSession  # noqa: E402
from flint.web.file_api import make_file_app  # noqa: E402
from flint.web.screen_cast import ScreenCast  # noqa: E402
from flint.web.terminal import ShellSession  # noqa: E402

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL
    from flint.web.auth import AuthManager

_STATIC_DIR = Path(__file__).parent / "static"

INDEX_HTML = _STATIC_DIR / "index.html"
LOGIN_HTML = _STATIC_DIR / "login.html"

_STATIC: dict[str, tuple[str, Path]] = {
    "/xterm.min.js":           ("application/javascript", _STATIC_DIR / "xterm.min.js"),
    "/xterm-addon-fit.min.js": ("application/javascript", _STATIC_DIR / "xterm-addon-fit.min.js"),
    "/xterm.css":              ("text/css",               _STATIC_DIR / "xterm.css"),
    "/app.css":                ("text/css",               _STATIC_DIR / "app.css"),
    "/app.js":                 ("application/javascript", _STATIC_DIR / "app.js"),
}


def _resp(status: int, reason: str, content_type: str, body: bytes) -> Response:
    hdrs = Headers([
        ("Content-Type", content_type),
        ("Content-Length", str(len(body))),
        ("Connection", "close"),
    ])
    return Response(status, reason, hdrs, body)


def _ok(content_type: str, body: bytes) -> Response:
    return _resp(200, "OK", content_type, body)


def _json_resp(status: int, reason: str, payload: dict) -> Response:
    return _resp(status, reason, "application/json", json.dumps(payload).encode())


def _redirect(location: str) -> Response:
    hdrs = Headers([("Location", location), ("Content-Length", "0"), ("Connection", "close")])
    return Response(302, "Found", hdrs, b"")


def _extract_token(request) -> str | None:
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        return auth[7:]
    cookie = request.headers.get("Cookie", "")
    for part in cookie.split(";"):
        part = part.strip()
        if part.startswith("session="):
            return part[8:]
    return None


def _token_from_qs(path: str) -> str | None:
    qs = urllib.parse.urlparse(path).query
    return urllib.parse.parse_qs(qs).get("token", [None])[0]


def _add_auth_routes(app: "_aio_web.Application", auth: "AuthManager") -> None:
    """Add /api/auth/* POST routes to an existing aiohttp application."""
    from flint.web.auth import RateLimitError

    async def handle_setup(request: "_aio_web.Request") -> "_aio_web.Response":
        if auth.is_configured():
            return _aio_web.Response(
                status=409, content_type="application/json",
                body=json.dumps({"error": "already_configured"}).encode(),
            )
        try:
            body = await request.json()
            username = str(body["username"]).strip()
            password = str(body["password"])
        except Exception:
            return _aio_web.Response(
                status=400, content_type="application/json",
                body=json.dumps({"error": "invalid_body"}).encode(),
            )
        if not username or not password:
            return _aio_web.Response(
                status=400, content_type="application/json",
                body=json.dumps({"error": "invalid_body"}).encode(),
            )
        auth.set_credential(username, password)
        token = auth.verify_credential("setup", username, password)
        return _aio_web.Response(
            status=201, content_type="application/json",
            body=json.dumps({"token": token}).encode(),
        )

    async def handle_login(request: "_aio_web.Request") -> "_aio_web.Response":
        if not auth.is_configured():
            return _aio_web.Response(
                status=403, content_type="application/json",
                body=json.dumps({"error": "setup_required"}).encode(),
            )
        try:
            body = await request.json()
            username = str(body["username"])
            password = str(body["password"])
        except Exception:
            return _aio_web.Response(
                status=400, content_type="application/json",
                body=json.dumps({"error": "invalid_body"}).encode(),
            )
        ip = request.remote or "unknown"
        try:
            token = auth.verify_credential(ip, username, password)
        except RateLimitError as e:
            return _aio_web.Response(
                status=429, content_type="application/json",
                body=json.dumps({"error": "rate_limited", "retry_after": e.retry_after}).encode(),
            )
        if token is None:
            return _aio_web.Response(
                status=401, content_type="application/json",
                body=json.dumps({"error": "invalid_credentials"}).encode(),
            )
        return _aio_web.Response(
            status=200, content_type="application/json",
            body=json.dumps({"token": token}).encode(),
        )

    async def handle_logout(request: "_aio_web.Request") -> "_aio_web.Response":
        auth_header = request.headers.get("Authorization", "")
        token = auth_header[7:] if auth_header.startswith("Bearer ") else None
        if token:
            auth.revoke_token(token)
        return _aio_web.Response(status=204)

    app.router.add_post("/api/auth/setup", handle_setup)
    app.router.add_post("/api/auth/login", handle_login)
    app.router.add_post("/api/auth/logout", handle_logout)


class FlintWebServer:
    def __init__(
        self,
        registry: Registry,
        remote_input: RemoteInput,
        port: int = 8080,
        screen_cast: Optional[ScreenCast] = None,
        hal: "Optional[FlintHAL]" = None,
        auth: "Optional[AuthManager]" = None,
    ):
        self._registry    = registry
        self._remote      = remote_input
        self._port        = port
        self._screen_cast = screen_cast or ScreenCast()
        self._hal         = hal
        self._auth        = auth
        self._start_time  = time.time()
        self._server: Optional[Server] = None
        self.port: int    = port
        self._file_runner: "_aio_web.AppRunner | None" = None
        self._file_api_port: int = 0
        self._cli_dispatcher: "CliDispatcher | None" = None

    def _get_cli_dispatcher(self) -> "CliDispatcher":
        assert self._hal is not None, "CliDispatcher requires a HAL"
        if self._cli_dispatcher is None:
            from flint.core.context import FlintContext
            ctx = FlintContext(hal=self._hal, registry=self._registry)
            self._cli_dispatcher = CliDispatcher(self._registry, ctx)
        return self._cli_dispatcher

    async def start(self) -> None:
        def _is_ws_upgrade(request) -> bool:
            connection = request.headers.get("Connection", "")
            upgrade = request.headers.get("Upgrade", "")
            return "upgrade" in connection.lower() and upgrade.lower() == "websocket"

        def _client_ip(connection) -> str:
            try:
                return connection.socket.getpeername()[0]
            except Exception:
                return "unknown"

        async def process_request(connection, request):
            path = request.path
            base_path = urllib.parse.urlparse(path).path

            # ── Static assets (always public) ──────────────────────────────
            if base_path in _STATIC:
                ct, fpath = _STATIC[base_path]
                return _ok(ct, fpath.read_bytes())

            if base_path == "/login.html":
                return _ok("text/html; charset=utf-8", LOGIN_HTML.read_bytes())

            # ── Public: auth POST endpoints live on the aiohttp app (this WS
            #    server can't read POST bodies). Tell the login page which port
            #    to target. Must stay before the auth gate so login is reachable.
            if base_path == "/api/auth/port":
                return _ok("application/json", json.dumps({"port": self._file_api_port}).encode())

            # ── CodeGotchi install: always public (needs curl|bash compat)
            if base_path in ("/codegotchi/", "/codegotchi"):
                from flint.web.codegotchi import install_html, device_ip
                return _ok("text/html; charset=utf-8", install_html(device_ip()))
            if base_path == "/codegotchi/install.sh":
                from flint.web.codegotchi import install_sh, device_ip
                return _ok("text/x-shellscript", install_sh(device_ip()))
            if base_path == "/codegotchi/uninstall.sh":
                from flint.web.codegotchi import uninstall_sh, device_ip
                return _ok("text/x-shellscript", uninstall_sh(device_ip()))

            # ── No auth configured → pass through (backward compat) ─────────
            if self._auth is None:
                return await self._dispatch(path, base_path, request)

            # ── Auth is active: enforce ─────────────────────────────────────
            if not self._auth.is_configured():
                if base_path == "/":
                    return _redirect("/login.html?setup=1")
                if base_path.startswith("/api/"):
                    return _json_resp(403, "Forbidden", {"error": "setup_required"})

            # WebSocket: token in query string
            if _is_ws_upgrade(request):
                token = _token_from_qs(path)
                if not token or not self._auth.verify_token(token):
                    return _resp(401, "Unauthorized", "text/plain; charset=utf-8", b"Unauthorized")
                return None  # proceed to WS handler

            # HTTP: token in header or cookie
            token = _extract_token(request)
            if not token or not self._auth.verify_token(token):
                if base_path == "/":
                    return _redirect("/login.html")
                return _json_resp(401, "Unauthorized", {"error": "unauthorized"})

            # ── Logout ──────────────────────────────────────────────────────
            if base_path == "/api/auth/logout" and request.method == "POST":
                self._auth.revoke_token(token)
                return _resp(204, "No Content", "text/plain", b"")

            return await self._dispatch(path, base_path, request)

        self._server = await serve(
            self._ws_handler, "0.0.0.0", self._port,
            process_request=process_request,
            reuse_address=True,
        )
        sockets: list = list(self._server.sockets or [])
        if sockets:
            self.port = sockets[0].getsockname()[1]

        file_app = make_file_app(self._auth)
        if self._auth is not None:
            _add_auth_routes(file_app, self._auth)
        self._file_runner = _aio_web.AppRunner(file_app)
        await self._file_runner.setup()
        site = _aio_web.TCPSite(self._file_runner, "0.0.0.0", 0)
        await site.start()
        self._file_api_port = site._server.sockets[0].getsockname()[1]  # type: ignore[union-attr]

    async def _dispatch(self, path: str, base_path: str, request) -> Response | None:
        if base_path in ("/", "/index.html"):
            return _ok("text/html; charset=utf-8", INDEX_HTML.read_bytes())
        if base_path == "/api/tools":
            return _ok("application/json", json.dumps(self._tools_json()).encode())
        if base_path == "/api/categories":
            return _ok("application/json", json.dumps(self._registry.categories()).encode())
        if base_path == "/api/status":
            return _ok("application/json", json.dumps(self._status_json()).encode())
        if base_path == "/api/sysinfo":
            return _ok("application/json", json.dumps(self._sysinfo_json()).encode())
        if base_path == "/api/cli/tools":
            if self._hal is None:
                return _ok("application/json", b"[]")
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(path).query)
            include_shell = qs.get("shell", ["0"])[0] in ("1", "true")
            schemas = self._get_cli_dispatcher().list_schemas(include_shell=include_shell)
            return _ok("application/json", json.dumps(schemas).encode())
        if base_path.startswith("/ws/"):
            # Return None to proceed with WS upgrade; for non-upgrade GETs the
            # websockets library will reject the handshake — but we need to
            # handle the non-upgrade case explicitly so tests can reach this path.
            if not (request.headers.get("Upgrade", "").lower() == "websocket"):
                return _ok("text/plain; charset=utf-8", b"WebSocket endpoint")
            return None  # proceed with WS handshake
        return _ok("text/plain; charset=utf-8", b"Not found")

    async def stop(self) -> None:
        if self._file_runner:
            await self._file_runner.cleanup()
            self._file_runner = None
        if self._server:
            self._server.close()
            await self._server.wait_closed()

    # Client-requested scale now drives a genuine ScaledDraw re-render (not just
    # a cheap NEAREST resize), so the cap must bound real render cost on
    # constrained hardware. The canvas is CSS-capped at 640px (2x logical), so
    # scale = round(2 * devicePixelRatio); 8 covers DPR up to 4 with headroom.
    _MAX_CLIENT_SCALE = 8

    @staticmethod
    def _parse_scale(path: str) -> int:
        qs = urllib.parse.urlparse(path).query
        try:
            s = int(urllib.parse.parse_qs(qs).get("scale", ["1"])[0])
            return max(1, min(s, FlintWebServer._MAX_CLIENT_SCALE))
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
        elif path.startswith("/ws/shell"):
            await self._ws_shell_handler(ws)
        elif path.startswith("/ws/cli/"):
            tool_id = urllib.parse.urlparse(path).path.split("/ws/cli/", 1)[1]
            await self._ws_cli_handler(ws, tool_id)
        elif path.startswith("/ws/events"):
            try:
                async for _ in ws:
                    pass
            except Exception:
                pass

    async def _ws_cli_handler(self, ws, tool_id: str) -> None:
        import json as _json
        if self._hal is None:
            await ws.send(_json.dumps({"type": "error", "error": "not_cli_capable"}))
            return
        args: dict = {}
        try:
            first = await asyncio.wait_for(ws.__aiter__().__anext__(), timeout=5.0)
            if isinstance(first, str):
                try:
                    args = _json.loads(first).get("args", {})
                except (ValueError, TypeError):
                    args = {}
        except (asyncio.TimeoutError, StopAsyncIteration):
            pass
        session = CliSession(self._get_cli_dispatcher(), ws)
        await session.run(tool_id, args)

    async def _ws_shell_handler(self, ws) -> None:
        import json as _json
        session = ShellSession(ws)
        cols, rows = 80, 24
        try:
            try:
                first = await asyncio.wait_for(ws.__aiter__().__anext__(), timeout=2.0)
                if isinstance(first, str):
                    try:
                        meta = _json.loads(first)
                        if "cols" in meta and "rows" in meta:
                            cols = int(meta["cols"])
                            rows = int(meta["rows"])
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
    def auth_api_port(self) -> int:
        """Port for auth POST endpoints (same as file_api_port)."""
        return self._file_api_port

    @property
    def screen_cast(self) -> ScreenCast:
        return self._screen_cast
