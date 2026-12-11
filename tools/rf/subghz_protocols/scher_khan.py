"""Scher-Khan (Magicar/Magic Code family) -- decode-only PWM protocol
with no cipher at all (issue #274, ProtoPirate port).

Ported from ProtoPirate's protocols/scher_khan.c. There is no encoder
in the origin firmware (`subghz_protocol_scher_khan_encoder` is an
all-NULL stub, same shape as fiat_v2.py/ford_v3.py's cell path), so
this port is decode-only.

Framing is plain PWM, not Manchester: a `2*te_short` HIGH preamble
pulse, at least two header pairs (HIGH `2*te_short`/`te_short` then LOW
matching one of those two durations), a start bit (HIGH `te_short`
followed by a LOW matching `te_short` or `2*te_short`), then
HIGH/LOW pulse *pairs* where both halves near `te_short` encode a 0 bit
and both halves near `te_long` encode a 1 bit -- any other pairing
resets the frame. A HIGH pulse at or above `2*te_delta + te_long`
during bit accumulation is the stop marker and ends the frame. Bit
count is itself the signal: the real firmware (`get_string`'s
`check_remote_controller`) reports a different fixed-name "variant"
per exact `data_count_bit` value (35 = static Magic Code, 51 = dynamic
Magic Code with real serial/button/counter fields, 57/63/64/81/82 =
other Magicar/Magic-Code-Pro frame shapes with no field extraction
defined in the origin file at all) -- ported as-is: only the 51-bit
variant has real serial/button/counter extraction; everything else
(including the 35-bit "static" magic code) reports zeroed fields,
matching the origin's own `check_remote_controller` exactly.
"""
from __future__ import annotations

from tools.rf.subghz_protocols._common import _parse

_TE_SHORT = 750
_TE_LONG = 1100
_TE_DELTA = 160
_MIN_BIT_COUNT = 35

_VARIANT_NAMES = {
    35: "MAGIC CODE, Static",
    51: "MAGIC CODE, Dynamic",
    57: "MAGIC CODE PRO/PRO2",
    63: "MAGIC CODE, Response",
    64: "MAGICAR, Response",
    81: "MAGIC CODE PRO, Response",
    82: "MAGIC CODE PRO, Response",
}


def _diff(a: int, b: int) -> int:
    return abs(a - b)


def _is_near(duration: int, center: int) -> bool:
    return _diff(duration, center) < _TE_DELTA


def _extract_fields(data: int, bit_count: int) -> dict:
    """subghz_protocol_scher_khan_check_remote_controller, transliterated
    exactly -- only the 51-bit "Dynamic" variant has real fields."""
    variant = _VARIANT_NAMES.get(bit_count, "Unknown")

    if bit_count == 51:
        serial = ((data >> 24) & 0xFFFFFF0) | ((data >> 20) & 0x0F)
        button = (data >> 24) & 0x0F
        counter = data & 0xFFFF
        return {"variant": variant, "serial": serial, "button": button, "counter": counter}

    return {"variant": variant, "serial": 0, "button": 0, "counter": 0}


class _ScherKhanDecoder:
    RESET, CHECK_PREAMBLE, SAVE_DURATION, CHECK_DURATION = range(4)

    def __init__(self) -> None:
        self.step = self.RESET
        self.te_last = 0
        self.header_count = 0
        self.decode_data = 0
        self.decode_count_bit = 0
        self.result: dict | None = None

    def _add_bit(self, bit: int) -> None:
        self.decode_data = ((self.decode_data << 1) | bit) & 0xFFFFFFFFFFFFFFFF
        self.decode_count_bit += 1

    def feed(self, level: bool, duration: int) -> None:
        if self.step == self.RESET:
            if level and _is_near(duration, _TE_SHORT * 2):
                self.step = self.CHECK_PREAMBLE
                self.te_last = duration
                self.header_count = 0
            return

        if self.step == self.CHECK_PREAMBLE:
            if level:
                if _is_near(duration, _TE_SHORT * 2) or _is_near(duration, _TE_SHORT):
                    self.te_last = duration
                else:
                    self.step = self.RESET
                return

            if _is_near(duration, _TE_SHORT * 2) or _is_near(duration, _TE_SHORT):
                if _is_near(self.te_last, _TE_SHORT * 2):
                    self.header_count += 1
                    return
                if _is_near(self.te_last, _TE_SHORT):
                    if self.header_count >= 2:
                        self.step = self.SAVE_DURATION
                        self.decode_data = 0
                        self.decode_count_bit = 1
                    else:
                        self.step = self.RESET
                else:
                    self.step = self.RESET
            else:
                self.step = self.RESET
            return

        if self.step == self.SAVE_DURATION:
            if not level:
                self.step = self.RESET
                return
            if duration >= (_TE_DELTA * 2 + _TE_LONG):
                self.step = self.RESET
                if self.decode_count_bit >= _MIN_BIT_COUNT:
                    self.result = {
                        "protocol": "Scher-Khan",
                        "manufacturer": "Scher-Khan",
                        "bit_len": self.decode_count_bit,
                        "te": _TE_SHORT,
                        "encrypted": False,
                        **_extract_fields(self.decode_data, self.decode_count_bit),
                        "key": self.decode_data,
                    }
                self.decode_data = 0
                self.decode_count_bit = 0
                return
            self.te_last = duration
            self.step = self.CHECK_DURATION
            return

        # step == CHECK_DURATION
        if level:
            self.step = self.RESET
            return
        if _is_near(self.te_last, _TE_SHORT) and _is_near(duration, _TE_SHORT):
            self._add_bit(0)
            self.step = self.SAVE_DURATION
        elif _is_near(self.te_last, _TE_LONG) and _is_near(duration, _TE_LONG):
            self._add_bit(1)
            self.step = self.SAVE_DURATION
        else:
            self.step = self.RESET


def decode_scher_khan(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None

    decoder = _ScherKhanDecoder()
    for value in parts:
        decoder.feed(value > 0, abs(value))
        if decoder.result is not None:
            return decoder.result
    return None
