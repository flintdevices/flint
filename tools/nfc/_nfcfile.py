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
        out = []
        for k, v in self.lines:
            out.append(v if k == "#" else f"{k}: {v}")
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


def build_iso14443_4a(uid: bytes, atqa: bytes, sak: int, ats: bytes) -> NfcFile:
    f = build_iso14443_3a(uid, atqa, sak)
    f.set("Device type", "ISO14443-4A")
    f.set("ATS", _hex(ats))
    return f


def build_mifare_classic(
    uid: bytes, atqa: bytes, sak: int, classic_type: str, block_count: int,
    blocks: "dict[int, bytes] | None" = None,
) -> NfcFile:
    """`block_count` is the card's full block count (256 for 4K, 64 for 1K,
    20 for Mini). Every block is written as '??' (unknown), exactly as a
    real Flipper writes a Classic card it has no keys for, except the
    blocks a dictionary attack actually read (issue #224) -- those come
    from `blocks` ({block index: 16 raw bytes}, as
    tools/nfc/_classic.run_dictionary_attack() returns) and are written as
    real hex. A block missing from `blocks` stays '??': never invented."""
    f = build_iso14443_3a(uid, atqa, sak)
    f.set("Device type", "Mifare Classic")
    f.set("Mifare Classic type", classic_type)
    f.set("Data format version", "2")
    known = blocks or {}
    for i in range(block_count):
        data = known.get(i)
        f.set(f"Block {i}", _hex(data) if data is not None else "??")
    return f


def build_mifare_desfire(uid: bytes, atqa: bytes, sak: int, ats: bytes) -> NfcFile:
    """flint has no DESFire application-layer support; this writes only the
    ISO14443-4A header fields a DESFire card also answers with."""
    f = build_iso14443_4a(uid, atqa, sak, ats)
    f.set("Device type", "Mifare DESFire")
    return f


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
