import time

from flint.hal.ports import NfcPort

# NDEF message: one short well-known URI record (MB|ME|SR, type "U", prefix 0x04 = "https://").
_URI_PAYLOAD = b"\x04flintdevices.io"
_NDEF_URI_FLINT = bytes([0xD1, 0x01, len(_URI_PAYLOAD), ord("U")]) + _URI_PAYLOAD

_MOCK_TAGS: list[dict[str, object]] = [
    {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8},
    # ISO-DEP (14443-4) tag, e.g. a DESFire/EMV card: only reachable via RATS,
    # never through the plain Type 2 read path above.
    {"uid": "04:11:22:33:44:55:66", "type": "NFC-A", "atqa": "03:44", "sak": 0x20},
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
        # Only NFC-A (ISO 14443-A) is implemented by RealNfcHAL today — see
        # its module docstring. Advertising NFC-B/F/V here would be a mock
        # that lies about hardware the real HAL cannot actually reach.
        return {"has_nfc": True, "protocols": ["NFC-A"]}

    def scan(self, timeout_s: float = 3.0) -> list[dict]:
        time.sleep(0.001)
        return [dict(t) for t in _MOCK_TAGS]
