import asyncio
import io
from typing import Optional
from PIL import Image


class ScreenCast:
    def __init__(self):
        self._clients: set = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def register(self, websocket) -> None:
        self._clients.add(websocket)

    def unregister(self, websocket) -> None:
        self._clients.discard(websocket)

    def broadcast_sync(self, img: Image.Image) -> None:
        if not self._clients or self._loop is None:
            return
        asyncio.run_coroutine_threadsafe(self.broadcast(img), self._loop)

    async def broadcast(self, img: Image.Image) -> None:
        if not self._clients:
            return
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        data = buf.getvalue()
        dead = set()
        for ws in set(self._clients):
            try:
                await ws.send(data)
            except Exception:
                dead.add(ws)
        for ws in dead:
            self._clients.discard(ws)
