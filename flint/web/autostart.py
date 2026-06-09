import asyncio
import socket
import threading
from typing import TYPE_CHECKING

from flint.config import WEB_PORT
from flint.core.registry import Registry
from flint.web.screen_cast import ScreenCast

if TYPE_CHECKING:
    from flint.hal.base import FlintHAL


def _run(registry: Registry, screen_cast: ScreenCast, remote_input, hal: "FlintHAL | None" = None) -> None:
    from flint.web.server import FlintWebServer
    from flint.web.auth import AuthManager
    from flint.web.runtime import RUNTIME

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    screen_cast.set_loop(loop)

    # Honor on-device credentials: autostart must not be an unauthenticated
    # bypass of the login the Web Server tool configures.
    auth = AuthManager(hal) if hal is not None else None

    srv = FlintWebServer(
        registry=registry,
        remote_input=remote_input,
        port=WEB_PORT,
        screen_cast=screen_cast,
        hal=hal,
        auth=auth,
    )

    loop.run_until_complete(srv.start())

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"

    print(f"[web] http://{ip}:{srv.port}", flush=True)
    RUNTIME.mark_running(loop, ip, srv.port)
    try:
        loop.run_forever()
        loop.run_until_complete(srv.stop())
    finally:
        RUNTIME.mark_stopped()


def start(registry: Registry, screen_cast: ScreenCast, remote_input, hal: "FlintHAL | None" = None) -> None:
    threading.Thread(target=_run, args=(registry, screen_cast, remote_input, hal), daemon=True).start()
