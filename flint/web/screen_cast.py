import io
import asyncio
from PIL import Image


class ScreenCast:
    def __init__(self):
        self._clients: set = set()

    def register(self, websocket) -> None:
        self._clients.add(websocket)

    def unregister(self, websocket) -> None:
        self._clients.discard(websocket)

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
