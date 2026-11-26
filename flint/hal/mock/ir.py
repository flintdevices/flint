from flint.hal.ports import IrPort


class MockIrHAL(IrPort):
    def send(self, pattern: bytes, freq_hz: int = 38000, duty_cycle: float | None = None) -> None:
        pass

    def receive(self, timeout: float) -> dict | None:
        return {"freq": 38000, "data": b"\x00\x23\x00\xff\x00\x23\x00\xff"}
