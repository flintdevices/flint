"""Kia V3/V4 (KeeLoq) — rolling code (issue #263, ProtoPirate port).

Ported from ProtoPirate's protocols/kia_v3_v4.c + keeloq_common.h. Like
star_line.py, this is genuinely encrypted: the 32-bit "hop" half of the
64-bit code is a real KeeLoq ciphertext (`tools/rf/crypto/keeloq.py`),
decryptable only with a per-manufacturer 64-bit secret (the origin
project's keystore calls it the Kia manufacturer key) that flint ships
no database for (same
rationale as star_line.py's docstring). Unlike star_line.c, though,
kia_v3_v4.c's own decoder *requires* a successful decrypt to commit at
all: `kia_v3_v4_process_buffer()` decrypts the hop and rejects the whole
frame if the decrypted button/serial don't match the cleartext "fix"
fields, with no partial-success path. Followed literally, decode_kia_v3_v4()
would therefore always return None for every real-world capture flint
can see (it has no manufacturer key to attempt that check with) -- so,
same deliberate, documented departure as star_line.py, the authentication
gate is relaxed here: the cleartext fix fields (serial, button) are always
reported, with `"encrypted": True, "counter": None, "hop": <undecrypted
32-bit ciphertext>` exactly like star_line.py's shape, letting a caller
who *does* have the manufacturer key verify/decrypt `hop` separately
(this is also how the tests below validate the encoder).

Kia V3 and Kia V4 share one on-the-wire shape with opposite polarity: V4's
preamble/sync/data pulses are LOW-pulse-first, V3's are HIGH-pulse-first,
and `kia_v3_v4_process_buffer` inverts the *entire* captured byte buffer
when it detects a V3 sync pulse before extracting any field -- a single
bitwise NOT standing in for "decode V3 as if every HIGH/LOW were swapped"
instead of a second decode path. This port mirrors that: `_KiaV3V4Decoder`
detects the version from which half of the sync pulse (HIGH range or LOW
range, `_SYNC_MIN..=duration<_SYNC_MAX`) ends the preamble, and inverts
the whole collected bit buffer post hoc for V3 before field extraction.

Bit encoding is plain PWM, not Manchester: `kia_v3_v4_emit_bit_pwm` emits
one (first_us, second_us) pulse pair per bit, where for V4 the pair is
(LOW, HIGH) and for V3 it's (HIGH, LOW); a 1-bit means (short, long) and a
0-bit means (long, short) -- so for V4 the HIGH pulse's own duration alone
already carries the bit (long=1, short=0), while for V3 it's inverted
(short=1, long=0), which the whole-buffer invert after V3 detection
corrects for free. The decoder's `CollectRawBits` step therefore reads
the bit directly off each HIGH pulse's duration and ignores LOW pulses
entirely except as a trailing-gap/end-of-frame signal -- there is no
pending-pair bookkeeping needed, unlike every Manchester-coded protocol
in this registry.

The wire order of the 64 data bits is itself the full 64-bit reverse of
the logical value (`serial_btn << 32 | encrypted`, matching
`kia_v3_v4_build_tx_bitstream`'s `subghz_protocol_blocks_reverse_key`):
transmitting that reversed value's bits MSB-first is equivalent to
transmitting the *original* value's bits LSB-first, so (same
simplification already used in star_line.py) the encoder below just
walks the un-reversed value's bits from bit 0 upward instead of literally
reversing then iterating MSB-first.

The 4-bit CRC field the real encoder sweeps through 16 values across
repeats (`KIA_V3_V4_CRC_SWEEP_COUNT`) is a transmit-time brute-force
against the car's own (unknowable from the fob side) rolling CRC check --
it is read but never validated by `kia_v3_v4_process_buffer` itself, so
this port's encoder always emits CRC nibble 0; nothing in
decode_kia_v3_v4() depends on its value.

The real encoder's trailing END_MARKER_US (800us, == TE_LONG) pulse pair
never actually ends a frame by itself: 800us is neither in the sync
range (1000-1500us) nor past the `duration > 1500` reset/commit
threshold `CollectRawBits` otherwise checks, so on real hardware the
decoder only ever commits once the *next* repeat's own preamble and sync
pulse arrive (`encoder.repeat` just replays the identical buffer back to
back with no larger gap) -- by which point the first repeat's correctly
positioned 68 bits are still sitting untouched at the front of the
collected buffer; everything after (the end marker, the next repeat's
preamble) is harmless trailing garbage `_commit()` never reads. This
port's encoder therefore always emits the same frame twice.
"""
from __future__ import annotations

from tools.rf.crypto.keeloq import encrypt as _keeloq_encrypt
from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 400
_TE_LONG = 800
_TE_DELTA = 150
_PREAMBLE_PAIRS = 12
_SYNC_MIN = 1000
_SYNC_MAX = 1500
_END_GAP_MIN = 1500
_BIT_COUNT = 68
_MANUFACTURER_KEY_BYTES = 8


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _is_sync(duration: int) -> bool:
    return _SYNC_MIN < duration < _SYNC_MAX


def _reverse_bits8(value: int) -> int:
    r = 0
    for i in range(8):
        r = (r << 1) | ((value >> i) & 1)
    return r


def _bits_to_bytes(bits: list[int]) -> bytes:
    num_bytes = (len(bits) + 7) // 8
    out = bytearray(num_bytes)
    for i, bit in enumerate(bits):
        if bit:
            out[i // 8] |= 1 << (7 - (i % 8))
    return bytes(out)


class _KiaV3V4Decoder:
    """Transliteration of kia_protocol_decoder_v3_v4_feed's three-step
    state machine (Reset -> CheckPreamble -> CollectRawBits)."""

    RESET, CHECK_PREAMBLE, COLLECT = range(3)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.bits: list[int] = []
        self.is_v3_sync = False
        self.result: dict | None = None

    def _reset(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.bits = []

    def _commit(self) -> None:
        if len(self.bits) < _BIT_COUNT:
            return

        if self.is_v3_sync:
            bits = [1 - b for b in self.bits]
        else:
            bits = self.bits

        raw = _bits_to_bytes(bits)
        if len(raw) < 9:
            return

        crc = (raw[8] >> 4) & 0x0F
        encrypted = (
            (_reverse_bits8(raw[3]) << 24)
            | (_reverse_bits8(raw[2]) << 16)
            | (_reverse_bits8(raw[1]) << 8)
            | _reverse_bits8(raw[0])
        )
        serial = (
            (_reverse_bits8(raw[7] & 0xF0) << 24)
            | (_reverse_bits8(raw[6]) << 16)
            | (_reverse_bits8(raw[5]) << 8)
            | _reverse_bits8(raw[4])
        )
        button = (_reverse_bits8(raw[7]) & 0xF0) >> 4

        self.result = {
            "protocol": "Kia V3" if self.is_v3_sync else "Kia V4",
            "manufacturer": "Kia",
            "key": int.from_bytes(raw[:8], "big"),
            "bit_len": _BIT_COUNT,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": None,
            "button": button,
            "encrypted": True,
            "hop": encrypted,
            "crc": crc,
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_short(duration):
                self.step = self.CHECK_PREAMBLE
                self.te_last = duration
                self.header_count = 1
            return

        if self.step == self.CHECK_PREAMBLE:
            if level:
                if _is_short(duration):
                    self.te_last = duration
                elif _is_sync(duration):
                    if self.header_count >= 8:
                        self.step = self.COLLECT
                        self.bits = []
                        self.is_v3_sync = False
                    else:
                        self._reset()
                else:
                    self._reset()
            else:
                if _is_sync(duration):
                    if self.header_count >= 8:
                        self.step = self.COLLECT
                        self.bits = []
                        self.is_v3_sync = True
                    else:
                        self._reset()
                elif _is_short(duration) and _is_short(self.te_last):
                    self.header_count += 1
                elif duration > _END_GAP_MIN:
                    self._reset()
            return

        # step == COLLECT
        if level:
            if _is_sync(duration):
                self._commit()
                self._reset()
            elif _is_short(duration):
                self.bits.append(0)
            elif _is_long(duration):
                self.bits.append(1)
            else:
                self._reset()
        else:
            if _is_sync(duration) or duration > _END_GAP_MIN:
                self._commit()
                self._reset()


def decode_kia_v3_v4(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _KiaV3V4Decoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def _encode(version_is_v3: bool, key: bytes, counter: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_COUNT):
        return None
    if len(key) <= _MANUFACTURER_KEY_BYTES:
        return None

    manufacturer_key = int.from_bytes(key[-_MANUFACTURER_KEY_BYTES:], "big")
    serial = int.from_bytes(key[:-_MANUFACTURER_KEY_BYTES], "big") & 0x0FFFFFFF
    button = 1
    counter &= 0xFFFF

    plaintext = (counter & 0xFFFF) | ((serial & 0x3FF) << 16) | ((button & 0x0F) << 28)
    encrypted = _keeloq_encrypt(plaintext, manufacturer_key)

    serial_btn = (serial & 0x0FFFFFFF) | ((button & 0x0F) << 28)
    tx_value = (serial_btn << 32) | encrypted

    v4 = not version_is_v3

    def _build_frame() -> list[int]:
        parts: list[int] = []

        def _bit_pair(bit: bool) -> None:
            first_us = _TE_SHORT if bit else _TE_LONG
            second_us = _TE_LONG if bit else _TE_SHORT
            if v4:
                parts.extend([-first_us, second_us])
            else:
                parts.extend([first_us, -second_us])

        for _ in range(_PREAMBLE_PAIRS):
            if v4:
                parts += [-_TE_SHORT, _TE_SHORT]
            else:
                parts += [_TE_SHORT, -_TE_SHORT]

        if v4:
            parts += [-_TE_SHORT, _SYNC_MIN + 100]
        else:
            parts += [_TE_SHORT, -(_SYNC_MIN + 100)]

        for k in range(64):
            _bit_pair(bool((tx_value >> k) & 1))

        crc = 0
        for b in range(3, -1, -1):
            _bit_pair(bool((crc >> b) & 1))

        # The real encoder's trailing END_MARKER_US (800, == TE_LONG) pulse
        # pair never actually triggers CollectRawBits's commit by itself
        # (800 is neither in the 1000-1500 sync range nor > 1500; for V4 it
        # even gets read as one extra, harmless garbage data bit past the
        # real 68 -- CollectRawBits only reads the first 9 bytes it
        # collects, so trailing garbage bits are never inspected). The
        # real firmware instead relies on the *next* repeat's own preamble
        # and sync pulse, sent back to back with no larger gap
        # (`encoder.repeat` just replays the same buffer), to supply the
        # sync-range pulse CollectRawBits actually commits on -- the first
        # repeat's own correctly-positioned 68 bits are still sitting at
        # the front of the collected buffer by the time that happens.
        # Every intervening pulse (this end marker, the next repeat's own
        # preamble short pulses) just becomes harmless trailing garbage.
        end_marker = 800
        if v4:
            parts += [-end_marker, end_marker]
        else:
            parts += [end_marker, -end_marker]

        return parts

    frame = _build_frame()
    parts = frame + frame
    return " ".join(str(p) for p in parts)


def encode_with_key_kia_v3(key: bytes, counter: int, bits: int, te: int) -> str | None:
    return _encode(True, key, counter, bits, te)


def encode_with_key_kia_v4(key: bytes, counter: int, bits: int, te: int) -> str | None:
    return _encode(False, key, counter, bits, te)
