import time

from flint.hal.ports import NfcPort

# NDEF message: one short well-known URI record (MB|ME|SR, type "U", prefix 0x04 = "https://").
_URI_PAYLOAD = b"\x04flintdevices.io"
_NDEF_URI_FLINT = bytes([0xD1, 0x01, len(_URI_PAYLOAD), ord("U")]) + _URI_PAYLOAD

_MOCK_TAGS: list[dict[str, object]] = [
    {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8},
    {"uid": "E0:04:01:23:45:67:89:AB", "type": "NFC-V", "atqa": None, "sak": None},
    {
        "uid": "04:81:B9:52:D6:2A:81",
        "type": "NFC-A",
        "atqa": "00:44",
        "sak": 0,  # Type 2 / Ultralight-compatible (NDEF-readable)
        "version": bytes.fromhex("0004040201000F03"),  # GET_VERSION: NTAG213 (144 B, matches capacity)
        "ndef": {
            "supported": True,
            "readable": True,
            "capacity": 144,
            "message": _NDEF_URI_FLINT,
        },
    },
]


class MockNfcHAL(NfcPort):
    def capabilities(self) -> dict:
        return {"has_nfc": True, "protocols": ["NFC-A", "NFC-B", "NFC-F", "NFC-V"]}

    def scan(self, timeout_s: float = 3.0) -> list[dict]:
        time.sleep(0.001)
        return [dict(t) for t in _MOCK_TAGS]
