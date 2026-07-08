import asyncio
import hashlib
import io
import time
from typing import Optional
from PIL import Image

_JPEG_QUALITY = 85
_MIN_INTERVAL = 1.0 / 30  # cap at 30 fps per client


class ScreenCast:
    def __init__(self):
        self._clients: dict[int, set] = {}  # scale → set of websockets
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._broadcast_pending: bool = False
        self._last_frame_time: float = 0.0
        self._last_frame_hash: bytes = b""

    def set_loop(self, loop: Optional[asyncio.AbstractEventLoop]) -> None:
        self._loop = loop

    def register(self, websocket, scale: int = 1) -> None:
        self._clients.setdefault(scale, set()).add(websocket)

    def unregister(self, websocket) -> None:
        for s in self._clients.values():
            s.discard(websocket)

    def _has_clients(self) -> bool:
        return any(self._clients.values())

    def has_clients(self) -> bool:
        return self._has_clients()

    def max_scale(self) -> int:
        """Highest scale requested by any currently-registered client.

        Callers use this to render the frame natively at the resolution web
        clients actually need (via ScaledDraw), instead of deriving it from
        the physical display's own configuration.
        """
        scales = [s for s, clients in self._clients.items() if clients]
        return max(scales, default=1)

    def broadcast_sync(self, img: Image.Image, render_scale: int = 1) -> None:
        if not self._has_clients() or self._loop is None:
            return
        now = time.monotonic()
        if now - self._last_frame_time < _MIN_INTERVAL:
            return
        if self._broadcast_pending:
            return
        frame_hash = hashlib.md5(img.tobytes(), usedforsecurity=False).digest()
        if frame_hash == self._last_frame_hash:
            return
        self._last_frame_hash = frame_hash
        self._broadcast_pending = True
        self._last_frame_time = now
        asyncio.run_coroutine_threadsafe(self._broadcast_and_clear(img, render_scale), self._loop)

    async def _broadcast_and_clear(self, img: Image.Image, render_scale: int) -> None:
        try:
            await self.broadcast(img, render_scale)
        finally:
            self._broadcast_pending = False

    def _encode(self, img: Image.Image) -> bytes:
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=_JPEG_QUALITY, optimize=True)
        return buf.getvalue()

    async def broadcast(self, img: Image.Image, render_scale: int = 1) -> None:
        if not self._has_clients():
            return

        dead: set = set()
        w, h = img.size
        base_w, base_h = w // render_scale, h // render_scale

        for scale, clients in self._clients.items():
            if not clients:
                continue
            if scale == render_scale:
                data = self._encode(img)
            else:
                target = (base_w * scale, base_h * scale)
                # Native render already gives crisp text at render_scale; a
                # client asking for less just needs a clean downsample. Only
                # a client asking for more than what was rendered falls back
                # to a blocky NEAREST stretch (rare — render_scale tracks the
                # max requested scale, so this only hits mid-broadcast churn).
                resample = Image.Resampling.LANCZOS if scale < render_scale else Image.Resampling.NEAREST
                scaled = img.resize(target, resample)
                data = self._encode(scaled)
            for ws in set(clients):
                try:
                    await ws.send(data)
                except Exception:
                    dead.add(ws)

        for ws in dead:
            self.unregister(ws)
