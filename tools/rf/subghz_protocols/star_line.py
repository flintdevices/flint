"""StarLine (KeeLoq) — rolling code (issue #252, ProtoPirate port).

Ported from ProtoPirate's protocols/star_line.c + keeloq_common.h. Unlike
every rolling protocol ported so far (Chrysler V0, Ford V0, Honda V1,
Kia V1, Mazda V0, Subaru), this one is *genuinely* encrypted: the 32-bit
"hop" half of the 64-bit code is a real KeeLoq block-cipher ciphertext
(528-round NLFSR), decryptable only with the fob's manufacturer key —
a secret, per-manufacturer 64-bit constant that is not derivable from
the capture itself, and that real Flipper firmware only recovers via a
"keystore" database of known manufacturer keys (`SubGhzKeystore`,
subghz_environment_get_keystore()). flint ships no such keystore (it is
a large, manufacturer-specific, legally sensitive database the origin
project itself treats as external data, not source) — so decode_star_line()
reports the cleartext "fix" half (serial, button) same as the real
decoder always can, but leaves the hop (and therefore the counter)
undecoded, flagged via `"encrypted": True, "counter": None`. This is the
same thing real firmware shows for a capture whose manufacturer key it
doesn't have ("MF:Unknown" with cnt:0, per
subghz_protocol_star_line_check_remote_controller_selector's fallback).

encode_with_key_star_line() *can* build a fully valid, decryptable frame
when given a manufacturer key, since encoding is simple-learning KeeLoq
encrypt (no keystore lookup needed, just the one key the caller already
has) — `key` bytes therefore carry two pieces, not one: all but the last
8 bytes are the 24-bit serial (as with every other rolling protocol in
this registry), and the last 8 bytes are the real secret: the fob's
64-bit manufacturer key.

Bit stream (PWM, no Manchester): a preamble of (te_long*2, te_long*2)
on/off pairs, then 64 data bits, each one on/off pair of equal duration
(te_long = bit 1, te_short = bit 0) — read MSB-first off the wire, but
the wire order is itself the *reverse* bit order of the logical 64-bit
code (fix << 32 | hop): the first bit sent is bit 0 (LSB) of that value,
the last bit sent is bit 63 (MSB). `_reverse_bits_64` undoes this on
decode; encode walks the logical value's bits directly in that same
order instead of calling the C reverse-then-MSB-first dance, since the
two are equivalent (see git history/PR description for the derivation).
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 250
_TE_LONG = 500
_TE_DELTA = 120
_TE_LONG2 = _TE_LONG * 2
_MIN_BITS = 64
_BIT_LEN = 64
_HEADER_PAIRS = 6
_KEELOQ_NLF = 0x3A5C742E
_MANUFACTURER_KEY_BYTES = 8


def _bit(x: int, n: int) -> int:
    return (x >> n) & 1


def _g5(x: int, a: int, b: int, c: int, d: int, e: int) -> int:
    return _bit(x, a) + _bit(x, b) * 2 + _bit(x, c) * 4 + _bit(x, d) * 8 + _bit(x, e) * 16


def keeloq_encrypt(data: int, key: int) -> int:
    """subghz_protocol_keeloq_common_encrypt, transliterated exactly."""
    x = data & 0xFFFFFFFF
    for r in range(528):
        bit31 = (
            _bit(x, 0) ^ _bit(x, 16) ^ _bit(key, r & 63) ^ _bit(_KEELOQ_NLF, _g5(x, 1, 9, 20, 26, 31))
        )
        x = ((x >> 1) | (bit31 << 31)) & 0xFFFFFFFF
    return x


def keeloq_decrypt(data: int, key: int) -> int:
    """subghz_protocol_keeloq_common_decrypt, transliterated exactly."""
    x = data & 0xFFFFFFFF
    for r in range(528):
        bit0 = _bit(x, 31) ^ _bit(x, 15) ^ _bit(key, (15 - r) & 63) ^ _bit(_KEELOQ_NLF, _g5(x, 0, 8, 19, 25, 30))
        x = ((x << 1) | bit0) & 0xFFFFFFFF
    return x


def _reverse_bits_64(x: int) -> int:
    r = 0
    for i in range(64):
        r = (r << 1) | ((x >> i) & 1)
    return r


def _is_short(duration: int) -> bool:
    return abs(duration - _TE_SHORT) < _TE_DELTA


def _is_long(duration: int) -> bool:
    return abs(duration - _TE_LONG) < _TE_DELTA


def _is_long2(duration: int) -> bool:
    return abs(duration - _TE_LONG2) < _TE_DELTA * 2


class _StarLineDecoder:
    RESET, CHECK_PREAMBLE, SAVE_DURATION, CHECK_DURATION = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.header_count = 0
        self.te_last = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.result: dict | None = None

    def _add_bit(self, bit: int) -> None:
        if self.decode_count_bit < _MIN_BITS:
            self.decode_data = (self.decode_data << 1) | bit
        self.decode_count_bit += 1

    def _commit(self) -> None:
        yek = _reverse_bits_64(self.decode_data & 0xFFFFFFFFFFFFFFFF)
        fix = (yek >> 32) & 0xFFFFFFFF
        hop = yek & 0xFFFFFFFF
        serial = fix & 0xFFFFFF
        button = (fix >> 24) & 0xFF

        self.result = {
            "protocol": "StarLine",
            "manufacturer": "StarLine",
            "key": yek,
            "bit_len": _BIT_LEN,
            "te": _TE_SHORT,
            "serial": serial,
            "counter": None,
            "button": button,
            "encrypted": True,
            "hop": hop,
        }

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level:
                if _is_long2(duration):
                    self.step = self.CHECK_PREAMBLE
                    self.header_count += 1
                elif self.header_count > 4:
                    self.decode_data = 0
                    self.decode_count_bit = 0
                    self.te_last = duration
                    self.step = self.CHECK_DURATION
            else:
                self.header_count = 0
            return

        if self.step == self.CHECK_PREAMBLE:
            if (not level) and _is_long2(duration):
                self.step = self.RESET
            else:
                self.header_count = 0
                self.step = self.RESET
            return

        if self.step == self.SAVE_DURATION:
            if level:
                if duration >= _TE_LONG + _TE_DELTA:
                    self.step = self.RESET
                    if _MIN_BITS <= self.decode_count_bit <= _MIN_BITS + 2:
                        self._commit()
                    self.decode_data = 0
                    self.decode_count_bit = 0
                    self.header_count = 0
                else:
                    self.te_last = duration
                    self.step = self.CHECK_DURATION
            else:
                self.step = self.RESET
            return

        # step == CHECK_DURATION
        if level:
            self.step = self.RESET
            return
        if _is_short(self.te_last) and _is_short(duration):
            self._add_bit(0)
        elif _is_long(self.te_last) and _is_long(duration):
            self._add_bit(1)
        else:
            self.step = self.RESET
            return
        self.step = self.SAVE_DURATION


def decode_star_line(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _StarLineDecoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None


def encode_with_key_star_line(key: bytes, counter: int, bits: int, te: int) -> str | None:
    """Build one StarLine frame. `key`'s last 8 bytes are the fob's 64-bit
    manufacturer key (the real secret -- see module docstring); every byte
    before that is the 24-bit serial. Always encodes button=1 -- the
    _RollingProtocol interface has no button parameter. `te` is accepted
    for interface compatibility but unused: timings are fixed constants.
    """
    if bits not in (0, _BIT_LEN):
        return None
    if len(key) <= _MANUFACTURER_KEY_BYTES:
        return None

    manufacturer_key = int.from_bytes(key[-_MANUFACTURER_KEY_BYTES:], "big")
    serial = int.from_bytes(key[:-_MANUFACTURER_KEY_BYTES], "big") & 0xFFFFFF
    button = 1
    counter &= 0xFFFF

    fix = (button << 24) | serial
    decrypt = (button << 24) | ((serial & 0xFF) << 16) | counter
    hop = keeloq_encrypt(decrypt, manufacturer_key)
    yek = (fix << 32) | hop

    parts: list[int] = []
    for _ in range(_HEADER_PAIRS):
        parts += [_TE_LONG2, -_TE_LONG2]

    for k in range(64):
        bit = (yek >> k) & 1
        te_bit = _TE_LONG if bit else _TE_SHORT
        parts += [te_bit, -te_bit]

    parts.append(_TE_LONG2)

    return " ".join(str(p) for p in parts)
