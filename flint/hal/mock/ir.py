class MockIrHAL:
    def send(self, pattern: bytes, freq_hz: int = 38000) -> None:
        pass

    def receive(self, timeout: float) -> bytes:
        return b"\x00\xff\x00\xff"
