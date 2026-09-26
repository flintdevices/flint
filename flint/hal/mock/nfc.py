import copy
import time
from typing import Any

from flint.hal.ports import NfcPort

# NDEF message: one short well-known URI record (MB|ME|SR, type "U", prefix 0x04 = "https://").
_URI_PAYLOAD = b"\x04flintdevices.io"
_NDEF_URI_FLINT = bytes([0xD1, 0x01, len(_URI_PAYLOAD), ord("U")]) + _URI_PAYLOAD

# Illustrative ATS (TL=06, T0=75 -> TA1/TB1/TC1 present + FSCI=5, TA1=77,
# TB1=81, TC1=02, one historical byte 0x80): shaped like a real DESFire/JCOP
# reply, not read off a physical card.
_ISO_DEP_ATS = bytes.fromhex("067577810280")

_NDEF_TAG_UID = "04:81:B9:52:D6:2A:81"
_NDEF_TAG_CAPACITY = 144

_MOCK_TAGS: list[dict[str, Any]] = [
    {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8},
    # ISO-DEP (14443-4) tag, e.g. a DESFire/EMV card: only reachable via RATS,
    # never through the plain Type 2 read path above.
    {"uid": "04:11:22:33:44:55:66", "type": "NFC-A", "atqa": "03:44", "sak": 0x20, "ats": _ISO_DEP_ATS},
    {
        "uid": _NDEF_TAG_UID,
        "type": "NFC-A",
        "atqa": "00:44",
        "sak": 0,  # Type 2 / Ultralight-compatible (NDEF-readable)
        "version": bytes.fromhex("0004040201000F03"),  # GET_VERSION: NTAG213 (144 B, matches capacity)
        "ndef": {
            "supported": True,
            "readable": True,
            "capacity": _NDEF_TAG_CAPACITY,
            "message": _NDEF_URI_FLINT,
        },
    },
]

# ---------------------------------------------------------------------------
# Canned EMV/ISO-DEP APDU exchange, simulating a Visa-branded contactless
# card answering the standard PPSE -> SELECT AID -> GPO -> READ RECORD flow.
# Bytes generated once from hand-built TLV (see the EMV read tool's port
# notes) rather than captured from a real card.
# ---------------------------------------------------------------------------
_EMV_AID = bytes.fromhex("A0000000031010")  # Visa

_PPSE_RESP = bytes.fromhex(
    "6f2e840e325041592e5359532e4444463031bf0c1b61194f07a0000000031010"
    "500b56495341204352454449548701019000"
)
_SELECT_AID_RESP = bytes.fromhex(
    "6f1e8407a0000000031010a513500b56495341204352454449549f38039f6e049000"
)
_GPO_RESP = bytes.fromhex("80061980080101009000")
_READ_RECORD_RESP = bytes.fromhex(
    "70335a0847617394123456785f200f43415244484f4c4445522f544553545f24"
    "0228125f3401018e0c000000000000000042031e039000"
)
_GET_DATA_ATC_RESP = bytes.fromhex("9f3602002a9000")
_GET_DATA_PIN_TRIES_RESP = bytes.fromhex("9f1701039000")
_SW_NOT_FOUND = bytes.fromhex("6a82")  # generic ISO 7816 "file/record not found"


def _emv_response(apdu: bytes) -> bytes:
    """Table-driven ISO 7816 response for the mock ISO-DEP tag. Matches the
    handful of commands the EMV read flow and a typical manual APDU shell
    session send; anything else gets a plain "not found" status word, same
    as a real card would answer for an unsupported file/record."""
    if apdu[:5] == bytes.fromhex("00a40400") + bytes([0x0E]) and b"2PAY.SYS.DDF01" in apdu:
        return _PPSE_RESP
    if apdu[:4] == bytes.fromhex("00a40400") and _EMV_AID in apdu:
        return _SELECT_AID_RESP
    if apdu[:2] == bytes.fromhex("80a8"):
        return _GPO_RESP
    if apdu[:2] == bytes.fromhex("00b2") and len(apdu) >= 4 and apdu[2] == 1 and apdu[3] == 0x0C:
        return _READ_RECORD_RESP
    if apdu[:4] == bytes.fromhex("80ca9f36"):
        return _GET_DATA_ATC_RESP
    if apdu[:4] == bytes.fromhex("80ca9f17"):
        return _GET_DATA_PIN_TRIES_RESP
    return _SW_NOT_FOUND


class MockNfcHAL(NfcPort):
    def __init__(self) -> None:
        # Deep-copied per instance so a write_ndef() in one test/session can
        # never leak into another's tag list.
        self._tags = copy.deepcopy(_MOCK_TAGS)
        self._apdu_active = False

    def capabilities(self) -> dict:
        # Only NFC-A (ISO 14443-A) is implemented by RealNfcHAL today — see
        # its module docstring. Advertising NFC-B/F/V here would be a mock
        # that lies about hardware the real HAL cannot actually reach.
        return {"has_nfc": True, "protocols": ["NFC-A"]}

    def scan(self, timeout_s: float = 3.0) -> list[dict]:
        time.sleep(0.001)
        return [dict(t) for t in self._tags]

    # -- ISO-DEP / APDU session ------------------------------------------- #

    def apdu_select(self, timeout_s: float = 5.0) -> "dict | None":
        time.sleep(0.001)
        tag = next(t for t in self._tags if isinstance(t.get("sak"), int) and t["sak"] & 0x20)
        self._apdu_active = True
        return {"uid": tag["uid"], "type": "NFC-A", "atqa": tag["atqa"], "sak": tag["sak"], "ats": tag["ats"]}

    def apdu_transceive(self, apdu: bytes, timeout_s: float = 3.0) -> "bytes | None":
        if not self._apdu_active:
            raise RuntimeError("no ISO-DEP tag selected -- call apdu_select() first")
        if len(apdu) > 254:
            raise ValueError("command exceeds the single-frame limit (254 bytes); C-APDU chaining is not implemented")
        time.sleep(0.001)
        return _emv_response(bytes(apdu))

    def apdu_close(self) -> None:
        self._apdu_active = False

    # -- NDEF write --------------------------------------------------------- #

    def write_ndef(self, message: bytes, timeout_s: float = 5.0) -> "dict | None":
        time.sleep(0.001)
        tag = next((t for t in self._tags if t["uid"] == _NDEF_TAG_UID), None)
        if tag is None:
            return None
        ndef = tag["ndef"]
        # TLV overhead: 1 type + 1-3 length bytes (short form up to 254 B) + terminator.
        overhead = 3 if len(message) < 0xFF else 5
        if len(message) + overhead > ndef["capacity"]:
            return {"uid": tag["uid"], "written": False,
                    "reason": f"message ({len(message)} B) exceeds tag capacity ({ndef['capacity']} B)"}
        ndef["message"] = bytes(message)
        return {"uid": tag["uid"], "written": True, "reason": None}
