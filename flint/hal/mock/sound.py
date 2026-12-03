from flint.hal.ports import SoundPort


class MockSoundHAL(SoundPort):
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []
        self.notify_calls: int = 0

    def beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        self.calls.append((freq_hz, duration_ms))

    def notify(self) -> None:
        self.notify_calls += 1
