import time
from typing import Callable

from flint.hal.ports import SoundPort


class MockSoundHAL(SoundPort):
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self.notify_calls: int = 0

    def beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        self.calls.append((freq_hz, duration_ms))

    def pulse(
        self,
        next_pulse: Callable[[], tuple[float, int]],
        duration_ms: int,
        stop_flag: Callable[[], bool],
    ) -> None:
        while not stop_flag():
            interval, freq = next_pulse()
            self.calls.append((freq, duration_ms))
            deadline = time.monotonic() + interval
            while not stop_flag() and time.monotonic() < deadline:
                time.sleep(0.01)

    def notify(self) -> None:
        self.notify_calls += 1
