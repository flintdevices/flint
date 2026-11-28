"""LinuxGpio — libgpiod v2 (`gpiod` 2.x) GPIO adapter for a single chip.

The only Cap-Bus module permitted to import `gpiod`. Offsets are chip line
offsets (== BCM number on gpiochip0). The chip is opened lazily on the first
line request, so constructing the adapter never touches hardware (mirrors the
lazy-import style of `RpiSpiGpio`). Each offset owns one libgpiod line request.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

_EDGE_BUFFER_EVENTS = 1024


class LinuxGpio:
    def __init__(self, chip_path: str = "/dev/gpiochip0", consumer: str = "flint") -> None:
        self.chip_path = chip_path
        self._consumer = consumer
        self._chip: Any = None
        self._requests: dict[int, Any] = {}

    def _chip_obj(self) -> Any:
        if self._chip is None:
            import gpiod
            self._chip = gpiod.Chip(self.chip_path)
        return self._chip

    def request_output(self, offset: int, value: bool) -> None:
        import gpiod
        from gpiod.line import Direction, Value
        self.release(offset)
        settings = gpiod.LineSettings(
            direction=Direction.OUTPUT,
            output_value=Value.ACTIVE if value else Value.INACTIVE,
        )
        self._requests[offset] = self._chip_obj().request_lines(
            consumer=self._consumer, config={offset: settings}
        )

    def set_value(self, offset: int, value: bool) -> None:
        from gpiod.line import Value
        self._requests[offset].set_value(offset, Value.ACTIVE if value else Value.INACTIVE)

    def request_input(self, offset: int, edge: str | None = None) -> None:
        import gpiod
        from gpiod.line import Direction, Edge
        self.release(offset)
        edge_map = {"rising": Edge.RISING, "falling": Edge.FALLING, "both": Edge.BOTH}
        settings = gpiod.LineSettings(
            direction=Direction.INPUT,
            edge_detection=edge_map.get(edge or "", Edge.NONE),
        )
        # The kernel's default per-line edge queue is tiny (16 events); a burst of
        # OOK pulses (~250 us apart) would overflow it between Python reads.
        self._requests[offset] = self._chip_obj().request_lines(
            consumer=self._consumer, config={offset: settings},
            event_buffer_size=_EDGE_BUFFER_EVENTS if edge else None,
        )

    def get_value(self, offset: int) -> bool:
        from gpiod.line import Value
        return self._requests[offset].get_value(offset) == Value.ACTIVE

    def wait_edge(self, offset: int, timeout_s: float) -> bool:
        req = self._requests[offset]
        if req.wait_edge_events(timedelta(seconds=timeout_s)):
            req.read_edge_events()
            return True
        return False

    def read_edges(self, offset: int, timeout_s: float) -> "list[tuple[int, bool]]":
        """Block up to timeout_s for edges, then drain what is queued.

        Returns [(kernel_timestamp_ns, is_rising), ...] oldest first; empty on
        timeout. Timestamps come from the kernel, so Python scheduling jitter
        does not distort pulse widths.
        """
        from gpiod.edge_event import EdgeEvent
        req = self._requests[offset]
        if not req.wait_edge_events(timedelta(seconds=timeout_s)):
            return []
        return [
            (ev.timestamp_ns, ev.event_type == EdgeEvent.Type.RISING_EDGE)
            for ev in req.read_edge_events(_EDGE_BUFFER_EVENTS)
        ]

    def release(self, offset: int) -> None:
        req = self._requests.pop(offset, None)
        if req is not None:
            req.release()

    def close(self) -> None:
        for req in self._requests.values():
            try:
                req.release()
            except Exception:
                pass
        self._requests.clear()
        if self._chip is not None:
            try:
                self._chip.close()
            except Exception:
                pass
            self._chip = None
