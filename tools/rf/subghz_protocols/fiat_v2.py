"""Fiat V2 -- decode-only, no cipher (issue #258, ProtoPirate port).

Ported from ProtoPirate's protocols/fiat_v2.c. There is no encoder in the
origin firmware at all (``subghz_protocol_fiat_v2_encoder`` is a stub of
all-NULL function pointers) and, per the issue's own scope note, this
port is decode-only too: ``encode_with_key_fiat_v2`` does not exist, and
this module is registered with ``encode_with_key=None`` in
``tools/rf/protocols.py`` -- the registry's own ``_RollingProtocol``
dataclass documents this as the intended shape for a protocol with "no
known key-recovery/encoder path yet" (and here there genuinely is no
cipher to recover a key for in the first place -- see below).

Like Fiat V0 (#257), there is **no cryptography at all** here despite the
``SubGhzProtocolTypeDynamic`` flag upstream: `serial` (UID), `hop` and
`counter` are all plain cleartext bit fields -- `counter` is merely
stored bitwise-complemented on the wire (``(~raw_cnt) & mask``), a
trivial, keyless, self-inverse transform, not a cipher.

Two sibling frame layouts share one wire format, distinguished by a
type nibble (``raw[6] & 0xF0 == 0xD0`` => "FCA" variant -- the modern
Fiat/Chrysler/Alfa/Jeep shared platform's own sub-variant -- else the
older layout):
  raw[0..1] = fixed markers 0x00, 0x01                         CLEARTEXT
  raw[2..5] = uid, 32-bit big-endian                           CLEARTEXT
  raw[6]    = type nibble (high) | (FCA: unused; else: counter bits)
  raw[7]    = button (full byte; `button >> 6` in {1,2,3})     CLEARTEXT
  raw[8..]  = counter (bitwise-complemented) and hop, see
              `_counter`/`_hop` for the exact, layout-dependent bit
              ranges -- both CLEARTEXT, neither derived from the other.

Decoder: a continuous 224-cell sliding window (112 logical bits x 2
cells/bit), the same `push_cell`/`try_decode_window` shape already
proven in fiat_v1.py (here with a single Short/Long timing pair, not
fiat_v1's dual-variant one) -- a short pulse contributes one cell at its
own level, a long pulse contributes two cells at that level (i.e. "two
Te units of the same level back-to-back"), and every two adjacent cells
must differ to form one valid Manchester bit (bit=1 iff the first cell
is high); window tried both normal and inverted on every push once full,
first frame that passes `_frame_valid` (markers + button-sanity +
uid not all-zero/all-ones) wins. Unlike Fiat V0, there IS a trailing
sliding window / no explicit preamble state: the decoder enters DATA
on the very first short-or-long pulse seen and stays there until an
unrecognized duration (not boundary-eligible) resets it.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 210
_TE_LONG = 420
_TE_DELTA = 100
_BOUNDARY_MIN_US = 900

_WIRE_BITS = 112
_WIRE_BYTES = 14
_WIRE_CELLS = _WIRE_BITS * 2  # 224

_FCA_TYPE_NIBBLE = 0xD0
_BUTTON_NAMES = {1: "Trunk", 2: "Lock", 3: "Unlock"}


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _uid_of(raw: bytes) -> int:
    return (raw[2] << 24) | (raw[3] << 16) | (raw[4] << 8) | raw[5]


def _is_fca(raw: bytes) -> bool:
    return (raw[6] & 0xF0) == _FCA_TYPE_NIBBLE


def _hop_of(raw: bytes) -> int:
    if _is_fca(raw):
        return (raw[10] << 24) | (raw[11] << 16) | (raw[12] << 8) | raw[13]
    return (raw[9] << 24) | (raw[10] << 16) | (raw[11] << 8) | raw[12]


def _counter_of(raw: bytes) -> int:
    if _is_fca(raw):
        raw_cnt = (raw[8] << 6) | (raw[9] >> 2)
        return (~raw_cnt) & 0x3FFF
    raw_cnt = ((raw[7] & 0x3F) << 5) | (raw[8] >> 3)
    return (~raw_cnt) & 0x7FF


def _button_valid(button: int) -> bool:
    return (button >> 6) in (1, 2, 3)


def _button_name(button: int) -> str:
    return _BUTTON_NAMES.get(button >> 6, "Unknown")


def _frame_valid(raw: bytes) -> bool:
    if raw[0] != 0x00 or raw[1] != 0x01:
        return False
    if not _button_valid(raw[7]):
        return False
    uid = _uid_of(raw)
    return uid != 0 and uid != 0xFFFFFFFF


# -- Decoder (fiat_v2.c's push_cell/try_decode_window, transliterated ------
# -- verbatim -- single-timing-pair sibling of fiat_v1.py's _Variant) ------


class _Decoder:
    RESET, DATA = 0, 1

    def __init__(self) -> None:
        self.step = self.RESET
        self.cells: list[int] = []
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return
        if self.step == self.RESET:
            if _is_short(duration) or _is_long(duration):
                self.cells = []
                self.step = self.DATA
                self._feed_data(level, duration)
            return
        if not self._feed_data(level, duration):
            self.step = self.RESET

    def _feed_data(self, level: bool, duration: int) -> bool:
        if _is_short(duration):
            self._push_cell(level)
            return True
        if _is_long(duration):
            self._push_cell(level)
            self._push_cell(level)
            return True
        if not level and duration >= _BOUNDARY_MIN_US:
            self._push_cell(False)
        self.cells = []
        return False

    def _push_cell(self, level: bool) -> None:
        self.cells.append(1 if level else 0)
        if len(self.cells) > _WIRE_CELLS:
            self.cells.pop(0)
        if len(self.cells) == _WIRE_CELLS and self.result is None:
            self._try_decode()

    def _try_decode(self) -> None:
        for invert in (False, True):
            raw = self._decode_window(invert)
            if raw is not None and _frame_valid(raw):
                self.result = _build_result(raw)
                return

    def _decode_window(self, invert: bool) -> bytes | None:
        raw = bytearray(_WIRE_BYTES)
        cells = self.cells
        for bit_index in range(_WIRE_BITS):
            first = cells[bit_index * 2]
            second = cells[bit_index * 2 + 1]
            if first == second:
                return None
            bit = bool(first)
            if invert:
                bit = not bit
            if bit:
                raw[bit_index >> 3] |= 1 << (7 - (bit_index & 7))
        return bytes(raw)


def _build_result(raw: bytes) -> dict:
    uid = _uid_of(raw)
    button = raw[7]
    return {
        "protocol": "Fiat V2",
        "manufacturer": "Fiat",
        "serial": uid,
        "counter": _counter_of(raw),
        "hop": _hop_of(raw),
        "button": button,
        "button_name": _button_name(button),
        "fca": _is_fca(raw),
        "bit_len": _WIRE_BITS,
        "te": _TE_SHORT,
        "encrypted": False,
    }


def decode_fiat_v2(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None
