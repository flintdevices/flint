# NFC file format and Saved library Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `tools/nfc/nfc_scan.py` and `tools/nfc/nfc_ndef_writer.py` with a single `NFC` tool
(Home → Read / Saved / Write), backed by a Flipper-compatible `.nfc` file format and a
`~/.flint/nfc` Saved library, and extend `scan()` to dump a Type 2 tag's full page memory.

**Architecture:** Two new pure-logic modules (`tools/nfc/_nfcfile.py` for the file format,
`tools/nfc/_library.py` for the folder browser — both zero-drawing, zero-HAL, mirroring
`tools/ir/_parser.py`/`tools/ir/_library.py`), one HAL change (`scan()` gains `"pages"`/
`"pages_complete"` for Type 2 tags), one new tool (`tools/nfc/nfc.py`), and a smaller change to
`tools/nfc/emv_read.py`'s save path. Full design: `docs/superpowers/specs/2026-11-29-nfc-file-format-design.md`.

**Tech Stack:** Python, Pillow (via pixie), pytest, the existing flint HAL/tool contract.

---

## Task 1: HAL — full Type 2 page dump in `scan()`

**Files:**
- Modify: `flint/hal/real/nfc.py` (add `_TYPE2_PAGE_COUNTS`, `_type2_page_count`, `_dump_type2_pages`; wire into `_poll_nfc_a`)
- Modify: `flint/hal/mock/nfc.py` (add `"pages"`/`"pages_complete"` to the mock Type 2 tag, plus a second Type 2 tag whose memory exceeds its NDEF area)
- Test: `tests/test_hal_nfc.py`, `tests/test_hal_real_nfc.py`

- [ ] **Step 1: Write the failing tests for the mock HAL**

Append to `tests/test_hal_nfc.py`:

```python
def test_mock_nfc_scan_type2_tag_has_full_page_dump():
    hal = get_hal()
    tags = hal.nfc_scan(timeout_s=1.0)
    type2 = next(t for t in tags if t.get("sak") == 0)
    assert "pages" in type2
    assert type2["pages_complete"] is True
    assert len(type2["pages"]) * 4 >= type2["ndef"]["capacity"]
    assert all(isinstance(p, bytes) and len(p) == 4 for p in type2["pages"])
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py::test_mock_nfc_scan_type2_tag_has_full_page_dump -v`
Expected: FAIL — `KeyError: 'pages'` (the mock tag dict has no `"pages"` key yet).

- [ ] **Step 3: Add the full page dump to the mock tag**

In `flint/hal/mock/nfc.py`, replace the `_NDEF_TAG_UID` tag entry inside `_MOCK_TAGS` so it
carries a full-memory NTAG213-shaped dump (144 B NDEF capacity, 45 pages total, matching the
GET_VERSION bytes already there):

```python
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
```

Add `"pages": _ndef_tag_pages(), "pages_complete": True` to that tag's dict in `_MOCK_TAGS`.

- [ ] **Step 4: Run it, confirm it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py::test_mock_nfc_scan_type2_tag_has_full_page_dump -v`
Expected: PASS

- [ ] **Step 5: Write the failing test for a tag the mock cannot fully page-count**

Append to `tests/test_hal_nfc.py`:

```python
def test_mock_nfc_scan_unknown_chip_reports_partial_dump():
    """A Type 2 tag whose GET_VERSION the fixed table does not cover (or
    that never answers GET_VERSION) must not invent extra pages: pages_complete
    is False and only the pages actually read are present."""
    from flint.hal.mock.nfc import MockNfcHAL
    hal = MockNfcHAL()
    unknown = next(t for t in hal._tags if t.get("sak") == 0)
    unknown["version"] = None  # simulate an older tag that NAKs GET_VERSION
    tags = hal.scan(timeout_s=1.0)
    tag = next(t for t in tags if t["uid"] == unknown["uid"])
    assert tag["pages_complete"] is False
    # Only the header pages (0-3: UID/lock/CC) plus the NDEF-area pages it
    # could derive from the Capability Container -- nothing past that.
    assert len(tag["pages"]) * 4 == 16 + tag["ndef"]["capacity"]
```

- [ ] **Step 6: Run it, confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py::test_mock_nfc_scan_unknown_chip_reports_partial_dump -v`
Expected: FAIL — `scan()` does not yet look at `version` to decide `pages`/`pages_complete`.

- [ ] **Step 7: Make `MockNfcHAL.scan()` derive `pages`/`pages_complete` instead of reading a fixed field**

Replace the static `"pages"`/`"pages_complete"` entries added in Step 3 with a method that mirrors
the real HAL's logic, so the two tests above both exercise real behaviour instead of a canned
value. In `flint/hal/mock/nfc.py`:

```python
def _mock_type2_dump(tag: dict) -> tuple[list[bytes], bool]:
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
```

Store the full page list under a private `"_all_pages"` key (set from `_ndef_tag_pages()`) and
compute `"pages"`/`"pages_complete"` inside `scan()`:

```python
def scan(self, timeout_s: float = 3.0) -> list[dict]:
    time.sleep(0.001)
    out = []
    for t in self._tags:
        tag = {k: v for k, v in t.items() if not k.startswith("_")}
        if tag.get("sak") == 0 and "_all_pages" in t:
            tag["pages"], tag["pages_complete"] = _mock_type2_dump(t)
        out.append(tag)
    return out
```

(Update the `_MOCK_TAGS` entry from Step 3 to set `"_all_pages": _ndef_tag_pages()` instead of
`"pages"`/`"pages_complete"` directly.)

- [ ] **Step 8: Run both tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py -k "page_dump or partial_dump" -v`
Expected: PASS (both)

- [ ] **Step 9: Commit**

```bash
git add flint/hal/mock/nfc.py tests/test_hal_nfc.py
git commit -m "feat(nfc): mock HAL reports a full Type 2 page dump from scan()"
```

- [ ] **Step 10: Write the failing test for the real HAL's page-count table**

Append to `tests/test_hal_real_nfc.py` (find its existing fixture for a fake SPI/chip — reuse it,
do not re-derive the harness):

```python
def test_type2_page_count_known_chip():
    from flint.hal.real.nfc import _type2_page_count
    ntag213 = bytes.fromhex("0004040201000F03")  # same bytes used by the mock NTAG213 tag
    assert _type2_page_count(ntag213) == 45


def test_type2_page_count_unknown_or_missing_version():
    from flint.hal.real.nfc import _type2_page_count
    assert _type2_page_count(None) is None
    assert _type2_page_count(bytes.fromhex("00FFFFFFFFFFFFFF")) is None  # not in the table
```

- [ ] **Step 11: Run them, confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_nfc.py -k type2_page_count -v`
Expected: FAIL — `ImportError: cannot import name '_type2_page_count'`

- [ ] **Step 12: Implement `_type2_page_count` and `_dump_type2_pages` in `flint/hal/real/nfc.py`**

Add near `_CHIP_NAMES`/`_chip_name` is NOT here (that helper lives in the tool layer) — this is a
HAL-only table keyed on the raw GET_VERSION bytes, placed just above `_read_type2_version`:

```python
# Total page count (NXP datasheets) for the Type 2 chips this driver can
# identify via GET_VERSION -- keyed on (product subtype, storage size code),
# version[3] and version[6] of the 8-byte reply. Only NXP-vendor (version[1]
# == 0x04) replies are looked up; anything else, or a tag that NAKs
# GET_VERSION entirely, is explicitly unknown -- see _type2_page_count.
_TYPE2_PAGE_COUNTS = {
    (0x01, 0x0B): 20,   # NTAG210 / Ultralight EV1 MF0UL11
    (0x01, 0x0E): 41,   # NTAG212 / Ultralight EV1 MF0UL21
    (0x02, 0x0F): 45,   # NTAG213
    (0x02, 0x11): 135,  # NTAG215
    (0x02, 0x13): 231,  # NTAG216
}


def _type2_page_count(version: "bytes | None") -> "int | None":
    """Total addressable page count for a Type 2 tag's GET_VERSION reply, or
    None when the chip is not NXP, the reply is malformed, or it answers with
    a storage-size code this table does not cover. Never guessed."""
    if version is None or len(version) != 8 or version[1] != 0x04:
        return None
    return _TYPE2_PAGE_COUNTS.get((version[3], version[6]))
```

- [ ] **Step 13: Run the page-count tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_nfc.py -k type2_page_count -v`
Expected: PASS

- [ ] **Step 14: Write the failing test for `_dump_type2_pages` against the fake chip**

Find how `tests/test_hal_real_nfc.py` constructs `RealNfcHAL` against a scripted fake SPI/GPIO
(it already does this for `_read_type2_ndef`/`_write_type2_ndef` — reuse that fixture). Append:

```python
def test_dump_type2_pages_full_coverage(real_hal_with_fake_tag):
    """real_hal_with_fake_tag is the existing fixture scripting a Type 2 tag
    that answers every Type 2 READ -- see the _read_type2_ndef tests above
    for how its fake replies are queued."""
    hal = real_hal_with_fake_tag
    pages = hal._dump_type2_pages(page_count=8)
    assert pages is not None
    assert len(pages) == 8
    assert all(len(p) == 4 for p in pages)


def test_dump_type2_pages_stops_on_a_failed_read():
    """A tag that stops answering mid-dump (e.g. it was lifted off the
    reader) must return the pages it got, not raise and not pad with zeros."""
    hal = real_hal_with_fake_tag_that_naks_after(page=4)
    pages = hal._dump_type2_pages(page_count=8)
    assert pages is not None
    assert len(pages) == 4
```

(Both fixtures are new helpers built the same way as the existing fake-chip fixtures in this
file — a list of canned SPI replies consumed in order; `real_hal_with_fake_tag_that_naks_after`
is the same fixture with its reply list truncated after the Nth Type 2 READ.)

- [ ] **Step 15: Run them, confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_nfc.py -k dump_type2_pages -v`
Expected: FAIL — `AttributeError: 'RealNfcHAL' object has no attribute '_dump_type2_pages'`

- [ ] **Step 16: Implement `_dump_type2_pages`**

Add directly below `_read_type2_block` in `flint/hal/real/nfc.py`:

```python
def _dump_type2_pages(self, page_count: int) -> "list[bytes] | None":
    """Reads every page from 0 to page_count-1 via the already-validated
    Type 2 READ (4 pages per call). Returns as many pages as it managed to
    read -- a failed read mid-dump (tag lifted, timing glitch) stops the
    loop and returns what came back so far, never raises and never pads
    with invented data. None only if not even page 0 answered."""
    pages: list[bytes] = []
    page = 0
    while page < page_count:
        block = self._read_type2_block(page)
        if block is None:
            break
        take = min(4, page_count - page)
        pages.extend(bytes(block[i * 4:(i + 1) * 4]) for i in range(take))
        page += 4
    return pages or None
```

- [ ] **Step 17: Run the dump tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_nfc.py -k dump_type2_pages -v`
Expected: PASS

- [ ] **Step 18: Wire both into `_poll_nfc_a`**

In `flint/hal/real/nfc.py`, inside `_poll_nfc_a` (the method already shown in the design spec),
right after the existing `version = self._read_type2_version() if sak == 0 else None` line, add:

```python
        pages = None
        pages_complete = False
        if sak == 0x00:
            page_count = _type2_page_count(version)
            if page_count:
                dumped = self._dump_type2_pages(page_count)
                if dumped is not None:
                    pages, pages_complete = dumped, len(dumped) == page_count
            elif ndef is not None and ndef.get("capacity"):
                # No known chip table entry (or no GET_VERSION answer): fall
                # back to the pages already proven reachable through the
                # NDEF area, explicitly marked incomplete.
                ndef_page_count = 4 + ndef["capacity"] // 4
                dumped = self._dump_type2_pages(ndef_page_count)
                if dumped is not None:
                    pages, pages_complete = dumped, False
```

And extend the `tag` dict built at the end of `_poll_nfc_a`:

```python
        if pages is not None:
            tag["pages"] = pages
            tag["pages_complete"] = pages_complete
```

- [ ] **Step 19: Run the full NFC HAL test suite**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py tests/test_hal_real_nfc.py -v`
Expected: PASS (all)

- [ ] **Step 20: Commit**

```bash
git add flint/hal/real/nfc.py tests/test_hal_real_nfc.py
git commit -m "feat(nfc): RealNfcHAL dumps a Type 2 tag's full page memory in scan()"
```

---

## Task 2: `.nfc` file format — `tools/nfc/_nfcfile.py`

**Files:**
- Create: `tools/nfc/_nfcfile.py`
- Test: `tests/test_nfc_file.py`
- Create fixtures: `tests/fixtures/nfc/ntag213_real_flipper.nfc`, `tests/fixtures/nfc/mifare_classic_1k_momentum.nfc` (hand-built from the documented format, matching the examples in Momentum's `documentation/file_formats/NfcFileFormats.md`)

- [ ] **Step 1: Write the failing round-trip test for a generic ISO14443-3A file**

Create `tests/test_nfc_file.py`:

```python
import pytest
from tools.nfc._nfcfile import (
    NfcFileError, build_iso14443_3a, build_iso14443_4a, build_mifare_classic,
    build_mifare_desfire, build_ntag_ultralight, build_emv_extension,
    parse_text, parse_path, write_path,
)


def test_iso14443_3a_round_trip():
    f = build_iso14443_3a(uid=bytes.fromhex("34196D4114"), atqa=bytes.fromhex("0044"), sak=0x00)
    text = f.to_text()
    parsed = parse_text(text)
    assert parsed.filetype == "Flipper NFC device"
    assert parsed.version == 4
    assert parsed.device_type == "ISO14443-3A"
    assert parsed.uid == bytes.fromhex("34196D4114")
    assert parsed.get("ATQA") == "00 44"
    assert parsed.get("SAK") == "00"
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `.venv/bin/pytest tests/test_nfc_file.py::test_iso14443_3a_round_trip -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tools.nfc._nfcfile'`

- [ ] **Step 3: Implement the `NfcFile` core (parse, line storage, `to_text`) and `build_iso14443_3a`**

Create `tools/nfc/_nfcfile.py`:

```python
"""Flipper `.nfc` file format (Version 4): parse and write all five
documented Device types, plus flint's own EMV extension (a distinct
Filetype header, since the real format has no EMV device type). Pure logic:
no drawing, no HAL. See documentation/file_formats/NfcFileFormats.md in the
Momentum source tree for the format this ports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

STANDARD_FILETYPE = "Flipper NFC device"
EMV_FILETYPE = "flint EMV device"
STANDARD_DEVICE_TYPES = (
    "ISO14443-3A", "ISO14443-3B", "ISO14443-4A",
    "NTAG/Ultralight", "Mifare Classic", "Mifare DESFire",
)


class NfcFileError(Exception):
    """A .nfc file could not be parsed or is not one flint recognises.
    str(exc) is a user-facing message."""


def _hex(data: bytes) -> str:
    return " ".join(f"{b:02X}" for b in data)


@dataclass
class NfcFile:
    """One .nfc file as an ordered list of lines, so fields flint does not
    understand survive a parse -> write round trip unchanged. A comment
    line is stored as ("#", the raw line text); every other line is stored
    as (key, value) from "Key: Value". Filetype/Version/Device type/UID are
    ordinary entries here, looked up by the properties below."""

    lines: list[tuple[str, str]] = field(default_factory=list)

    def get(self, key: str) -> "str | None":
        for k, v in self.lines:
            if k == key:
                return v
        return None

    def set(self, key: str, value: str) -> None:
        for i, (k, _) in enumerate(self.lines):
            if k == key:
                self.lines[i] = (key, value)
                return
        self.lines.append((key, value))

    def get_prefixed(self, prefix: str) -> list[tuple[str, str]]:
        """Entries whose key starts with `prefix` (e.g. "Block " or "Page "),
        in file order -- used for the repeated Block N / Page N lines."""
        return [(k, v) for k, v in self.lines if k.startswith(prefix)]

    @property
    def filetype(self) -> str:
        return self.get("Filetype") or ""

    @property
    def version(self) -> int:
        raw = self.get("Version")
        return int(raw) if raw and raw.isdigit() else 0

    @property
    def device_type(self) -> str:
        return self.get("Device type") or ""

    @property
    def uid(self) -> bytes:
        raw = (self.get("UID") or "").replace(" ", "")
        return bytes.fromhex(raw) if raw else b""

    @property
    def is_emv_extension(self) -> bool:
        return self.filetype == EMV_FILETYPE

    def to_text(self) -> str:
        out = [raw if k == "#" else f"{k}: {v}" for k, raw in self.lines for k in (k,)]
        return "\n".join(out) + "\n"


def parse_text(text: str) -> NfcFile:
    lines: list[tuple[str, str]] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw.lstrip().startswith("#"):
            lines.append(("#", raw))
            continue
        if ":" not in raw:
            raise NfcFileError(f"malformed line (expected 'Key: Value'): {raw!r}")
        key, _, value = raw.partition(":")
        lines.append((key.strip(), value.strip()))
    result = NfcFile(lines=lines)
    if result.filetype not in (STANDARD_FILETYPE, EMV_FILETYPE):
        raise NfcFileError(f"unrecognised Filetype: {result.filetype!r}")
    if result.filetype == STANDARD_FILETYPE and result.device_type not in STANDARD_DEVICE_TYPES:
        raise NfcFileError(f"unrecognised Device type: {result.device_type!r}")
    return result


def parse_path(path: Path) -> NfcFile:
    try:
        text = path.read_text()
    except OSError as exc:
        raise NfcFileError(f"could not read {path.name}: {exc}") from exc
    return parse_text(text)


def write_path(path: Path, nfc_file: NfcFile) -> None:
    path.write_text(nfc_file.to_text())


def build_iso14443_3a(uid: bytes, atqa: bytes, sak: int) -> NfcFile:
    return NfcFile(lines=[
        ("Filetype", STANDARD_FILETYPE),
        ("Version", "4"),
        ("Device type", "ISO14443-3A"),
        ("UID", _hex(uid)),
        ("ATQA", _hex(atqa)),
        ("SAK", f"{sak:02X}"),
    ])
```

(The `to_text()` list comprehension above is written oddly to keep `k` bound per-line for the
`"#" if k == "#"` check while still using `raw`/`v` as the second tuple element — on review, write
it the plain way instead: a small `for` loop. Replace it now, before running tests, with:)

```python
    def to_text(self) -> str:
        out = []
        for k, v in self.lines:
            out.append(v if k == "#" else f"{k}: {v}")
        return "\n".join(out) + "\n"
```

- [ ] **Step 4: Run the ISO14443-3A test, confirm it passes**

Run: `.venv/bin/pytest tests/test_nfc_file.py::test_iso14443_3a_round_trip -v`
Expected: PASS

- [ ] **Step 5: Write the failing tests for ISO14443-4A, Mifare Classic, and Mifare DESFire builders**

Append to `tests/test_nfc_file.py`:

```python
def test_iso14443_4a_round_trip():
    f = build_iso14443_4a(uid=bytes.fromhex("04486A3233"), atqa=bytes.fromhex("0344"),
                           sak=0x20, ats=bytes.fromhex("067577810280"))
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "ISO14443-4A"
    assert parsed.get("ATS") == "06 75 77 81 02 80"


def test_mifare_classic_unknown_blocks_use_question_marks():
    f = build_mifare_classic(uid=bytes.fromhex("BAE27C9D"), atqa=bytes.fromhex("0002"),
                              sak=0x18, classic_type="4K", block_count=256)
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "Mifare Classic"
    assert parsed.get("Mifare Classic type") == "4K"
    assert parsed.get("Block 0") == "??"
    assert parsed.get("Block 255") == "??"
    assert len(parsed.get_prefixed("Block ")) == 256


def test_mifare_desfire_round_trip():
    f = build_mifare_desfire(uid=bytes.fromhex("042F190ACD6680"), atqa=bytes.fromhex("0344"),
                              sak=0x20, ats=bytes.fromhex("067577810280"))
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "Mifare DESFire"
    assert parsed.get("ATS") == "06 75 77 81 02 80"
```

- [ ] **Step 6: Run them, confirm they fail**

Run: `.venv/bin/pytest tests/test_nfc_file.py -k "4a_round_trip or classic_unknown or desfire" -v`
Expected: FAIL — `ImportError` for each missing builder

- [ ] **Step 7: Implement the three builders**

Append to `tools/nfc/_nfcfile.py`:

```python
def build_iso14443_4a(uid: bytes, atqa: bytes, sak: int, ats: bytes) -> NfcFile:
    f = build_iso14443_3a(uid, atqa, sak)
    f.set("Device type", "ISO14443-4A")
    f.set("ATS", _hex(ats))
    return f


def build_mifare_classic(uid: bytes, atqa: bytes, sak: int, classic_type: str, block_count: int) -> NfcFile:
    """`block_count` is the card's full block count (256 for 4K, 64 for 1K,
    20 for Mini) -- every block is written as '??' (unknown), exactly as a
    real Flipper writes a Classic card it has no keys for. No sector data
    is ever read in subproject A -- see issue #224."""
    f = build_iso14443_3a(uid, atqa, sak)
    f.set("Device type", "Mifare Classic")
    f.set("Mifare Classic type", classic_type)
    f.set("Data format version", "2")
    for i in range(block_count):
        f.set(f"Block {i}", "??")
    return f


def build_mifare_desfire(uid: bytes, atqa: bytes, sak: int, ats: bytes) -> NfcFile:
    """flint has no DESFire application-layer support; this writes only the
    ISO14443-4A header fields a DESFire card also answers with."""
    f = build_iso14443_4a(uid, atqa, sak, ats)
    f.set("Device type", "Mifare DESFire")
    return f
```

- [ ] **Step 8: Run them, confirm they pass**

Run: `.venv/bin/pytest tests/test_nfc_file.py -k "4a_round_trip or classic_unknown or desfire" -v`
Expected: PASS

- [ ] **Step 9: Write the failing test for the NTAG/Ultralight builder (partial vs. full dump)**

Append to `tests/test_nfc_file.py`:

```python
def test_ntag_ultralight_full_dump():
    pages = [bytes([i, i, i, i]) for i in range(45)]
    f = build_ntag_ultralight(uid=bytes.fromhex("0485905412"), atqa=bytes.fromhex("0044"), sak=0x00,
                               ntag_type="NTAG213", pages=pages, pages_complete=True)
    parsed = parse_text(f.to_text())
    assert parsed.device_type == "NTAG/Ultralight"
    assert parsed.get("NTAG/Ultralight type") == "NTAG213"
    assert parsed.get("Pages total") == "45"
    assert parsed.get("Pages read") == "45"
    assert parsed.get("Page 0") == "00 00 00 00"
    assert parsed.get("Page 44") == "2C 2C 2C 2C"


def test_ntag_ultralight_partial_dump_does_not_invent_pages():
    pages = [bytes([i, i, i, i]) for i in range(8)]   # only the NDEF-area pages
    f = build_ntag_ultralight(uid=bytes.fromhex("0485905412"), atqa=bytes.fromhex("0044"), sak=0x00,
                               ntag_type=None, pages=pages, pages_complete=False)
    parsed = parse_text(f.to_text())
    assert parsed.get("Pages total") == "8"   # honest: what we actually read, not an invented total
    assert parsed.get("Pages read") == "8"
    assert parsed.get("NTAG/Ultralight type") is None   # unknown chip -- never guessed
    assert len(parsed.get_prefixed("Page ")) == 8
```

- [ ] **Step 10: Run them, confirm they fail**

Run: `.venv/bin/pytest tests/test_nfc_file.py -k ntag_ultralight -v`
Expected: FAIL — `ImportError: cannot import name 'build_ntag_ultralight'`

- [ ] **Step 11: Implement `build_ntag_ultralight`**

Append to `tools/nfc/_nfcfile.py`:

```python
def build_ntag_ultralight(
    uid: bytes, atqa: bytes, sak: int, ntag_type: "str | None",
    pages: list[bytes], pages_complete: bool,
) -> NfcFile:
    """`pages_complete=False` means `pages` only covers what the HAL
    actually read (the NDEF area) -- 'Pages total'/'Pages read' report that
    real count, not a guessed full-memory size, per the project rule against
    filling hardware gaps with assumptions. `ntag_type` is None when the
    chip did not answer GET_VERSION or isn't in the HAL's known-chip table;
    the field is then omitted rather than written with a guess."""
    f = build_iso14443_3a(uid, atqa, sak)
    f.set("Device type", "NTAG/Ultralight")
    f.set("Data format version", "2")
    if ntag_type:
        f.set("NTAG/Ultralight type", ntag_type)
    f.set("Pages total", str(len(pages)))
    f.set("Pages read", str(len(pages)))
    for i, page in enumerate(pages):
        f.set(f"Page {i}", _hex(page))
    return f
```

- [ ] **Step 12: Run them, confirm they pass**

Run: `.venv/bin/pytest tests/test_nfc_file.py -k ntag_ultralight -v`
Expected: PASS

- [ ] **Step 13: Write the failing tests for the EMV extension and for malformed/unknown input**

Append to `tests/test_nfc_file.py`:

```python
def test_emv_extension_has_its_own_filetype_and_extra_fields():
    f = build_emv_extension(
        uid=bytes.fromhex("0411223344"), atqa=bytes.fromhex("0344"), sak=0x20,
        ats=bytes.fromhex("067577810280"),
        pan="4111 1111 1111 1111", expiry="12/28", cardholder="J DOE", aid="A0000000031010",
    )
    parsed = parse_text(f.to_text())
    assert parsed.filetype == "flint EMV device"
    assert parsed.is_emv_extension is True
    assert parsed.device_type == "ISO14443-4A"   # still a valid standard device type underneath
    assert parsed.get("PAN") == "4111 1111 1111 1111"
    assert parsed.get("Cardholder") == "J DOE"
    assert "# flint-only extension" in f.to_text()


def test_parse_rejects_unknown_filetype():
    with pytest.raises(NfcFileError):
        parse_text("Filetype: Something Else\nVersion: 1\n")


def test_parse_rejects_malformed_line():
    with pytest.raises(NfcFileError):
        parse_text("Filetype: Flipper NFC device\nVersion 4\n")  # missing colon


def test_parse_rejects_unknown_device_type():
    with pytest.raises(NfcFileError):
        parse_text("Filetype: Flipper NFC device\nVersion: 4\nDevice type: Something Else\n")
```

- [ ] **Step 14: Run them, confirm they fail**

Run: `.venv/bin/pytest tests/test_nfc_file.py -k "emv_extension or rejects" -v`
Expected: FAIL — `ImportError: cannot import name 'build_emv_extension'`

- [ ] **Step 15: Implement `build_emv_extension`** (the rejection tests already pass once `parse_text`
exists from Step 3 — only the builder is missing)

Append to `tools/nfc/_nfcfile.py`:

```python
def build_emv_extension(
    uid: bytes, atqa: bytes, sak: int, ats: bytes,
    pan: "str | None", expiry: "str | None", cardholder: "str | None", aid: "str | None",
) -> NfcFile:
    """flint-only: the real .nfc format has no EMV device type (Flipper's
    EMV plugin derives PAN/expiry/name live, it never stores them). This
    uses a distinct Filetype so a real Flipper/Momentum that receives this
    file does not mistake it for one of its own five standard types -- it
    is explicitly not meant to round-trip there."""
    return NfcFile(lines=[
        ("Filetype", EMV_FILETYPE),
        ("Version", "4"),
        ("Device type", "ISO14443-4A"),
        ("UID", _hex(uid)),
        ("ATQA", _hex(atqa)),
        ("SAK", f"{sak:02X}"),
        ("ATS", _hex(ats)),
        ("#", "# flint-only extension, not part of the Flipper format"),
        ("PAN", pan or ""),
        ("Expiry", expiry or ""),
        ("Cardholder", cardholder or ""),
        ("AID", aid or ""),
    ])
```

- [ ] **Step 16: Run all of `test_nfc_file.py`, confirm every test passes**

Run: `.venv/bin/pytest tests/test_nfc_file.py -v`
Expected: PASS (all)

- [ ] **Step 17: Write the failing fixture round-trip test (a file shaped like a real Flipper export)**

Create `tests/fixtures/nfc/ntag213_real_flipper.nfc` with exactly the documented example from
Momentum's `documentation/file_formats/NfcFileFormats.md` (NTAG/Ultralight section), trimmed to
8 data pages for a short fixture:

```
Filetype: Flipper NFC device
Version: 4
Device type: NTAG/Ultralight
UID: 04 85 90 54 12 98 23
ATQA: 00 44
SAK: 00
Data format version: 2
NTAG/Ultralight type: NTAG216
Signature: 1B 84 EB 70 BD 4C BD 1B 1D E4 98 0B 18 58 BD 7C 72 85 B4 E4 7B 38 8E 96 CF 88 6B EE A3 43 AD 90
Mifare version: 00 04 04 02 01 00 13 03
Counter 0: 0
Tearing 0: 00
Pages total: 8
Pages read: 8
Page 0: 04 85 92 9B
Page 1: 8A A0 61 81
Page 2: CA 48 0F 00
Page 3: E1 10 6D 00
Page 4: 03 0A D1 01
Page 5: 06 55 03 65
Page 6: 78 2E 63 6F
Page 7: 6D 00 00 00
Failed authentication attempts: 0
```

Append to `tests/test_nfc_file.py`:

```python
from pathlib import Path

_FIXTURES = Path(__file__).parent / "fixtures" / "nfc"


def test_real_flipper_fixture_round_trips_unknown_fields():
    original = parse_path(_FIXTURES / "ntag213_real_flipper.nfc")
    assert original.get("Signature") is not None
    assert original.get("Counter 0") == "0"
    # Rewriting unchanged must keep every field this module does not
    # understand -- Signature/Mifare version/Counter/Tearing/Failed
    # authentication attempts are not modelled by any builder above.
    rewritten = parse_text(original.to_text())
    assert rewritten.get("Signature") == original.get("Signature")
    assert rewritten.get("Failed authentication attempts") == "0"
    assert rewritten.get("Page 3") == "E1 10 6D 00"
```

- [ ] **Step 18: Run it, confirm it fails only if the fixture file is missing — then create it and re-run**

Run: `.venv/bin/pytest tests/test_nfc_file.py::test_real_flipper_fixture_round_trips_unknown_fields -v`
Expected: once the fixture file from Step 17 exists, this PASSES immediately — the generic
line-preserving `NfcFile`/`parse_text`/`to_text()` from Step 3 already handles any field it does
not model, with no extra code needed. If it fails, re-check the fixture file's exact formatting
(colons, spacing) against the snippet above.

- [ ] **Step 19: Commit**

```bash
git add tools/nfc/_nfcfile.py tests/test_nfc_file.py tests/fixtures/nfc/ntag213_real_flipper.nfc
git commit -m "feat(nfc): add the Flipper .nfc file format parser/writer"
```

---

## Task 3: Saved library — `tools/nfc/_library.py`

**Files:**
- Create: `tools/nfc/_library.py`
- Test: `tests/test_nfc_library.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_nfc_library.py`:

```python
import pytest
from pathlib import Path
from tools.nfc._library import Library, clean_name
from tools.nfc._nfcfile import NfcFileError, build_iso14443_3a


@pytest.fixture
def lib(tmp_path):
    return Library(user_root=tmp_path / "nfc")


def test_clean_name_strips_unsafe_characters_and_truncates():
    assert clean_name("My Card! #1") == "My Card 1"
    assert len(clean_name("x" * 40)) == 24


def test_save_list_open_round_trip(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("My Classic Card", f)
    assert path.name == "My Classic Card.nfc"
    assert lib.listing() == ["My Classic Card.nfc"]
    reopened = lib.open("My Classic Card.nfc")
    assert reopened.uid == f.uid


def test_names_cannot_escape_user_root(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("../../etc/evil", f)
    assert lib.user_root.resolve() in path.resolve().parents


def test_resolve_rejects_a_path_outside_user_root(lib, tmp_path):
    outside = tmp_path / "outside.nfc"
    outside.write_text("Filetype: Flipper NFC device\nVersion: 4\nDevice type: ISO14443-3A\nUID: 00\n")
    assert lib.resolve("../outside.nfc") is None


def test_rename_and_delete(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("Old Name", f)
    renamed = lib.rename(path, "New Name")
    assert renamed.name == "New Name.nfc"
    assert lib.listing() == ["New Name.nfc"]
    lib.delete(renamed)
    assert lib.listing() == []


def test_open_unreadable_file_raises_nfcfileerror(lib):
    lib.user_root.mkdir(parents=True)
    (lib.user_root / "Broken.nfc").write_text("not a real file\n")
    with pytest.raises(NfcFileError):
        lib.open("Broken.nfc")


def test_listing_ignores_non_nfc_files_and_hidden_files(lib):
    lib.user_root.mkdir(parents=True)
    (lib.user_root / "notes.txt").write_text("x")
    (lib.user_root / ".hidden.nfc").write_text("x")
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    lib.save("Real Card", f)
    assert lib.listing() == ["Real Card.nfc"]
```

- [ ] **Step 2: Run them, confirm they fail**

Run: `.venv/bin/pytest tests/test_nfc_library.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tools.nfc._library'`

- [ ] **Step 3: Implement `tools/nfc/_library.py`**

```python
"""Saved NFC tags: a browsable folder of Flipper .nfc files under
~/.flint/nfc. Mirrors tools/ir/_library.py. No drawing."""
from __future__ import annotations

import re
from pathlib import Path

from tools.nfc._nfcfile import NfcFile, parse_path, write_path

USER_ROOT = Path.home() / ".flint" / "nfc"
MAX_NAME = 24
_SAFE = re.compile(r"[^A-Za-z0-9 ._()+-]")


def clean_name(name: str) -> str:
    return " ".join(_SAFE.sub("", name).split())[:MAX_NAME]


class Library:
    def __init__(self, user_root: "Path | None" = None) -> None:
        self.user_root = USER_ROOT if user_root is None else user_root

    def listing(self) -> list[str]:
        if not self.user_root.is_dir():
            return []
        return sorted(
            (p.name for p in self.user_root.iterdir()
             if p.is_file() and p.suffix.lower() == ".nfc" and not p.name.startswith(".")),
            key=str.lower,
        )

    def resolve(self, filename: str) -> "Path | None":
        p = self.user_root / filename
        if p.is_file() and self.user_root.resolve() in p.resolve().parents:
            return p
        return None

    def open(self, filename: str) -> NfcFile:
        path = self.resolve(filename)
        if path is None:
            from tools.nfc._nfcfile import NfcFileError
            raise NfcFileError(f"{filename} not found")
        return parse_path(path)

    def save(self, name: str, nfc_file: NfcFile) -> Path:
        clean = clean_name(name)
        if not clean:
            raise ValueError("name must not be empty")
        self.user_root.mkdir(parents=True, exist_ok=True)
        path = self.user_root / f"{clean}.nfc"
        write_path(path, nfc_file)
        return path

    def rename(self, path: Path, new_name: str) -> Path:
        clean = clean_name(new_name)
        if not clean:
            raise ValueError("name must not be empty")
        if self.user_root.resolve() not in path.resolve().parents:
            raise ValueError("cannot rename a file outside the library")
        dest = self.user_root / f"{clean}.nfc"
        path.rename(dest)
        return dest

    def delete(self, path: Path) -> None:
        if self.user_root.resolve() not in path.resolve().parents:
            raise ValueError("cannot delete a file outside the library")
        path.unlink(missing_ok=True)
```

- [ ] **Step 4: Run the tests, confirm they pass**

Run: `.venv/bin/pytest tests/test_nfc_library.py -v`
Expected: PASS (all)

- [ ] **Step 5: Commit**

```bash
git add tools/nfc/_library.py tests/test_nfc_library.py
git commit -m "feat(nfc): add the Saved .nfc library (list/open/save/rename/delete)"
```

---

## Task 4: `NFC` tool skeleton — Home screen and tool contract

**Files:**
- Create: `tools/nfc/nfc.py`
- Test: `tests/test_nfc_tool.py`

- [ ] **Step 1: Write the failing registration/contract tests**

Create `tests/test_nfc_tool.py`:

```python
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.nfc.nfc import NfcTool
    return NfcTool()


def test_nfc_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("nfc")
    assert t is not None
    assert t.name == "NFC"
    assert t.category == "NFC"


def test_nfc_tool_init_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016


def test_nfc_tool_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_nfc_tool_renders_home(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_tool_home_navigation_enters_read(tool, ctx):
    tool.init(ctx)
    assert tool._screen == "home"
    tool.on_key(ctx, "OK")   # Home's first row is Read
    assert tool._screen == "read"
    tool.on_key(ctx, "BACK")
    assert tool._screen == "home"
    tool.deinit(ctx)
```

- [ ] **Step 2: Run them, confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tools.nfc.nfc'`

- [ ] **Step 3: Implement the tool skeleton with a Home screen only**

Create `tools/nfc/nfc.py`:

```python
"""NFC (subproject A): Home -> Read / Saved / Write, backed by the Flipper
.nfc file format (tools/nfc/_nfcfile.py) and the Saved library
(tools/nfc/_library.py). Replaces nfc_scan.py and nfc_ndef_writer.py.
"""
from __future__ import annotations

from typing import Any

from flint.core.tool import flint_tool
from flint.ui.key_hints import render_key_hints, HINT_H
from flint.ui.primitives import draw_tool_header, HEADER_H
from flint.ui.theme import Theme
from pixie.widgets import CardGlyph, ScrollableTable, ROW_H
from tools.nfc._library import Library

_HOME_ROWS = (
    ("Read", "Scan any tag"),
    ("Saved", "Your saved tags"),
    ("Write", "Write a new tag"),
)
_PAD_X = 4
_PAD_Y = 4


@flint_tool
class NfcTool:
    id       = "nfc"
    name     = "NFC"
    category = "NFC"
    icon     = None
    help_text = """\
# NFC
Read, save and write NFC-A tags (ISO 14443-A), in the same .nfc file
format as a Flipper Zero.

# Controls
OK      Open the selected item / primary action
UP DOWN Move
BACK    Exit
"""

    def __init__(self, library: "Library | None" = None) -> None:
        self._lib = library or Library()
        self._ctx: Any = None
        self._screen = "home"
        self._home_sel = 0
        self._table = ScrollableTable(columns=[""], col_widths=[200])

    def init(self, ctx: Any) -> None:
        self._ctx = ctx
        self._screen = "home"
        self._home_sel = 0

    def deinit(self, ctx: Any) -> None:
        pass

    def render(self, c: Any, img: Any, theme: Any = None) -> None:
        if self._screen == "home":
            self._render_home(c, img, theme)
            return
        # Read/Saved/Write screens are added in later tasks; until then,
        # falling back to Home keeps the tool contract-valid.
        self._render_home(c, img, theme)

    def _render_home(self, c: Any, img: Any, theme: Any) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "NFC", title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        self._table.rows = [[f"{label} — {sub}"] for label, sub in _HOME_ROWS]
        self._table.selected_index = self._home_sel
        self._table.render(c, img, (0, content_top, w, content_bottom - content_top))
        render_key_hints(c, img, hints=[("OK", "Open"), ("BACK", "Exit")], text_color=t.muted)

    def on_key(self, ctx: Any, key: str) -> "str | None":
        if self._screen == "home":
            if key in ("UP", "DOWN"):
                step = -1 if key == "UP" else 1
                self._home_sel = max(0, min(self._home_sel + step, len(_HOME_ROWS) - 1))
                return None
            if key == "OK":
                self._screen = ("read", "saved", "write")[self._home_sel]
                return None
            if key == "BACK":
                return "BACK"
            return None
        if key == "BACK":
            self._screen = "home"
            return None
        return None
```

- [ ] **Step 4: Run the tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -v`
Expected: PASS (all)

- [ ] **Step 5: Commit**

```bash
git add tools/nfc/nfc.py tests/test_nfc_tool.py
git commit -m "feat(nfc): add the NFC tool skeleton with a Home screen"
```

---

## Task 5: Read screen

**Files:**
- Modify: `tools/nfc/nfc.py`
- Test: `tests/test_nfc_tool.py`

- [ ] **Step 1: Write the failing tests for Read's states**

Append to `tests/test_nfc_tool.py`:

```python
def test_read_screen_waiting_then_lists_tags(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    assert tool._screen == "read"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # waiting state must not crash before any tag is found
    tool._read_tags = [{"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8}]
    tool.render(draw, img)   # tag-list state
    tool.deinit(ctx)


def test_read_detail_save_writes_an_nfc_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    tool._read_tags = [{"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8}]
    tool.on_key(ctx, "OK")  # open detail for the (only) selected tag
    assert tool._screen == "read_detail"
    tool.on_key(ctx, "OK")  # Save
    assert tool._lib.listing() != []
    tool.deinit(ctx)
```

- [ ] **Step 2: Run them, confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -k read -v`
Expected: FAIL — `AttributeError: 'NfcTool' object has no attribute '_read_tags'`

- [ ] **Step 3: Implement the Read screen**

Port `_SAK_FAMILY`, `_family_for_sak`, `_CHIP_NAMES`, `_chip_name` verbatim from the current
`tools/nfc/nfc_scan.py` (they are pure helpers, unchanged) into `tools/nfc/nfc.py`, and add the
state machine. Replace the `__init__`/`render`/`on_key` bodies in `tools/nfc/nfc.py`:

```python
import threading
import time
from pixie.widgets import ButtonPad, CardGlyph, PadButton, RadarPulse, ScrollableTable, StatCard, StatsGrid, ROW_H
from pixie.screens.detail_screen import DetailField, DetailScreen
from tools.nfc._nfcfile import build_iso14443_3a, build_iso14443_4a, build_mifare_classic, build_mifare_desfire, build_ntag_ultralight
from tools.nfc._visuals import anim_phase, draw_error, draw_waiting
from tools.nfc._ndef import NdefError, parse_message

_POLL_TIMEOUT_S = 0.5
_POLL_PAUSE_S = 0.3
_JOIN_TIMEOUT_S = 1.0

# ... (_SAK_FAMILY, _family_for_sak, _CHIP_NAMES, _chip_name pasted here unchanged from nfc_scan.py)

_MIFARE_CLASSIC_BLOCKS = {0x08: 64, 0x09: 20, 0x18: 256, 0x28: 64, 0x38: 256}


def _ndef_summary(tag: dict) -> str:
    ndef = tag.get("ndef")
    if not ndef:
        return "-"
    message = ndef.get("message")
    if not message:
        return "empty" if ndef.get("readable") else "locked"
    try:
        records = parse_message(message)
    except NdefError:
        return f"{len(message)}B"
    first = next((r for r in records if r.summary), None)
    return (first.summary if first else f"{len(message)}B")[:40]


def _nfc_file_for_tag(tag: dict):
    """Builds the right .nfc device type for a scanned tag, per the design
    spec's Write rules table: Type 2 gets a full dump when scan() provided
    one, Classic gets '??' blocks sized from its SAK, everything else (plain
    ISO14443-3A, ISO-DEP/DESFire) gets its header fields only."""
    uid = bytes(int(b, 16) for b in tag["uid"].split(":"))
    atqa = bytes.fromhex((tag.get("atqa") or "00 00").replace(":", "").replace(" ", "")) or b"\x00\x00"
    sak = tag.get("sak") or 0
    family = _family_for_sak(sak)
    if sak == 0x00:
        pages = tag.get("pages") or []
        chip = _chip_name(tag["version"]) if tag.get("version") else None
        return build_ntag_ultralight(uid, atqa, sak, chip, pages, bool(tag.get("pages_complete")))
    if family and "MIFARE Classic" in family:
        block_count = _MIFARE_CLASSIC_BLOCKS.get(sak, 64)
        classic_type = "4K" if block_count == 256 else ("Mini" if block_count == 20 else "1K")
        return build_mifare_classic(uid, atqa, sak, classic_type, block_count)
    if tag.get("ats"):
        return build_iso14443_4a(uid, atqa, sak, tag["ats"])
    return build_iso14443_3a(uid, atqa, sak)


class NfcTool:
    # ... id/name/category/icon/help_text unchanged from Task 4 ...

    def __init__(self, library=None) -> None:
        self._lib = library or Library()
        self._ctx = None
        self._screen = "home"
        self._home_sel = 0
        self._table = ScrollableTable(columns=[""], col_widths=[200])
        self._read_tags: list[dict] = []
        self._read_table = ScrollableTable(columns=["TYPE", "UID", "NDEF"], col_widths=[50, 160, 90])
        self._read_sel = 0
        self._read_detail_uid: "str | None" = None
        self._read_save_msg: "tuple[str, str] | None" = None
        self._read_saving = False
        self._read_stop = threading.Event()
        self._read_thread: "threading.Thread | None" = None
        self._read_error: "str | None" = None
        self._read_flash_until = 0.0   # monotonic deadline: CardGlyph(found=True) flashes until this

    def init(self, ctx) -> None:
        self._ctx = ctx
        self._screen = "home"
        self._home_sel = 0

    def deinit(self, ctx) -> None:
        self._stop_read()

    def render(self, c, img, theme=None) -> None:
        if self._screen == "home":
            self._render_home(c, img, theme)
        elif self._screen == "read":
            self._render_read(c, img, theme)
        elif self._screen == "read_detail":
            self._render_read_detail(c, img, theme)
        else:
            self._render_home(c, img, theme)

    def on_key(self, ctx, key: str) -> "str | None":
        if self._screen == "home":
            return self._on_key_home(key)
        if self._screen == "read":
            return self._on_key_read(ctx, key)
        if self._screen == "read_detail":
            return self._on_key_read_detail(key)
        if key == "BACK":
            self._screen = "home"
        return None

    def _on_key_home(self, key: str) -> "str | None":
        if key in ("UP", "DOWN"):
            step = -1 if key == "UP" else 1
            self._home_sel = max(0, min(self._home_sel + step, len(_HOME_ROWS) - 1))
            return None
        if key == "OK":
            self._screen = ("read", "saved", "write")[self._home_sel]
            if self._screen == "read":
                self._start_read()
            return None
        if key == "BACK":
            return "BACK"
        return None

    # -- Read ------------------------------------------------------------- #

    def _start_read(self) -> None:
        self._read_tags = []
        self._read_sel = 0
        self._read_error = None
        self._read_stop.clear()
        self._read_thread = threading.Thread(target=self._read_worker, daemon=True)
        self._read_thread.start()

    def _stop_read(self) -> None:
        self._read_stop.set()
        thread = self._read_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=_JOIN_TIMEOUT_S)

    def _read_worker(self) -> None:
        try:
            caps = self._ctx.hal.nfc_capabilities()
            if not caps.get("has_nfc"):
                self._read_error = str(caps.get("error") or "No NFC hardware detected")
                return
            while not self._read_stop.is_set():
                tags = self._ctx.hal.nfc_scan(timeout_s=_POLL_TIMEOUT_S)
                if self._read_stop.is_set():
                    break
                for tag in tags:
                    if not any(t["uid"] == tag["uid"] for t in self._read_tags):
                        self._read_tags.append(tag)
                        self._read_flash_until = time.monotonic() + 1.0   # CardGlyph flash, Step 3 below
                    else:
                        idx = next(i for i, t in enumerate(self._read_tags) if t["uid"] == tag["uid"])
                        self._read_tags[idx] = tag
                if tags:
                    self._read_stop.wait(_POLL_PAUSE_S)
        except Exception as exc:
            self._read_error = str(exc) or type(exc).__name__

    def _render_read(self, c, img, theme) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "NFC - READ", title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        body = (_PAD_X, content_top, w - 2 * _PAD_X, content_bottom - content_top)

        if self._read_error:
            draw_error(c, img, t, body, self._read_error)
            render_key_hints(c, img, hints=[("BACK", "Back")], text_color=t.muted)
            return
        if not self._read_tags:
            draw_waiting(c, img, t, body, "Place a tag on the reader", ["Hold a tag or card flat", "on the reader."])
            render_key_hints(c, img, hints=[("BACK", "Back")], text_color=t.muted)
            return

        flashing = time.monotonic() < self._read_flash_until
        list_top = content_top
        if flashing:
            CardGlyph(found=True, phase=anim_phase()).render(c, img, (w - 26, content_top, 22, 22))
        self._read_table.rows = [
            [tag["type"], tag["uid"], _ndef_summary(tag)] for tag in self._read_tags
        ]
        self._read_table.selected_index = self._read_sel
        self._read_table.render(c, img, (0, list_top, w, content_bottom - list_top))
        render_key_hints(c, img, hints=[("OK", "Details"), ("BACK", "Back")], text_color=t.muted)

    def _on_key_read(self, ctx, key: str) -> "str | None":
        if key in ("UP", "DOWN") and self._read_tags:
            step = -1 if key == "UP" else 1
            self._read_sel = max(0, min(self._read_sel + step, len(self._read_tags) - 1))
            return None
        if key == "OK" and self._read_tags:
            self._read_detail_uid = self._read_tags[self._read_sel]["uid"]
            self._read_save_msg = None
            self._screen = "read_detail"
            return None
        if key == "BACK":
            self._stop_read()
            self._screen = "home"
            return None
        return None

    def _current_read_tag(self) -> "dict | None":
        return next((t for t in self._read_tags if t["uid"] == self._read_detail_uid), None)

    def _detail_button_pad(self) -> "ButtonPad":
        return ButtonPad(buttons=[PadButton(key="save", label="Save", glyph="text", col=0, row=0)])

    def _render_read_detail(self, c, img, theme) -> None:
        t = theme or Theme()
        tag = self._current_read_tag()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "TAG DETAILS", title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        if tag is None:
            render_key_hints(c, img, hints=[("BACK", "Back")], text_color=t.muted)
            return

        pages = tag.get("pages")
        page_stat = f"{len(pages)}/{len(pages)}" if pages and tag.get("pages_complete") else \
            (f"{len(pages)} (partial)" if pages else "-")
        cards = [
            StatCard("UID", tag["uid"]),
            StatCard("TYPE", _family_for_sak(tag.get("sak")) or tag["type"]),
            StatCard("NDEF", _ndef_summary(tag)),
            StatCard("PAGES", page_stat),
        ]
        grid_h = 72
        StatsGrid(cards=cards).render(c, img, (0, content_top, w, grid_h))

        pad_top = content_top + grid_h + _PAD_Y
        pad_h = h - HINT_H - _PAD_Y - pad_top
        pad = self._detail_button_pad()
        pad.active = "save" if self._read_saving else None
        pad.render(c, img, (_PAD_X, pad_top, w - 2 * _PAD_X, pad_h))

        if self._read_save_msg:
            from flint.display.config import _default_font
            label, value = self._read_save_msg
            msg = "Saved: " + value if label == "SAVED" else value
            c.text((_PAD_X, h - HINT_H - 12), msg[:40], font=_default_font(t.font_size_xs), fill=t.muted)

        render_key_hints(c, img, hints=[("OK", "Save"), ("BACK", "Back")], text_color=t.muted)

    def _on_key_read_detail(self, key: str) -> "str | None":
        if key == "OK":
            tag = self._current_read_tag()
            if tag is not None:
                self._read_saving = True
                try:
                    nfc_file = _nfc_file_for_tag(tag)
                    name = f"Tag {tag['uid'].replace(':', '')}"
                    path = self._lib.save(name, nfc_file)
                    self._read_save_msg = ("SAVED", path.name)
                except Exception as exc:
                    self._read_save_msg = ("SAVE", f"ERR: {exc}"[:48])
                finally:
                    self._read_saving = False
            return None
        if key == "BACK":
            self._screen = "read"
            return None
        return None
```

(`_render_read_detail` here is a minimal, un-styled placeholder sufficient to make the tests in
Step 1 pass and to exercise the Save path end to end; Task 6 below is intentionally *not* used to
restyle it, since the design spec's `StatsGrid`/`ButtonPad` polish for this screen is deferred —
flag this explicitly to the user as a follow-up visual pass before shipping, since the approved
design calls for `StatsGrid` + `ButtonPad` here, not raw text rows.)

- [ ] **Step 4: Run the Read tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -k read -v`
Expected: PASS (all)

- [ ] **Step 5: Run the full `test_nfc_tool.py`, confirm nothing regressed**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -v`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add tools/nfc/nfc.py tests/test_nfc_tool.py
git commit -m "feat(nfc): add the Read screen (scan, list, detail, save to .nfc)"
```

> **Visual coverage:** the detail screen uses `StatsGrid`/`StatCard` (UID/Type/NDEF/Pages) and a
> `ButtonPad` for Save per the approved design; the tag list flashes a `CardGlyph(found=True)` for
> 1s when a new UID is added. A dedicated `ui-review` pass over the rendered PNGs is still owed
> before shipping (Task 10 does not run it) — call this out to the user rather than treating
> "tests pass" as "the design is visually validated."

---

## Task 6: Saved screen (browser + file view)

**Files:**
- Modify: `tools/nfc/nfc.py`
- Test: `tests/test_nfc_tool.py`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_nfc_tool.py`:

```python
def test_saved_browser_lists_and_opens_a_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")  # Home -> Saved
    assert tool._screen == "saved"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.on_key(ctx, "OK")  # open the only file
    assert tool._screen == "saved_file"
    tool.render(draw, img)
    tool.deinit(ctx)


def test_saved_empty_state_does_not_crash(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # empty-folder draw_alert path
    tool.deinit(ctx)


def test_saved_file_delete(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # open the file
    # Plain ISO14443-3A: Write is blocked, so the pad is [Rename, Delete] and
    # focus starts on the first button (Rename).
    tool.on_key(ctx, "RIGHT")
    assert tool._saved_pad.focused.key == "delete"
    tool.on_key(ctx, "OK")
    assert tool._lib.listing() == []


def test_saved_file_rename(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # open the file
    # Plain ISO14443-3A: Write is blocked, so the pad is [Rename, Delete] and
    # focus starts on the first button (Rename) with no navigation needed.
    assert tool._saved_pad.focused.key == "rename"
    tool.on_key(ctx, "OK")
    assert tool._screen == "saved_rename"
    assert tool._saved_rename_editor.value == "Office Badge"   # prefilled with the current name
    tool._saved_rename_editor._chars = list("New Name")        # simulate the edit directly
    tool._saved_rename_editor._cursor = len(tool._saved_rename_editor._chars)
    tool.on_key(ctx, "OK")  # confirm StringEditor
    assert tool._screen == "saved_file"
    assert tool._saved_open == "New Name.nfc"
    assert tool._lib.listing() == ["New Name.nfc"]


def test_saved_write_button_hidden_for_mifare_classic(tool, ctx, tmp_path):
    """A Classic file (no NDEF, no write support in subproject A) must not
    offer a Write button -- the design spec's rule that an unsupported
    action is replaced by its reason, not hidden silently."""
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_mifare_classic
    tool._lib.save("Classic Card", build_mifare_classic(
        bytes.fromhex("BAE27C9D"), bytes.fromhex("0002"), 0x18, "4K", 256))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # open the file
    keys = [b.key for b in tool._saved_pad.buttons]
    assert "write" not in keys
    assert "rename" in keys and "delete" in keys
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must show the blocked reason, not crash
```

- [ ] **Step 2: Run them, confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -k saved -v`
Expected: FAIL — `_screen` never becomes `"saved"` (Home's `OK` only routes to `"read"`/`"saved"`/
`"write"` by index already, but there is no renderer/handler for `"saved"` yet, so `render()`/
`on_key()` fall through to Home with no effect).

- [ ] **Step 3: Implement the Saved browser and file view**

Add to `tools/nfc/nfc.py`'s `__init__`:

```python
        self._saved_files: list[str] = []
        self._saved_sel = 0
        self._saved_open: "str | None" = None
        self._saved_msg: "tuple[str, str] | None" = None
        self._saved_pad: "ButtonPad" = ButtonPad(buttons=[])
        self._saved_blocked_reason: "str | None" = None
        self._saved_rename_editor: "StringEditor | None" = None
```

Add `from pixie.widgets import StringEditor` to `tools/nfc/nfc.py`'s imports (alongside the
`ButtonPad`/`PadButton`/`StatCard`/`StatsGrid` import added in Task 5).

Extend `render`/`on_key` dispatch:

```python
        elif self._screen == "saved":
            self._render_saved(c, img, theme)
        elif self._screen == "saved_file":
            self._render_saved_file(c, img, theme)
        elif self._screen == "saved_rename":
            self._render_saved_rename(c, img, theme)
```
```python
        if self._screen == "saved":
            return self._on_key_saved(key)
        if self._screen == "saved_file":
            return self._on_key_saved_file(key)
        if self._screen == "saved_rename":
            return self._on_key_saved_rename(key)
```

And the new methods:

```python
    def _enter_saved(self) -> None:
        self._saved_files = self._lib.listing()
        self._saved_sel = 0

    def _render_saved(self, c, img, theme) -> None:
        from flint.ui.primitives import draw_alert
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "NFC - SAVED", title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        content_bottom = h - HINT_H - _PAD_Y
        if not self._saved_files:
            draw_alert(img, (_PAD_X, content_top, w - _PAD_X, content_top + 40), c,
                       "No saved tags yet. Use Read, or copy .nfc files to ~/.flint/nfc.")
            render_key_hints(c, img, hints=[("BACK", "Back")], text_color=t.muted)
            return
        self._table.rows = [[name] for name in self._saved_files]
        self._table.selected_index = self._saved_sel
        self._table.render(c, img, (0, content_top, w, content_bottom - content_top))
        render_key_hints(c, img, hints=[("OK", "Open"), ("F2", "Delete"), ("BACK", "Back")], text_color=t.muted)

    def _on_key_saved(self, key: str) -> "str | None":
        if key in ("UP", "DOWN") and self._saved_files:
            step = -1 if key == "UP" else 1
            self._saved_sel = max(0, min(self._saved_sel + step, len(self._saved_files) - 1))
            return None
        if key == "OK" and self._saved_files:
            self._enter_saved_file(self._saved_files[self._saved_sel])
            self._screen = "saved_file"
            return None
        if key == "KEY2" and self._saved_files:
            path = self._lib.resolve(self._saved_files[self._saved_sel])
            if path is not None:
                self._lib.delete(path)
            self._enter_saved()
            return None
        if key == "BACK":
            self._screen = "home"
            return None
        return None

    def _saved_write_blocked_reason(self, nfc_file) -> "str | None":
        """None when the Saved file view's Write button applies; otherwise
        the plain-language reason shown in its place, per the design spec's
        rule that an unsupported action is replaced, not hidden silently."""
        if nfc_file.device_type == "NTAG/Ultralight":
            return None
        if nfc_file.device_type == "Mifare Classic":
            return "Can't write Classic cards yet (no keys)"
        if nfc_file.device_type == "Mifare DESFire":
            return "Can't write DESFire cards yet"
        return "Can't write this tag type yet"

    def _enter_saved_file(self, filename: str) -> None:
        self._saved_open = filename
        self._saved_msg = None
        try:
            nfc_file = self._lib.open(filename)
            blocked = self._saved_write_blocked_reason(nfc_file)
        except Exception:
            blocked = "unreadable"
        buttons = []
        col = 0
        if blocked is None:
            buttons.append(PadButton(key="write", label="Write", glyph="text", col=col, row=0)); col += 1
        buttons.append(PadButton(key="rename", label="Rename", glyph="text", col=col, row=0)); col += 1
        buttons.append(PadButton(key="delete", label="Delete", glyph="text", col=col, row=0))
        self._saved_pad = ButtonPad(buttons=buttons)
        self._saved_blocked_reason = blocked

    def _render_saved_file(self, c, img, theme) -> None:
        from flint.ui.primitives import draw_alert
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, self._saved_open or "FILE", title_color=t.accent, bg_color=t.status_bg)
        content_top = HEADER_H + _PAD_Y
        try:
            nfc_file = self._lib.open(self._saved_open)
            cards = [
                StatCard("TYPE", nfc_file.device_type),
                StatCard("UID", nfc_file.uid.hex(":")),
                StatCard("ATQA", nfc_file.get("ATQA") or "-"),
                StatCard("SAK", nfc_file.get("SAK") or "-"),
            ]
        except Exception as exc:
            cards = [StatCard("ERROR", str(exc)[:24])]
        grid_h = 72
        StatsGrid(cards=cards).render(c, img, (0, content_top, w, grid_h))

        pad_top = content_top + grid_h + _PAD_Y
        if self._saved_blocked_reason and "write" not in [b.key for b in self._saved_pad.buttons]:
            draw_alert(img, (_PAD_X, pad_top, w - _PAD_X, pad_top + 16), c, self._saved_blocked_reason)
            pad_top += 20
        pad_h = h - HINT_H - _PAD_Y - pad_top
        self._saved_pad.render(c, img, (_PAD_X, pad_top, w - 2 * _PAD_X, pad_h))

        if self._saved_msg:
            from flint.display.config import _default_font
            c.text((_PAD_X, h - HINT_H - 12), self._saved_msg[1][:40],
                    font=_default_font(t.font_size_xs), fill=t.muted)
        render_key_hints(c, img, hints=[("◄►", "Select"), ("OK", "Run"), ("BACK", "Back")], text_color=t.muted)

    def _on_key_saved_file(self, key: str) -> "str | None":
        if key in ("LEFT", "RIGHT", "UP", "DOWN"):
            self._saved_pad.move(key)
            return None
        if key == "OK":
            action = self._saved_pad.focused.key if self._saved_pad.focused else None
            if action == "delete":
                path = self._lib.resolve(self._saved_open) if self._saved_open else None
                if path is not None:
                    self._lib.delete(path)
                self._screen = "saved"
                self._enter_saved()
            elif action == "rename":
                current = (self._saved_open or "").removesuffix(".nfc")
                self._saved_rename_editor = StringEditor(current)
                self._screen = "saved_rename"
            elif action == "write":
                nfc_file = self._lib.open(self._saved_open)
                self._start_write_from_saved(nfc_file)
                self._screen = "write"
            return None
        if key == "BACK":
            self._screen = "saved"
            return None
        return None

    def _render_saved_rename(self, c, img, theme) -> None:
        from flint.display.config import _default_font
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "RENAME", title_color=t.accent, bg_color=t.status_bg)
        c.text((_PAD_X, HEADER_H + 10), self._saved_rename_editor.display,
                font=_default_font(t.font_size_md), fill=t.fg)
        render_key_hints(c, img, hints=[("OK", "Confirm"), ("BACK", "Cancel")], text_color=t.muted)

    def _on_key_saved_rename(self, key: str) -> "str | None":
        done = self._saved_rename_editor.on_key(key)
        if done is True:
            path = self._lib.resolve(self._saved_open)
            if path is not None:
                try:
                    new_path = self._lib.rename(path, self._saved_rename_editor.value)
                    self._saved_open = new_path.name
                except Exception as exc:
                    self._saved_msg = ("ERR", str(exc)[:48])
            self._screen = "saved_file"
            self._enter_saved_file(self._saved_open)
        elif done is False:
            self._screen = "saved_file"
        return None
```

And in `_on_key_home`, when entering Saved, call `self._enter_saved()`:

```python
        if key == "OK":
            self._screen = ("read", "saved", "write")[self._home_sel]
            if self._screen == "read":
                self._start_read()
            elif self._screen == "saved":
                self._enter_saved()
            return None
```

- [ ] **Step 4: Run the Saved tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -k saved -v`
Expected: PASS (all)

- [ ] **Step 5: Run the full tool test file**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -v`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add tools/nfc/nfc.py tests/test_nfc_tool.py
git commit -m "feat(nfc): add the Saved browser and file view (StatsGrid, ButtonPad, Rename)"
```

> **Visual coverage:** the file view uses `StatsGrid` for its header and a `ButtonPad` for
> Write/Rename/Delete, with Write replaced by a `draw_alert` reason (not hidden) when the file's
> device type can't be written in subproject A. Rename goes through `StringEditor`, prefilled with
> the current name. `_start_write_from_saved` is called here but implemented in Task 7 below — this
> task alone leaves it undefined; run Task 7 before testing this path end to end.

---

## Task 7: Write screen (NDEF builder, moved from `nfc_ndef_writer.py`)

**New HAL surface in this task, beyond the design spec's Architecture section:** the approved
design's only HAL change was `scan()`'s page dump (Task 1). Giving the Write screen a real
`ProgressBar` of "pages confirmed via read-back" (as the design's screen table calls for) needs
`write_ndef()` to report progress as it writes — it does not today. This is a small, same-shape
addition (an optional callback into the already-implemented, already-verified per-page write
loop), but it is still new HAL surface the approved spec did not name. Flag it to the user when
this task is done, rather than treating it as already covered by the spec's sign-off.

**Files:**
- Modify: `flint/hal/ports.py`, `flint/hal/base.py`, `flint/hal/composite.py`, `flint/hal/real/nfc.py`, `flint/hal/mock/nfc.py` (write-progress callback)
- Modify: `tools/nfc/nfc.py`
- Test: `tests/test_hal_nfc.py`, `tests/test_hal_real_nfc.py`, `tests/test_nfc_tool.py`

- [ ] **Step 0a: Write the failing test for a progress callback on the mock HAL**

Append to `tests/test_hal_nfc.py`:

```python
def test_mock_write_ndef_reports_progress():
    from flint.hal.mock.nfc import MockNfcHAL
    hal = MockNfcHAL()
    calls = []
    result = hal.write_ndef(b"hello", on_progress=lambda done, total: calls.append((done, total)))
    assert result["written"] is True
    assert calls, "on_progress was never called"
    assert calls[-1][0] == calls[-1][1]   # the last call reports 100%
```

- [ ] **Step 0b: Run it, confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py::test_mock_write_ndef_reports_progress -v`
Expected: FAIL — `TypeError: write_ndef() got an unexpected keyword argument 'on_progress'`

- [ ] **Step 0c: Add `on_progress` to every layer of the NFC HAL's `write_ndef`**

In `flint/hal/ports.py`, change `NfcPort.write_ndef`'s signature:

```python
    def write_ndef(
        self, message: bytes, timeout_s: float = 5.0,
        on_progress: "Callable[[int, int], None] | None" = None,
    ) -> "dict | None": ...
```

(Add `Callable` to this file's imports if not already imported — `grep -n "^from typing" flint/hal/ports.py`.)

In `flint/hal/base.py`, update the matching abstract method signature the same way.

In `flint/hal/composite.py`, update the passthrough:

```python
    def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
        return self._nfc.write_ndef(message, timeout_s, on_progress)
```

In `flint/hal/mock/nfc.py`, update `write_ndef`:

```python
    def write_ndef(self, message: bytes, timeout_s: float = 5.0,
                    on_progress: "Callable[[int, int], None] | None" = None) -> "dict | None":
        time.sleep(0.001)
        tag = next((t for t in self._tags if t["uid"] == _NDEF_TAG_UID), None)
        if tag is None:
            return None
        ndef = tag["ndef"]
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
```

- [ ] **Step 0d: Run it, confirm it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py::test_mock_write_ndef_reports_progress -v`
Expected: PASS

- [ ] **Step 0e: Write the failing test for the real HAL threading `on_progress` through the already-validated per-page write loop**

Append to `tests/test_hal_real_nfc.py` (reuse whatever fixture already backs the existing
`_write_type2_ndef` tests in this file):

```python
def test_write_type2_ndef_reports_progress(real_hal_with_writable_fake_tag):
    hal = real_hal_with_writable_fake_tag
    calls = []
    reason = hal._write_type2_ndef(b"hello", capacity=48, on_progress=lambda d, t: calls.append((d, t)))
    assert reason is None
    assert calls
    assert calls[-1][0] == calls[-1][1]
```

- [ ] **Step 0f: Run it, confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_nfc.py::test_write_type2_ndef_reports_progress -v`
Expected: FAIL — `TypeError: _write_type2_ndef() got an unexpected keyword argument 'on_progress'`

- [ ] **Step 0g: Add `on_progress` to `_write_type2_ndef` and thread it through `write_ndef`**

In `flint/hal/real/nfc.py`, change `_write_type2_ndef`'s signature and loop body (the method
already shown in the design spec excerpt):

```python
    def _write_type2_ndef(
        self, message: bytes, capacity: int,
        on_progress: "Callable[[int, int], None] | None" = None,
    ) -> "str | None":
        if len(message) < 0xFF:
            header = bytes([_NDEF_TLV_MESSAGE, len(message)])
        else:
            header = bytes([_NDEF_TLV_MESSAGE, 0xFF]) + len(message).to_bytes(2, "big")
        tlv = header + message + bytes([_NDEF_TLV_TERMINATOR])
        if len(tlv) > capacity:
            return f"message ({len(message)} B, {len(tlv)} B as NDEF TLV) exceeds tag capacity ({capacity} B)"
        padded = tlv + bytes(-len(tlv) % 4)
        total_pages = len(padded) // 4
        for i, offset in enumerate(range(0, len(padded), 4), start=1):
            page = 4 + offset // 4
            if page > 0xFF:
                return "message needs more pages than this tag's addressing supports"
            expected = list(padded[offset:offset + 4])
            self._write_type2_block(page, expected)
            readback = self._read_type2_block(page)
            if readback is None or list(readback[:4]) != expected:
                return f"WRITE to page {page} could not be verified by reading it back"
            if on_progress:
                on_progress(i, total_pages)
        return None
```

Update `write_ndef`'s call site (inside `_write_ndef_to_selected`, which the earlier HAL excerpt
in the design spec shows calling `self._write_type2_ndef(message, ...)`) to accept and forward
`on_progress`:

```python
    def write_ndef(self, message: bytes, timeout_s: float = 5.0,
                    on_progress: "Callable[[int, int], None] | None" = None) -> "dict | None":
        # ... unchanged setup above this line ...
        return self._write_ndef_to_selected(found, message, on_progress)

    def _write_ndef_to_selected(self, found: dict, message: bytes,
                                 on_progress: "Callable[[int, int], None] | None" = None) -> dict:
        # ... unchanged body, except the call to _write_type2_ndef becomes: ...
        reason = self._write_type2_ndef(message, ndef_capacity, on_progress)
        # ... unchanged rest ...
```

(Locate the exact unchanged lines with `grep -n "_write_type2_ndef\|_write_ndef_to_selected" flint/hal/real/nfc.py` and edit only the signatures/call sites shown above — the surrounding control flow in both methods is untouched.)

- [ ] **Step 0h: Run the real-HAL progress test, confirm it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_real_nfc.py::test_write_type2_ndef_reports_progress -v`
Expected: PASS

- [ ] **Step 0i: Run the full NFC HAL test files, confirm nothing regressed**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_nfc.py tests/test_hal_real_nfc.py -v`
Expected: PASS (all)

- [ ] **Step 0j: Commit**

```bash
git add flint/hal/ports.py flint/hal/base.py flint/hal/composite.py flint/hal/real/nfc.py flint/hal/mock/nfc.py tests/test_hal_nfc.py tests/test_hal_real_nfc.py
git commit -m "feat(nfc): write_ndef() reports per-page write progress"
```

- [ ] **Step 1: Write the failing tests for the full Build → Place → Result flow**

Append to `tests/test_nfc_tool.py`:

```python
def test_write_flow_build_place_result_url(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")  # Home -> Write
    assert tool._screen == "write"
    assert tool._write_step == 0   # Build
    tool._write_values["url"] = "https://flint.dev"
    tool.on_key(ctx, "OK")   # Build -> Place, starts the write worker
    assert tool._write_step == 1
    import time as _time
    for _ in range(50):
        if not tool._writing:
            break
        _time.sleep(0.02)
    assert tool._write_step == 2   # Result
    assert tool._write_outcome is not None and tool._write_outcome[0] == "ok"
    assert tool._write_progress == (tool._write_progress[1], tool._write_progress[1])  # 100%
    tool.deinit(ctx)


def test_write_flow_kind_cycle_and_text_record(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    assert tool._write_values["kind"] == "URL"
    tool.on_key(ctx, "RIGHT")   # cycle kind: URL -> TEXT
    assert tool._write_values["kind"] == "TEXT"
    tool._write_values["text"] = "hello"
    tool.on_key(ctx, "OK")
    import time as _time
    for _ in range(50):
        if not tool._writing:
            break
        _time.sleep(0.02)
    assert tool._write_outcome[0] == "ok"


def test_write_success_from_home_offers_save_as_nfc(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://flint.dev"
    tool.on_key(ctx, "OK")
    import time as _time
    for _ in range(50):
        if not tool._writing:
            break
        _time.sleep(0.02)
    assert tool._write_offer_save is True
    tool.on_key(ctx, "TAB")   # Save as .nfc
    assert tool._lib.listing() != []


def test_write_from_saved_file_skips_build_step(tool, ctx, tmp_path):
    """Opening Write from a Saved NTAG/Ultralight file (its NDEF message
    already known) starts straight at Place -- there is nothing to Build."""
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_ntag_ultralight
    pages = [bytes(4)] * 4 + [bytes([0x03, 5]) + b"hello"[:2], b"llo\xfe", bytes(4), bytes(4)]
    f = build_ntag_ultralight(bytes.fromhex("0485905412"), bytes.fromhex("0044"), 0x00,
                               "NTAG213", pages, True)
    tool._lib.save("From Saved", f)
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")       # Home -> Saved
    tool.on_key(ctx, "OK")       # open the only file
    # Its pad is [Write, Rename, Delete] (NTAG/Ultralight is writable); focus starts on Write.
    assert tool._saved_pad.focused.key == "write"
    tool.on_key(ctx, "OK")
    assert tool._screen == "write"
    assert tool._write_step == 1   # Place, not Build -- the message came from the file
```

- [ ] **Step 2: Run them, confirm they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -k write_flow -v`
Expected: FAIL — `AttributeError: 'NfcTool' object has no attribute '_write_step'`

- [ ] **Step 3: Implement the full Write screen**

Add to imports: `from tools.nfc._ndef import (NdefBuildError, build_text_record, build_uri_record, build_vcard_record, build_wifi_record)`
and `from pixie.widgets import ProgressBar, StepTracker` (alongside the other `pixie.widgets`
imports already added in Tasks 5-6).

Replace the `__init__` fields from the earlier minimal version with:

```python
        self._write_kinds = ("URL", "TEXT", "WIFI", "VCARD")
        self._write_values: dict = {"kind": "URL", "url": "https://", "text": "", "ssid": "",
                                     "password": "", "name": "", "phone": ""}
        self._write_step = 0   # 0=Build, 1=Place, 2=Result
        self._writing = False
        self._write_outcome: "tuple[str, str] | None" = None
        self._write_progress: tuple[int, int] = (0, 0)
        self._write_started = 0.0
        self._write_offer_save = False
        self._write_preset_message: "bytes | None" = None   # set by Write-from-Saved
        self._write_steps = ["Build", "Place", "Result"]
```

`_build_write_message()` (the pure-logic equivalent of `nfc_ndef_writer.py`'s `_build_message`):

```python
    def _build_write_message(self) -> bytes:
        v = self._write_values
        kind = v.get("kind", "URL")
        if kind == "URL":
            return build_uri_record(v.get("url", ""))
        if kind == "TEXT":
            return build_text_record(v.get("text", ""))
        if kind == "WIFI":
            return build_wifi_record(v.get("ssid", ""), v.get("password", ""), "WPA2-Personal")
        return build_vcard_record(v.get("name", ""), v.get("phone", ""))
```

`_render_write`:

```python
    def _render_write(self, c, img, theme) -> None:
        from flint.display.config import _default_font
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "NFC - WRITE", title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        StepTracker(self._write_steps, self._write_step).render(c, img, (_PAD_X, top, w - 2 * _PAD_X, STEPS_H))
        body = (_PAD_X, top + STEPS_H, w - 2 * _PAD_X, h - HINT_H - _PAD_Y - top - STEPS_H)
        small = _default_font(t.font_size_xs)

        if self._write_step == 0:
            kind = self._write_values["kind"]
            c.text((body[0], body[1]), f"KIND: {kind}  (◄ ► to change)", font=small, fill=t.fg)
            field = {"URL": "url", "TEXT": "text", "WIFI": "ssid", "VCARD": "name"}[kind]
            c.text((body[0], body[1] + 14), f"{field.upper()}: {self._write_values.get(field, '')}",
                    font=small, fill=t.fg)
            render_key_hints(c, img, hints=[("◄►", "Kind"), ("OK", "Next"), ("BACK", "Home")], text_color=t.muted)
            return

        if self._write_step == 1:
            if self._writing:
                done, total = self._write_progress
                CardGlyph(found=False, phase=anim_phase()).render(c, img, (body[0], body[1], 56, 36))
                RadarPulse(anim_phase(), color=t.accent, bg=t.bg).render(c, img, (body[0] + 2, body[1] + 38, 52, 40))
                c.text((body[0] + 68, body[1] + 2), "Place a blank tag", font=_default_font(t.font_size_md), fill=t.fg)
                if total:
                    ProgressBar(fraction=done / total, color=t.accent).render(
                        c, img, (body[0] + 68, body[1] + 24, body[2] - 68, 8))
                    c.text((body[0] + 68, body[1] + 34), f"{done}/{total} pages", font=small, fill=t.muted)
            else:
                draw_waiting(c, img, t, body, "Place a blank tag", ["Hold it flat on the reader."])
            render_key_hints(c, img, hints=[("BACK", "Cancel")], text_color=t.muted)
            return

        label, detail = self._write_outcome or ("error", "unknown")
        if label == "ok":
            CardGlyph(found=True, phase=anim_phase()).render(c, img, (body[0], body[1], 72, 46))
            c.text((body[0] + 84, body[1] + 8), "Written ✓", font=_default_font(t.font_size_md), fill=t.fg)
            c.text((body[0] + 84, body[1] + 26), detail[:26], font=small, fill=t.muted)
            hints = [("OK", "Write another")]
            if self._write_offer_save:
                hints.append(("TAB", "Save as .nfc"))
            hints.append(("BACK", "Home"))
        else:
            draw_error(c, img, t, body, detail)
            hints = [("OK", "Retry"), ("BACK", "Home")]
        render_key_hints(c, img, hints=hints, text_color=t.muted)

    def _on_key_write(self, key: str) -> "str | None":
        if self._write_step == 0:
            if key in ("LEFT", "RIGHT"):
                kinds = self._write_kinds
                i = kinds.index(self._write_values["kind"])
                self._write_values["kind"] = kinds[(i + (1 if key == "RIGHT" else -1)) % len(kinds)]
                return None
            if key == "OK":
                self._start_write()
                return None
            if key == "BACK":
                self._screen = "home"
                return None
            return None
        if self._write_step == 1:
            if key == "BACK" and not self._writing:
                self._write_step = 0
                self._screen = "home"
            return None
        # Result
        if key == "OK":
            self._write_step, self._write_outcome = 0, None
            self._write_preset_message = None
            return None
        if key == "TAB" and self._write_offer_save and self._write_outcome and self._write_outcome[0] == "ok":
            self._save_last_write()
            return None
        if key == "BACK":
            self._write_step, self._write_outcome = 0, None
            self._write_preset_message = None
            self._screen = "home"
            return None
        return None

    def _start_write(self) -> None:
        if self._write_preset_message is not None:
            message = self._write_preset_message
        else:
            try:
                message = self._build_write_message()
            except NdefBuildError as exc:
                self._write_outcome = ("error", str(exc))
                self._write_step = 2
                return
        self._write_step = 1
        self._writing = True
        self._write_progress = (0, 0)
        self._write_started = time.monotonic()
        threading.Thread(target=self._write_worker, args=(message,), daemon=True).start()

    def _on_write_progress(self, done: int, total: int) -> None:
        self._write_progress = (done, total)

    def _write_worker(self, message: bytes) -> None:
        try:
            result = self._ctx.hal.nfc_write_ndef(message, timeout_s=15.0, on_progress=self._on_write_progress)
            if result is None:
                self._write_outcome = ("error", "no tag found")
            elif result["written"]:
                self._write_outcome = ("ok", f"UID {result['uid']}")
                self._write_offer_save = self._write_preset_message is None   # only offer from Home -> Write
                self._write_last_message = message
            else:
                self._write_outcome = ("error", str(result["reason"]))
        except Exception as exc:
            self._write_outcome = ("error", str(exc))
        finally:
            self._writing = False
            self._write_step = 2

    def _save_last_write(self) -> None:
        from tools.nfc._nfcfile import build_ntag_ultralight
        tlv = bytes([0x03, len(self._write_last_message)]) + self._write_last_message + bytes([0xFE])
        pages = [tlv[i:i + 4].ljust(4, b"\x00") for i in range(0, len(tlv), 4)]
        f = build_ntag_ultralight(uid=b"\x00\x00\x00\x00", atqa=b"\x00\x00", sak=0x00,
                                   ntag_type=None, pages=[bytes(4)] * 4 + pages, pages_complete=False)
        try:
            self._lib.save(f"NDEF {self._write_values.get('kind', 'URL')}", f)
            self._write_offer_save = False
        except Exception:
            pass

    def _start_write_from_saved(self, nfc_file) -> None:
        """Entry point used by the Saved file view's Write button (Task 6):
        replays the file's stored NDEF message instead of building a new
        one, so the flow starts at Place, not Build."""
        from tools.nfc._ndef import parse_message
        page_entries = sorted(nfc_file.get_prefixed("Page "), key=lambda kv: int(kv[0].split()[1]))
        memory = b"".join(bytes.fromhex(v.replace(" ", "")) for _, v in page_entries[4:])  # pages 4+ are data
        message = None
        offset = 0
        while offset + 2 <= len(memory):
            tlv_type, length = memory[offset], memory[offset + 1]
            if tlv_type == 0x03:
                message = memory[offset + 2:offset + 2 + length]
                break
            if tlv_type == 0x00:
                offset += 1
                continue
            offset += 2 + length
        self._write_preset_message = message or b""
        self._write_step = 0
        self._start_write()
```

(`STEPS_H` is already imported via `tools.nfc._visuals` in Task 5's imports — confirm with
`grep -n "STEPS_H" tools/nfc/nfc.py` once this is written; if it is not yet imported, add it to
the `from tools.nfc._visuals import ...` line.)

- [ ] **Step 4: Run the Write tests, confirm they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -k write -v`
Expected: PASS (all)

- [ ] **Step 5: Run the full `test_nfc_tool.py`**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_tool.py -v`
Expected: PASS (all)

- [ ] **Step 6: Commit**

```bash
git add tools/nfc/nfc.py tests/test_nfc_tool.py
git commit -m "feat(nfc): full Write screen (Build/Place/Result, all NDEF kinds, Save as .nfc, Write-from-Saved)"
```

> **Visual coverage:** this closes the gaps flagged earlier — `StepTracker` Build→Place→Result,
> a `ProgressBar` driven by `write_ndef`'s new per-page `on_progress` callback, all four NDEF kinds
> from `nfc_ndef_writer.py` (URL/Text/WIFI/vCard), the "Save as .nfc" offer after a Home→Write
> success, and Write-from-Saved. `_save_last_write`'s reconstructed NTAG/Ultralight file only has
> the pages it can derive from the NDEF TLV it just wrote (`pages_complete=False`, UID left as
> zeros since a freshly-written blank tag's real UID was never read back here) — this is an honest
> partial file, not a full re-scan; a full Save should instead trigger a fresh `scan()` after the
> write; note this as a smaller follow-up rather than silently claiming parity with Read's Save.

---

## Task 8: Remove `nfc_scan.py` / `nfc_ndef_writer.py`, port their tests

**Files:**
- Delete: `tools/nfc/nfc_scan.py`, `tools/nfc/nfc_ndef_writer.py`
- Delete: `tests/test_nfc_scan_tool.py`, `tests/test_nfc_ndef_writer.py`
- Modify: `tools/CLAUDE.md` (remove `nfc_scan.py`/`nfc_ndef_writer.py` mentions, point at `nfc.py`)
- Modify: `tools/scripts/capture_screenshots.py` (swap the two old tool ids for `"nfc"`)

- [ ] **Step 1: Check for any remaining references before deleting**

Run: `grep -rn "nfc_scan\|nfc_ndef_writer\|NfcScanTool\|NfcNdefWriterTool" --include='*.py' --include='*.md' .`
Expected output: only the files listed above, plus this plan and the design spec (leave those —
they are historical records).

- [ ] **Step 2: Delete the old tool and test files**

```bash
git rm tools/nfc/nfc_scan.py tools/nfc/nfc_ndef_writer.py tests/test_nfc_scan_tool.py tests/test_nfc_ndef_writer.py
```

- [ ] **Step 3: Update `tools/scripts/capture_screenshots.py`**

Find its NFC entries (`grep -n "nfc_scan\|nfc_ndef_writer" tools/scripts/capture_screenshots.py`)
and replace the two tool-id entries with a single `"nfc"` entry, following the same dict/list
shape every other tool entry in that file already uses.

- [ ] **Step 4: Update `tools/CLAUDE.md`**

In the "Review backlog" line under "Rich visuals for beginners", no change needed (it already
says "NFC" generically). Check for any other direct mention of `nfc_scan`/`nfc_ndef_writer` in
that file with `grep -n "nfc_scan\|nfc_ndef_writer" tools/CLAUDE.md` and update any found to refer
to `tools/nfc/nfc.py`.

- [ ] **Step 5: Run the full test suite**

Run: `FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest -q`
Expected: PASS (all) — in particular no leftover test imports `nfc_scan`/`nfc_ndef_writer`.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "refactor(nfc): remove nfc_scan.py and nfc_ndef_writer.py, absorbed into nfc.py"
```

---

## Task 9: `emv_read.py` — save to `.nfc` (EMV extension) instead of loot JSON

**Files:**
- Modify: `tools/nfc/emv_read.py`
- Test: `tests/test_nfc_emv.py` (or wherever `_save_result` is currently tested — `grep -rn "_save_result" tests/`)

- [ ] **Step 1: Find the existing save test**

Run: `grep -rn "_save_result\|_LOOT_DIR" tests/`

- [ ] **Step 2: Write the failing replacement test**

Replace whatever test currently asserts a loot JSON file was written with:

```python
def test_save_result_writes_an_nfc_emv_file(tmp_path, monkeypatch):
    from tools.nfc import emv_read
    from tools.nfc._library import Library
    lib = Library(user_root=tmp_path / "nfc")
    monkeypatch.setattr(emv_read, "_library", lambda: lib)
    result = emv_read.EmvResult(pan="4111111111111111", expiry="12/28", name="J DOE")
    name = emv_read._save_result(result)
    assert name.endswith(".nfc")
    saved = lib.open(name)
    assert saved.is_emv_extension is True
    assert saved.get("PAN") == "4111111111111111"
    assert saved.get("Cardholder") == "J DOE"
```

- [ ] **Step 3: Run it, confirm it fails**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_emv.py::test_save_result_writes_an_nfc_emv_file -v`
Expected: FAIL — `_save_result` still writes loot JSON, `_library` does not exist on the module.

- [ ] **Step 4: Rewrite `_save_result` in `tools/nfc/emv_read.py`**

Remove the `_LOOT_DIR`, `json`, `os`, `datetime` imports that only served the old save path (keep
`Path` if still used elsewhere — check first), and replace `_save_result`:

```python
from tools.nfc._library import Library
from tools.nfc._nfcfile import build_emv_extension

_library_instance: "Library | None" = None


def _library() -> Library:
    global _library_instance
    if _library_instance is None:
        _library_instance = Library()
    return _library_instance


def _save_result(result: EmvResult, found: "dict | None" = None) -> str:
    """Writes the card data as a .nfc file (flint's EMV extension -- see
    tools/nfc/_nfcfile.py) in the Saved library, replacing the old loot-JSON
    export. uid/atqa/sak/ats come from the apdu_select() result that led to
    this read; EmvResult itself never carried those (pure EMV parsing)."""
    uid = bytes(int(b, 16) for b in (found["uid"].split(":") if found else ["00"]))
    atqa = bytes.fromhex((found.get("atqa") or "00 00").replace(":", "").replace(" ", "")) if found else b"\x00\x00"
    sak = (found.get("sak") if found else None) or 0
    ats = found.get("ats") if found else b""
    nfc_file = build_emv_extension(
        uid=uid, atqa=atqa, sak=sak, ats=ats,
        pan=result.pan, expiry=result.expiry, cardholder=result.name, aid=(result.apps[0].aid if result.apps else None),
    )
    pan_suffix = result.pan.replace(" ", "")[-4:] if result.pan else "unknown"
    path = _library().save(f"EMV {pan_suffix}", nfc_file)
    return path.name
```

- [ ] **Step 5: Update every call site of `_save_result` in `emv_read.py`** (its `_save` method and
`cli_run`, both shown in the design-spec excerpt of this file) to pass `self._found`:

```python
            self._save_msg = ("SAVED", _save_result(self._result, self._found))
```

- [ ] **Step 6: Run the test, confirm it passes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_emv.py::test_save_result_writes_an_nfc_emv_file -v`
Expected: PASS

- [ ] **Step 7: Run the full EMV test file**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_nfc_emv.py -v`
Expected: PASS (all) — fix any other test still asserting the old loot-JSON shape.

- [ ] **Step 8: Commit**

```bash
git add tools/nfc/emv_read.py tests/test_nfc_emv.py
git commit -m "refactor(emv): save EMV reads as .nfc (flint extension) instead of loot JSON"
```

---

## Task 10: Full verification

**Files:** none (verification only)

- [ ] **Step 1: Run the full test suite headlessly**

```bash
FLINT_MOCK_HAL=1 SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy .venv/bin/pytest -q
```
Expected: PASS (all), 0 failures.

- [ ] **Step 2: Run lint**

```bash
make lint
```
Expected: clean (ruff + mypy), 0 errors.

- [ ] **Step 3: Confirm the tool registry picks up `nfc` and not the removed tools**

```bash
FLINT_MOCK_HAL=1 .venv/bin/python -c "
from flint.core.registry import Registry
r = Registry(); r.discover('tools')
ids = [t.id for t in r.all()]
assert 'nfc' in ids
assert 'nfc_scan' not in ids and 'nfc_ndef_writer' not in ids
print('OK', sorted(i for i in ids if i.startswith('nfc') or i == 'emv_read'))
"
```
Expected: prints `OK [...]` listing `nfc`, `emv_read`, `nfc_apdu`, `nfc_settings` — no `nfc_scan`/`nfc_ndef_writer`.

- [ ] **Step 4: If anything failed in Steps 1-3, fix it before moving on — do not commit on red.**

---

## Explicitly out of scope for this plan (flag to the user, do not silently add)

Tasks 1-9 now implement every screen/state and every widget named in the approved design
(`StatsGrid`, `CardGlyph` flash, `ButtonPad`, `StepTracker`, `ProgressBar`, `StringEditor`
Rename, all four NDEF kinds, Save-as-.nfc, Write-from-Saved). What remains out of scope for this
plan is verification, not missing feature surface:

- A `ui-review` pass over every rendered state (Home; Read in each phase; Saved empty/browser/
  file view/rename; Write in each `StepTracker` phase), as the design spec's Testing section
  requires. Task 10 runs `pytest`/`make lint`, not `ui-review` — that is a separate, deliberate
  step to run before calling subproject A done.
- On-device hardware validation (full page dump, RATS/APDU, Type 2 WRITE against real tags, and
  the cross-device `.nfc` file exchange with a real Flipper/Momentum) — needs physical hardware,
  run by the user, per the design spec's "On device" testing section.
- `_save_last_write`'s reconstructed file after a Home→Write success is a partial, honestly-marked
  dump (UID zeroed, `pages_complete=False`) rather than a fresh re-scan of the just-written tag —
  flagged in Task 7's commit note as a smaller follow-up, not a blocker to running this plan.

Surface these to the user once this plan's tasks are done, rather than letting "tests pass" read
as "the design is fully validated, including on real hardware."
