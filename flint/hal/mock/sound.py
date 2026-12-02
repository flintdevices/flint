from flint.hal.ports import SoundPort


class MockSoundHAL(SoundPort):
    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []

    def beep(self, freq_hz: int = 880, duration_ms: int = 300) -> None:
        self.calls.append((freq_hz, duration_ms))
