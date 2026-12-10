"""Honda V2 -- cleartext bi-phase (differential) rolling-counter protocol
(issue #271, ProtoPirate port).

Ported from ProtoPirate's protocols/honda_v2.c. No cipher: a 64-bit key
packs a 24-bit "command signature" (one of two known constants --
Lock/Unlock -- the real decoder maps the exact 24-bit value to a
button name, anything else reads as "Unknown"), a 24-bit serial and a
9-bit counter with a 3-bit XOR-parity check; a trailing 16-bit "tail"
and a final single "extra" bit (81 wire bits total) are two more
fixed-shape parity-style fields derived purely from the counter, not a
key.

Bit framing is **not** the usual Manchester table used by the rest of
this registry: it's a differential bi-phase scheme where each bit's
pulse shape depends on the *previous* bit's value (0->0 is two short
pulses high-then-low, 0->1 is one long-high pulse, 1->0 one long-low
pulse, 1->1 two short pulses low-then-high) -- ported as its own
small state machine (`previous_bit`/`pending_short` in both directions),
not reusing `_manchester_advance`.

**Real-firmware quirk, confirmed by direct bit-level inspection of the
two signature constants, not a porting bug**: `honda_v2_build_upload`
transmits the key's wire bit 0 implicitly (always true, folded into
the sync pulse) and wire bit 1 via a *hardcoded* `false` -- only bits
2..63 actually come from the real 64-bit key. `SIG_UNLOCK`
(0xA285E3)'s top byte is `0b101000_10`, so its bit 1 is naturally
0 -- Unlock round-trips correctly. `SIG_LOCK` (0xC20363)'s top byte is
`0b110000_10`, bit 1 is 1 -- transmitting a Lock-keyed frame through
this real encoder logic always clobbers that bit to 0, producing a
wire signature of 0x820363 that matches neither constant, so a real
receiver (and this port's decoder, faithfully) reads the button back
as "Unknown" rather than "Lock". This port's own encoder defaults to
Unlock for exactly this reason -- not a workaround, just avoiding a
default that the origin firmware itself cannot transmit correctly.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 250
_TE_LONG = 500
_TE_DELTA = 100

_PREAMBLE_PAIRS = 319
_MIN_PREAMBLE_PAIRS = 64
_SYNC_US = 750
_SYNC_DELTA_US = 120
_GAP_US = 50000

_MIN_COUNT_BIT = 81

_BTN_UNKNOWN = 0x00
_BTN_LOCK = 0x02
_BTN_UNLOCK = 0x04

_SIG_UNLOCK = 0xA285E3
_SIG_LOCK = 0xC20363

_BUTTON_NAMES = {_BTN_LOCK: "Lock", _BTN_UNLOCK: "Unlock"}


def button_name(button: int) -> str:
    return _BUTTON_NAMES.get(button, "Unknown")


def _button_from_signature(signature: int) -> int:
    if signature == _SIG_UNLOCK:
        return _BTN_UNLOCK
    if signature == _SIG_LOCK:
        return _BTN_LOCK
    return _BTN_UNKNOWN


def _signature_from_button(button: int) -> int:
    if button == _BTN_LOCK:
        return _SIG_LOCK
    if button == _BTN_UNLOCK:
        return _SIG_UNLOCK
    return 0


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _is_sync(duration: int) -> bool:
    return abs(duration - _SYNC_US) < _SYNC_DELTA_US


def _calculate_check(count: int) -> int:
    """honda_v2_calculate_check, transliterated exactly."""
    c0 = ((count >> 1) ^ (count >> 2) ^ (count >> 3) ^ (count >> 4) ^ (count >> 6)) & 1
    c1 = ((count >> 0) ^ (count >> 2) ^ (count >> 3) ^ (count >> 4) ^ (count >> 5) ^
          (count >> 6) ^ 1) & 1
    c2 = ((count >> 1) ^ (count >> 3) ^ (count >> 4) ^ (count >> 5) ^ (count >> 6)) & 1
    return c0 | (c1 << 1) | (c2 << 2)


def _calculate_tail_msb(count: int) -> bool:
    tail = ((count >> 0) ^ (count >> 2) ^ (count >> 4) ^ (count >> 5)) & 1
    return tail != 0


def _calculate_tail(count: int) -> int:
    return 0xFFFF if _calculate_tail_msb(count) else 0x7FFF


def _parse_key_fields(key: int) -> dict:
    """honda_v2_parse_key_fields, transliterated exactly."""
    key_bytes = key.to_bytes(8, "big")
    sig = (key_bytes[0] << 16) | (key_bytes[1] << 8) | key_bytes[2]
    serial = (key_bytes[3] << 16) | (key_bytes[4] << 8) | key_bytes[5]
    count = (key_bytes[6] << 1) | ((key_bytes[7] >> 7) & 1)
    button = _button_from_signature(sig)
    check = key_bytes[7] & 0x07
    return {"signature": sig, "serial": serial, "count": count, "button": button, "check": check}


def _validate_frame(key: int, tail: int, extra_bit: bool) -> tuple[bool, bool]:
    """honda_v2_validate_frame, transliterated exactly."""
    key_bytes = key.to_bytes(8, "big")
    count = (key_bytes[6] << 1) | ((key_bytes[7] >> 7) & 1)
    expected_check = _calculate_check(count)
    expected_tail = _calculate_tail(count)

    check_ok = (key_bytes[7] & 0x78) == 0 and (key_bytes[7] & 0x07) == expected_check
    tail_ok = (tail == expected_tail) and extra_bit
    return check_ok, tail_ok


def _build_key(signature: int, serial: int, count: int) -> int:
    """honda_v2_build_key, transliterated exactly."""
    key_bytes = bytearray(8)
    key_bytes[0] = (signature >> 16) & 0xFF
    key_bytes[1] = (signature >> 8) & 0xFF
    key_bytes[2] = signature & 0xFF
    key_bytes[3] = (serial >> 16) & 0xFF
    key_bytes[4] = (serial >> 8) & 0xFF
    key_bytes[5] = serial & 0xFF
    key_bytes[6] = (count >> 1) & 0xFF

    counter_lsb = (count & 1) != 0
    check = _calculate_check(count)
    key_bytes[7] = (0x80 if counter_lsb else 0x00) | check

    return int.from_bytes(key_bytes, "big")


class _HondaV2Decoder:
    RESET, PREAMBLE_LOW, PREAMBLE_HIGH, SYNC_LOW, DATA = range(5)

    def __init__(self) -> None:
        self.step = self.RESET
        self.preamble_count = 0

        self.raw = bytearray(10)
        self.bit_count = 0
        self.extra_bit = False
        self.previous_bit = True
        self.boundary_pad_skipped = False
        self.pending_short = False

        self.result: dict | None = None

    def _add_decoded_bit(self, bit: bool) -> bool:
        if self.bit_count < 80:
            byte_index = self.bit_count // 8
            bit_index = 7 - (self.bit_count % 8)
            if bit:
                self.raw[byte_index] |= 1 << bit_index
        elif self.bit_count == 80:
            self.extra_bit = bit
        else:
            return False

        self.bit_count += 1
        return True

    def _process_transition(self, level: bool, duration: int) -> bool:
        """honda_v2_process_transition, transliterated exactly."""
        if not self.boundary_pad_skipped:
            if level and _is_short(duration):
                self.boundary_pad_skipped = True
                return True
            self.boundary_pad_skipped = True

        if self.pending_short:
            if not self.previous_bit and not level and _is_short(duration):
                self.pending_short = False
                return self._add_decoded_bit(False)
            if self.previous_bit and level and _is_short(duration):
                self.pending_short = False
                return self._add_decoded_bit(True)
            return False

        if not self.previous_bit:
            if level and _is_long(duration):
                self.previous_bit = True
                return self._add_decoded_bit(True)
            if level and _is_short(duration):
                self.pending_short = True
                return True
            return False

        if not level and _is_long(duration):
            self.previous_bit = False
            return self._add_decoded_bit(False)
        if not level and _is_short(duration):
            self.pending_short = True
            return True
        return False

    def _finish_frame(self) -> None:
        key = int.from_bytes(bytes(self.raw[:8]), "big")
        tail = (self.raw[8] << 8) | self.raw[9]

        check_ok, tail_ok = _validate_frame(key, tail, self.extra_bit)
        if not (check_ok and tail_ok):
            return

        fields = _parse_key_fields(key)
        self.result = {
            "protocol": "Honda V2",
            "manufacturer": "Honda",
            "bit_len": _MIN_COUNT_BIT,
            "te": _TE_SHORT,
            "serial": fields["serial"],
            "button": fields["button"],
            "button_name": button_name(fields["button"]),
            "counter": fields["count"],
            "check": fields["check"],
            "tail": tail,
            "signature": fields["signature"],
            "encrypted": False,
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_short(duration):
                self.preamble_count = 0
                self.step = self.PREAMBLE_LOW
            return

        if self.step == self.PREAMBLE_LOW:
            if not level and _is_short(duration):
                self.preamble_count += 1
                self.step = self.PREAMBLE_HIGH
            else:
                self.step = self.RESET
            return

        if self.step == self.PREAMBLE_HIGH:
            if level and _is_short(duration):
                self.step = self.PREAMBLE_LOW
            elif level and _is_sync(duration) and self.preamble_count >= _MIN_PREAMBLE_PAIRS:
                self.step = self.SYNC_LOW
            else:
                self.step = self.RESET
            return

        if self.step == self.SYNC_LOW:
            if not level and _is_sync(duration):
                self.raw = bytearray(10)
                self.bit_count = 0
                self.extra_bit = False
                self.previous_bit = True
                self.boundary_pad_skipped = False
                self.pending_short = False
                self._add_decoded_bit(True)
                self.step = self.DATA
            else:
                self.step = self.RESET
            return

        # step == DATA
        if not self._process_transition(level, duration):
            self.step = self.RESET
            return

        if self.bit_count == _MIN_COUNT_BIT:
            self._finish_frame()
            self.step = self.RESET


def decode_honda_v2(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _HondaV2Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def _merged(parts: list[int]) -> list[int]:
    out: list[int] = []
    for value in parts:
        if out and (out[-1] > 0) == (value > 0):
            out[-1] += value
        else:
            out.append(value)
    return out


def _emit_bit(parts: list[int], previous_bit: bool, bit: bool) -> bool:
    """honda_v2_encoder_add_bit, transliterated exactly. Returns the new
    `previous_bit`."""
    if not previous_bit and not bit:
        parts += [_TE_SHORT, -_TE_SHORT]
    elif not previous_bit and bit:
        parts.append(_TE_LONG)
    elif previous_bit and not bit:
        parts.append(-_TE_LONG)
    else:
        parts += [-_TE_SHORT, _TE_SHORT]
    return bit


def encode_with_key_honda_v2(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one Honda V2 frame carrying `key`'s leading 3 bytes as the
    24-bit serial and `counter` (masked to 9 bits) as the rolling
    counter. Always encodes button=Unlock -- the only button this
    origin encoder can transmit without clobbering its own signature
    bit (see module docstring). `te` is accepted for interface
    compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _MIN_COUNT_BIT):
        return None
    if len(key) < 3:
        return None

    serial = int.from_bytes(key[:3], "big") & 0xFFFFFF
    signature = _SIG_UNLOCK
    count = counter & 0x1FF

    key64 = _build_key(signature, serial, count)
    key_bytes = key64.to_bytes(8, "big")
    tail = _calculate_tail(count)

    parts: list[int] = []
    for _ in range(_PREAMBLE_PAIRS):
        parts += [_TE_SHORT, -_TE_SHORT]

    parts += [_SYNC_US, -_SYNC_US, _TE_SHORT]

    previous_bit = True
    previous_bit = _emit_bit(parts, previous_bit, False)

    for bit_index in range(2, 64):
        byte_index = bit_index // 8
        bit_in_byte = 7 - (bit_index % 8)
        bit = bool((key_bytes[byte_index] >> bit_in_byte) & 1)
        previous_bit = _emit_bit(parts, previous_bit, bit)

    for bit_index in range(16):
        bit = bool((tail >> (15 - bit_index)) & 1)
        previous_bit = _emit_bit(parts, previous_bit, bit)

    _emit_bit(parts, previous_bit, True)

    parts.append(-_GAP_US)

    return " ".join(str(p) for p in _merged(parts))
