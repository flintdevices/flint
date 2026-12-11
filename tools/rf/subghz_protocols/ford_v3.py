"""Ford V3 -- decode-only, no cipher, two concurrent decode paths
(issue #259, ProtoPirate port).

Ported from ProtoPirate's protocols/ford_v3.c. No cryptography at all
(same shape as Fiat V0/V2): `serial`, `button` and `counter` are plain
cleartext bit fields -- the EU variant merely stores `counter` as two
separately-bitwise-complemented bytes, a trivial self-inverse transform,
not a cipher. There is no encoder in the origin firmware either (an
all-NULL stub, same as fiat_v2.c), so this port is decode-only --
registered with `encode_with_key=None` like fiat_v2.py.

The real firmware's `subghz_protocol_decoder_ford_v3_feed` runs **two
entirely independent decoders on every single edge, unconditionally,
regardless of modulation** -- this port's `decode_ford_v3()` does the
same (not a simplification): a "cell" path (produces the "US" variant)
and a Manchester-FSM path (produces the "EU" variant). Despite the
issue's "AM variant" title, nothing in the origin file gates either path
by modulation -- `ford_protocol_v3`'s own flags list both AM and FM, and
both paths always run together on whatever edges arrive; "AM variant"
here describes the capture context this protocol targets (it lives in
this port's Phase 1/AM-OOK batch), not a half of the C file to skip.

**Cell path ("US" variant)**: accumulate a flat buffer of up to 320
cells (same cell-expansion idea as fiat_v2.py -- a short pulse
contributes one cell at its level, a long pulse contributes two cells
at that level), capped silently (extra pulses past the cap are just
dropped, matching the C's own guarded `if` with no reset) until an
out-of-tolerance duration ends the run; only then is a decode attempted
once (not continuously, unlike fiat_v2.py), at **both** of the two
cell-pair phase offsets (0 and 1), accepting a frame as soon as the real
firmware's own `ford_v3_cell_frame_valid` gate passes: a fixed 0xFF
marker byte, a non-zero/non-all-ones serial, `button` in {Lock=1,
Unlock=2} and a flag byte with its top bit set. Unlike fiat_v2.py, a
frame can commit with as few as 100 of the 104 bits actually decoded
(the trailing, undecoded bits stay zero) -- `FORD_V3_CELL_MIN_BITS`.

**Manchester path ("EU" variant)**: a textbook Reset/Preamble/Data FSM
(>=30 short preamble pulses, then a long pulse kicks off Data), using
the same generic Manchester state table as every other FSM module in
this registry, with a **natural** (non-inverted) `level ? High : Low`
event mapping. Unlike the cell path, **this path has no validity gate
at all** in the real decoder -- any 104-bit pattern it decodes commits
immediately, cleartext-pass-through all the way. `counter` for this
variant is the bitwise complement of two raw bytes (not a cipher: a
fixed, keyless, self-inverse transform); `button` is derived from a
single wire bit (`raw[6] & 1`).

Both decoders run to completion over the full input and the first to
produce a *valid* result wins, mirroring the real call order (cell path
is fed before the Manchester path on every edge in the C). The real
decoder's cross-frame duplicate-suppression bookkeeping
(`last_raw_bytes`/`last_raw_valid`) is dropped here, same simplification
every other one-shot `decode_x()` in this registry already makes
(fiat_v1.py, fiat_v2.py, renault_v1.py, ...): it only matters for a
continuously-running live decoder's UI, not a single `decode(data)`
call that returns on the first accepted frame.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 240
_TE_LONG = 480
_TE_DELTA = 60
_CELL_TE_DELTA = 120

_DATA_BITS = 104
_DATA_BYTES = 13
_PREAMBLE_MIN = 30

_CELL_CAP = 320
_CELL_MIN = 200
_CELL_MIN_BITS = 100

_BTN_LOCK = 0x01
_BTN_UNLOCK = 0x02

_VARIANT_EU = 0
_VARIANT_US = 1

# -- Manchester FSM (lib/toolbox/manchester_decoder.c, transliterated -------
# -- verbatim from this registry's other copies; self-contained) -----------
_M_START1, _M_MID1, _M_MID0, _M_START0 = 0, 1, 2, 3
_M_EVENT_SHORT_LOW, _M_EVENT_SHORT_HIGH = 0, 2
_M_EVENT_LONG_LOW, _M_EVENT_LONG_HIGH = 4, 6
_M_TRANSITIONS = (0b00000001, 0b10010001, 0b10011011, 0b11111011)


def _manchester_advance(state: int, event: int) -> tuple[int, bool | None]:
    new_state = (_M_TRANSITIONS[state] >> event) & 3
    if new_state == state:
        return _M_MID1, None
    if new_state == _M_MID0:
        return new_state, False
    if new_state == _M_MID1:
        return new_state, True
    return new_state, None


def _is_short(duration: int, delta: int) -> bool:
    return abs(duration - _TE_SHORT) < delta


def _is_long(duration: int, delta: int) -> bool:
    return abs(duration - _TE_LONG) < delta


def _button_name(btn: int) -> str:
    """ford_v3_button_name, transliterated -- identical for both variants
    in the real source (its variant-specific branches are duplicate
    code with no behavioral difference)."""
    return {_BTN_LOCK: "Lock", _BTN_UNLOCK: "Unlock"}.get(btn, "?")


def _cell_frame_valid(raw: bytes) -> bool:
    """ford_v3_cell_frame_valid, transliterated exactly."""
    if raw[0] != 0xFF:
        return False
    serial = (raw[1] << 24) | (raw[2] << 16) | (raw[3] << 8) | raw[4]
    if serial == 0 or serial == 0xFFFFFFFF:
        return False
    if raw[6] not in (_BTN_LOCK, _BTN_UNLOCK):
        return False
    if (raw[5] & 0x80) == 0:
        return False
    return True


def _parse_fields(raw: bytes, variant: int) -> dict:
    """ford_v3_parse_fields, transliterated exactly."""
    serial = (raw[1] << 24) | (raw[2] << 16) | (raw[3] << 8) | raw[4]
    if variant == _VARIANT_US:
        flag = raw[5]
        counter = (raw[7] << 8) | raw[8]
        button = raw[6]
    else:
        flag = 0
        counter = (((~raw[7]) & 0xFF) << 8) | ((~raw[8]) & 0xFF)
        button = _BTN_UNLOCK if (raw[6] & 1) else _BTN_LOCK

    return {
        "protocol": "Ford V3",
        "manufacturer": "Ford",
        "variant": "US" if variant == _VARIANT_US else "EU",
        "serial": serial,
        "counter": counter,
        "button": button,
        "button_name": _button_name(button),
        "flag": flag,
        "bit_len": _DATA_BITS,
        "te": _TE_SHORT,
        "encrypted": False,
    }


# -- Cell path ("US" variant, ford_v3_cell_feed/_cell_process/_cell_decode) -


class _CellDecoder:
    def __init__(self) -> None:
        self.cells: list[int] = []
        self.result: dict | None = None

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return
        if _is_short(duration, _CELL_TE_DELTA):
            if len(self.cells) < _CELL_CAP:
                self.cells.append(1 if level else 0)
        elif _is_long(duration, _CELL_TE_DELTA):
            if len(self.cells) + 2 <= _CELL_CAP:
                self.cells.append(1 if level else 0)
                self.cells.append(1 if level else 0)
        else:
            self._process()
            self.cells = []

    def _process(self) -> None:
        if len(self.cells) < _CELL_MIN:
            return
        raw = _cell_decode(self.cells)
        if raw is not None:
            self.result = _parse_fields(raw, _VARIANT_US)


def _cell_decode(cells: list[int]) -> bytes | None:
    cell_count = len(cells)
    for phase in (0, 1):
        frame = bytearray(_DATA_BYTES)
        bit_count = 0
        ok = True
        i = phase
        while i + 1 < cell_count and bit_count < _DATA_BITS:
            first, second = cells[i], cells[i + 1]
            if first == second:
                ok = False
                break
            if first:
                frame[bit_count >> 3] |= 1 << (7 - (bit_count & 7))
            bit_count += 1
            i += 2

        if not ok or bit_count < _CELL_MIN_BITS:
            continue
        if not _cell_frame_valid(bytes(frame)):
            continue
        return bytes(frame)
    return None


# -- Manchester path ("EU" variant, ford_v3_manchester_feed) ----------------


class _ManchesterDecoder:
    RESET, PREAMBLE, DATA = 0, 1, 2

    def __init__(self) -> None:
        self.step = self.RESET
        self.manchester_state = _M_MID1
        self.raw = bytearray(_DATA_BYTES)
        self.bit_count = 0
        self.preamble_count = 0
        self.result: dict | None = None

    def _reset_manchester(self) -> None:
        self.raw = bytearray(_DATA_BYTES)
        self.bit_count = 0
        self.preamble_count = 0
        self.manchester_state = _M_MID1

    def _add_bit(self, bit: bool) -> None:
        if self.bit_count >= _DATA_BITS:
            return
        if bit:
            self.raw[self.bit_count >> 3] |= 1 << (7 - (self.bit_count & 7))
        self.bit_count += 1

    def _emit_if_ready(self) -> None:
        if self.bit_count < _DATA_BITS:
            return
        if self.result is None:
            self.result = _parse_fields(bytes(self.raw), _VARIANT_EU)

    def feed(self, level: bool, duration: int) -> None:
        if self.result is not None:
            return

        if self.step == self.RESET:
            if _is_short(duration, _TE_DELTA):
                self._reset_manchester()
                self.preamble_count = 1
                self.step = self.PREAMBLE
            return

        if self.step == self.PREAMBLE:
            if _is_short(duration, _TE_DELTA):
                self.preamble_count += 1
            elif self.preamble_count >= _PREAMBLE_MIN and _is_long(duration, _TE_DELTA):
                self.manchester_state = _M_MID1
                event = _M_EVENT_LONG_HIGH if level else _M_EVENT_LONG_LOW
                self.manchester_state, bit = _manchester_advance(self.manchester_state, event)
                if bit is not None:
                    self._add_bit(bit)
                self.step = self.DATA
            else:
                self.step = self.RESET
            return

        # step == DATA
        short = _is_short(duration, _TE_DELTA)
        long_ = _is_long(duration, _TE_DELTA)
        if not short and not long_:
            self._emit_if_ready()
            self.step = self.RESET
            return

        if level:
            event = _M_EVENT_SHORT_HIGH if short else _M_EVENT_LONG_HIGH
        else:
            event = _M_EVENT_SHORT_LOW if short else _M_EVENT_LONG_LOW

        self.manchester_state, bit = _manchester_advance(self.manchester_state, event)
        if bit is not None:
            self._add_bit(bit)
            if self.bit_count >= _DATA_BITS:
                self._emit_if_ready()
                self.step = self.RESET


def decode_ford_v3(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    cell_decoder = _CellDecoder()
    manchester_decoder = _ManchesterDecoder()
    for value in parts:
        level, duration = value > 0, abs(value)
        cell_decoder.feed(level, duration)
        if cell_decoder.result is not None:
            return cell_decoder.result
        manchester_decoder.feed(level, duration)
        if manchester_decoder.result is not None:
            return manchester_decoder.result
    return None
