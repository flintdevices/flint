import queue
from flint.input.base import Input


class RemoteInput(Input):
    """Input source fed from WebSocket. Thread-safe."""

    def __init__(self):
        self._q: queue.SimpleQueue = queue.SimpleQueue()

    def push(self, key: str) -> None:
        self._q.put(key)

    def get_key(self) -> str | None:
        try:
            return self._q.get_nowait()
        except queue.Empty:
            return None
