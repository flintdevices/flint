"""In-memory libgpiod GPIO adapter for tests and the emulator — no hardware.

Deterministic: output lines hold their last value, input lines return a
scripted value, and edges are delivered from a per-offset queue via the
mock-only `set_input` / `push_edge` helpers.
"""
from __future__ import annotations


class MockLinuxGpio:
    def __init__(self, chip_path: str = "/dev/gpiochip0") -> None:
        self.chip_path = chip_path
        self._values: dict[int, bool] = {}
        self._edges: dict[int, int] = {}
        self._edge_events: dict[int, list[tuple[int, bool]]] = {}
        self.history: list[tuple[int, bool]] = []  # every set_value, in order
        self._closed = False

    # LinuxGpioPort ---------------------------------------------------------
    def request_output(self, offset: int, value: bool) -> None:
        self._values[offset] = bool(value)

    def set_value(self, offset: int, value: bool) -> None:
        self._values[offset] = bool(value)
        self.history.append((offset, bool(value)))

    def request_input(self, offset: int, edge: str | None = None) -> None:
        self._values.setdefault(offset, False)

    def get_value(self, offset: int) -> bool:
        return self._values.get(offset, False)

    def wait_edge(self, offset: int, timeout_s: float) -> bool:
        pending = self._edges.get(offset, 0)
        if pending > 0:
            self._edges[offset] = pending - 1
            return True
        return False

    def read_edges(self, offset: int, timeout_s: float) -> "list[tuple[int, bool]]":
        events = self._edge_events.pop(offset, [])
        if not events and timeout_s > 0:
            import time
            time.sleep(min(timeout_s, 0.005))  # keep poll loops from spinning hot
        return events

    def release(self, offset: int) -> None:
        self._values.pop(offset, None)
        self._edges.pop(offset, None)

    def close(self) -> None:
        self._values.clear()
        self._edges.clear()
        self._closed = True

    # mock-only test helpers ------------------------------------------------
    def set_input(self, offset: int, value: bool) -> None:
        self._values[offset] = bool(value)

    def push_edges(self, offset: int, events: "list[tuple[int, bool]]") -> None:
        """Queue (timestamp_ns, is_rising) edges for the next read_edges()."""
        self._edge_events.setdefault(offset, []).extend(events)

    def push_edge(self, offset: int, count: int = 1) -> None:
        self._edges[offset] = self._edges.get(offset, 0) + count
