import copy
import time
from typing import Any, Callable

from flint.hal import _mifare_classic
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
_NDEF_TAG_TOTAL_PAGES = 45  # NTAG213: 45 pages total (180 B), matches the GET_VERSION bytes below


def _ndef_tag_pages() -> list[bytes]:
    """Page 0-2: UID/internal/lock bytes (illustrative, not a real captured
    tag). Page 3: Capability Container matching _NDEF_TAG_CAPACITY. Pages
    4+: the NDEF TLV built from _NDEF_URI_FLINT, padded with zero pages for
    the rest of the tag's memory."""
    uid_bytes = bytes(int(b, 16) for b in _NDEF_TAG_UID.split(":"))
    page0 = uid_bytes[0:3] + bytes([0x88 ^ uid_bytes[0] ^ uid_bytes[1] ^ uid_bytes[2]])
    page1 = uid_bytes[3:7]
    page2 = bytes([0x00, 0x00, 0x00, 0x00])  # internal + lock bytes, illustrative
    cc = bytes([0xE1, 0x10, _NDEF_TAG_CAPACITY // 8, 0x00])
    tlv = bytes([0x03, len(_NDEF_URI_FLINT)]) + _NDEF_URI_FLINT + bytes([0xFE])
    data_pages = [tlv[i:i + 4].ljust(4, b"\x00") for i in range(0, len(tlv), 4)]
    pages = [page0, page1, page2, cc, *data_pages]
    while len(pages) < _NDEF_TAG_TOTAL_PAGES:
        pages.append(bytes(4))
    return pages[:_NDEF_TAG_TOTAL_PAGES]


_CLASSIC_TAG_UID = "04:3E:7A:19"
_CLASSIC_BLOCK_COUNT = 64  # 1K


def _classic_trailer(key_a: "bytes | None", key_b: "bytes | None") -> bytes:
    """A real MIFARE Classic card always reads back 0x00 for both key
    fields regardless of the key used to authenticate -- the chip never
    discloses either key over the air. Access bits are the common factory
    default (FF 07 80), byte 9 is a user-data byte (0x69, arbitrary)."""
    return bytes(6) + bytes([0xFF, 0x07, 0x80, 0x69]) + bytes(6)


def _classic_blocks() -> dict[int, bytes]:
    """Illustrative 1K layout, not captured from a real card: sector 0
    (key A = the factory-default FFFFFFFFFFFF) holds the standard
    manufacturer block 0 plus two arbitrary data blocks; sector 1 (key A =
    the NFC Forum MAD key) holds different illustrative data; sector 2
    uses a key outside the bundled system dictionary, so a dictionary
    attack cannot read it; every other sector is left at the factory
    default key A, matching how most real consumer Classic cards ship."""
    uid_bytes = bytes(int(b, 16) for b in _CLASSIC_TAG_UID.split(":"))
    bcc = 0
    for b in uid_bytes:
        bcc ^= b
    blocks: dict[int, bytes] = {
        0: uid_bytes + bytes([bcc, 0x08, 0x04, 0x00]) + bytes(8),
        1: b"flint demo data!",
        2: bytes(16),
        3: _classic_trailer(bytes.fromhex("FFFFFFFFFFFF"), None),
        4: b"MAD sector 1 dat",
        5: bytes(16),
        6: bytes(16),
        7: _classic_trailer(bytes.fromhex("A0A1A2A3A4A5"), None),
        8: bytes(16),  # sector 2: never read -- its key is not in the dictionary
        9: bytes(16),
        10: bytes(16),
        11: _classic_trailer(bytes.fromhex("112233445566"), None),
    }
    for sector in range(3, _mifare_classic.sector_count(_CLASSIC_BLOCK_COUNT)):
        if sector == 2:
            continue
        first = _mifare_classic.sector_first_block(sector, _CLASSIC_BLOCK_COUNT)
        trailer = _mifare_classic.sector_trailer_block(sector, _CLASSIC_BLOCK_COUNT)
        for block in range(first, trailer):
            blocks[block] = bytes(16)
        blocks[trailer] = _classic_trailer(bytes.fromhex("FFFFFFFFFFFF"), None)
    return blocks


_CLASSIC_SECTOR_KEYS = {
    0: {"A": bytes.fromhex("FFFFFFFFFFFF"), "B": None},
    1: {"A": bytes.fromhex("A0A1A2A3A4A5"), "B": None},
    2: {"A": bytes.fromhex("112233445566"), "B": None},
    **{s: {"A": bytes.fromhex("FFFFFFFFFFFF"), "B": None} for s in range(3, 16)},
}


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
        "_all_pages": _ndef_tag_pages(),
    },
    {
        "uid": _CLASSIC_TAG_UID,
        "type": "NFC-A",
        "atqa": "00:04",
        "sak": 0x08,  # MIFARE Classic 1K
        "_classic_block_count": _CLASSIC_BLOCK_COUNT,
        "_classic_sector_keys": _CLASSIC_SECTOR_KEYS,
        "_classic_blocks": _classic_blocks(),
    },
]


def _mock_type2_dump(tag: dict) -> "tuple[list[bytes], bool]":
    """Mirrors RealNfcHAL._dump_type2_pages()/_type2_page_count(): a known
    GET_VERSION reply yields the chip's full page count; anything else falls
    back to only the NDEF-area pages derived from the Capability Container,
    marked incomplete."""
    from flint.hal.real.nfc import _type2_page_count
    full_pages = tag["_all_pages"]
    page_count = _type2_page_count(tag.get("version"))
    if page_count:
        return full_pages[:page_count], True
    ndef_pages = tag["ndef"]["capacity"] // 4
    return full_pages[:4 + ndef_pages], False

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
        self._classic_session: "dict | None" = None  # {"tag": dict, "sector": int}

    def capabilities(self) -> dict:
        # Only NFC-A (ISO 14443-A) is implemented by RealNfcHAL today — see
        # its module docstring. Advertising NFC-B/F/V here would be a mock
        # that lies about hardware the real HAL cannot actually reach.
        return {"has_nfc": True, "protocols": ["NFC-A"]}

    def scan(self, timeout_s: float = 3.0, on_detected: "Any" = None) -> list[dict]:
        time.sleep(0.001)
        out = []
        for t in self._tags:
            tag = {k: v for k, v in t.items() if not k.startswith("_")}
            if on_detected is not None:
                on_detected({"uid": tag["uid"], "type": tag.get("type", "NFC-A"),
                             "atqa": tag.get("atqa"), "sak": tag.get("sak")})
            if tag.get("sak") == 0 and "_all_pages" in t:
                tag["pages"], tag["pages_complete"] = _mock_type2_dump(t)
            out.append(tag)
        return out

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

    def write_ndef(self, message: bytes, timeout_s: float = 5.0,
                    on_progress: "Any" = None, stop: "Any" = None) -> "dict | None":
        time.sleep(0.001)
        if stop is not None and stop():
            return None
        tag = next((t for t in self._tags if t["uid"] == _NDEF_TAG_UID), None)
        if tag is None:
            return None
        ndef = tag["ndef"]
        # TLV overhead: 1 type + 1-3 length bytes (short form up to 254 B) + terminator.
        overhead = 3 if len(message) < 0xFF else 5
        if len(message) + overhead > ndef["capacity"]:
            return {"uid": tag["uid"], "written": False,
                    "reason": f"message ({len(message)} B) exceeds tag capacity ({ndef['capacity']} B)"}
        total_pages = max(1, (len(message) + overhead + 3) // 4)
        if on_progress:
            for page in range(1, total_pages + 1):
                on_progress(page, total_pages)
        ndef["message"] = bytes(message)
        return {"uid": tag["uid"], "written": True, "reason": None}

    # -- MIFARE Classic auth/read ------------------------------------------ #

    def mifare_classic_auth(self, block: int, key: bytes, key_type: str, timeout_s: float = 3.0) -> bool:
        if len(key) != 6:
            raise ValueError("key must be exactly 6 bytes")
        if key_type not in ("A", "B"):
            raise ValueError("key_type must be 'A' or 'B'")
        time.sleep(0.001)
        self._classic_session = None
        tag = next((t for t in self._tags if "_classic_block_count" in t), None)
        if tag is None:
            return False
        sector = _mifare_classic.sector_for_block(block, tag["_classic_block_count"])
        real_key = tag["_classic_sector_keys"].get(sector, {}).get(key_type)
        # A real tag never discloses whether it was the key *type* that was
        # wrong or the key *bytes* -- both just fail to authenticate.
        if real_key is None or key != real_key:
            return False
        self._classic_session = {"tag": tag, "sector": sector}
        return True

    def mifare_classic_read_block(self, block: int) -> "bytes | None":
        if self._classic_session is None:
            raise RuntimeError("no sector authenticated -- call mifare_classic_auth() first")
        tag = self._classic_session["tag"]
        if _mifare_classic.sector_for_block(block, tag["_classic_block_count"]) != self._classic_session["sector"]:
            raise RuntimeError("block is outside the currently authenticated sector")
        time.sleep(0.001)
        return tag["_classic_blocks"].get(block)

    def mifare_classic_close(self) -> None:
        self._classic_session = None

    # -- Card emulation (Listener) ------------------------------------------ #

    def emulate(
        self, tag: dict, stop: "Callable[[], bool]",
        on_event: "Callable[[dict], None] | None" = None,
    ) -> None:
        """Deterministic scripted reader, no real timing: REQA/WUPA+SELECT,
        then (when the tag carries page memory) one Type 2 READ and one
        WRITE against an in-memory copy, then HLTA. `stop()` is polled
        before each step so a test (or the tool's BACK handler) can end the
        call at any point without waiting out the whole script."""
        def fire(event: dict) -> None:
            if on_event:
                on_event(event)

        pages = copy.deepcopy(tag.get("pages")) or []
        script: "list[tuple[str, int]]" = []
        if pages:
            target_page = 4 if len(pages) > 4 else 0
            script = [("read", target_page), ("write", target_page)]

        if stop():
            return
        time.sleep(0.001)
        fire({"kind": "selected"})

        for kind, page in script:
            if stop():
                return
            time.sleep(0.001)
            if kind == "write" and page < len(pages):
                pages[page] = bytes([0xAA, 0xBB, 0xCC, 0xDD])
            fire({"kind": kind, "page": page})

        if stop():
            return
        fire({"kind": "halted"})
