import time

from flint.hal.ports import NfcPort

_MOCK_TAGS: list[dict[str, object]] = [
    {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8},
    {"uid": "E0:04:01:23:45:67:89:AB", "type": "NFC-V", "atqa": None, "sak": None},
]


class MockNfcHAL(NfcPort):
    def capabilities(self) -> dict:
        return {"has_nfc": True, "protocols": ["NFC-A", "NFC-B", "NFC-F", "NFC-V"]}

    def scan(self, timeout_s: float = 3.0) -> list[dict]:
        time.sleep(0.001)
        return [dict(t) for t in _MOCK_TAGS]
