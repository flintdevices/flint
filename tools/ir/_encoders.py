"""IR protocol encoders for Flipper-format parsed signals.

Bit layouts, timings, stop bits and repeat rules mirror the Flipper Zero
firmware (lib/infrared/encoder_decoder/*) so that ``type: parsed`` entries from
Flipper-IRDB produce the same waveform a Flipper would.

Output contract (shared with ``IrPort.send``): a flat list of alternating
mark/space durations in microseconds that *starts with a mark and ends with a
mark*. No trailing inter-frame gap, no zero-length filler samples.
"""
from __future__ import annotations

import struct
from typing import Any

_MAX_US = 65535


def timings_to_bytes(timings: list[int]) -> bytes:
    out = bytearray()
    for t in timings:
        out += struct.pack(">H", min(t, _MAX_US))
    return bytes(out)


def split_long_gaps(timings: list[int]) -> list[tuple[bytes, int]] | None:
    """Split a raw capture at spaces too long for the uint16 pattern format.

    Returns ``[(pattern_bytes, gap_after_us), ...]`` — the caller sends each part
    and waits the exact gap in between — or None when nothing exceeds the limit.
    Parts start and end with a mark (spaces sit at odd indices).
    """
    cuts = [i for i, t in enumerate(timings) if i % 2 == 1 and t > _MAX_US and i < len(timings) - 1]
    if not cuts:
        return None
    parts: list[tuple[bytes, int]] = []
    start = 0
    for i in cuts:
        parts.append((timings_to_bytes(timings[start:i]), timings[i]))
        start = i + 1
    parts.append((timings_to_bytes(timings[start:]), 0))
    return parts


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _lsb(value: int, nbits: int) -> list[int]:
    """``nbits`` bits of ``value``, least-significant bit first."""
    return [(value >> i) & 1 for i in range(nbits)]


def _msb(value: int, nbits: int) -> list[int]:
    """``nbits`` bits of ``value``, most-significant bit first."""
    return [(value >> i) & 1 for i in range(nbits - 1, -1, -1)]


def _pdwm(
    preamble: tuple[int, int],
    bit0: tuple[int, int],
    bit1: tuple[int, int],
    bits: list[int],
    stop_mark: int | None,
) -> list[int]:
    """Pulse-distance/width frame: preamble, (mark, space) per bit, stop mark."""
    out = [preamble[0], preamble[1]]
    for b in bits:
        out += list(bit1 if b else bit0)
    if stop_mark is not None:
        out.append(stop_mark)
    return out


def _repeat(frame: list[int], count: int, gap: int) -> list[int]:
    """``count`` copies of ``frame`` separated by ``gap`` µs of silence."""
    out: list[int] = []
    for i in range(count):
        if i:
            out.append(gap)
        out += frame
    return out


# ---------------------------------------------------------------------------
# NEC family
# ---------------------------------------------------------------------------

def _nec_frame(bits: list[int]) -> list[int]:
    return _pdwm((9000, 4500), (560, 560), (560, 1690), bits, stop_mark=560)


def _encode_nec(addr: int, cmd: int) -> list[int]:
    addr &= 0xFF
    cmd &= 0xFF
    return _nec_frame(_lsb(addr, 8) + _lsb(~addr & 0xFF, 8) + _lsb(cmd, 8) + _lsb(~cmd & 0xFF, 8))


def _encode_nec_ext(addr: int, cmd: int) -> list[int]:
    """NECext: 16-bit address and 16-bit command, both taken verbatim."""
    return _nec_frame(_lsb(addr & 0xFFFF, 16) + _lsb(cmd & 0xFFFF, 16))


def _encode_nec42(addr: int, cmd: int) -> list[int]:
    addr &= 0x1FFF
    cmd &= 0xFF
    return _nec_frame(
        _lsb(addr, 13) + _lsb(~addr & 0x1FFF, 13) + _lsb(cmd, 8) + _lsb(~cmd & 0xFF, 8)
    )


def _encode_nec42_ext(addr: int, cmd: int) -> list[int]:
    return _nec_frame(_lsb(addr & 0x3FFFFFF, 26) + _lsb(cmd & 0xFFFF, 16))


# ---------------------------------------------------------------------------
# Samsung / RCA / Pioneer / Kaseikyo
# ---------------------------------------------------------------------------

def _encode_samsung32(addr: int, cmd: int) -> list[int]:
    addr &= 0xFF
    cmd &= 0xFF
    bits = _lsb(addr, 8) + _lsb(addr, 8) + _lsb(cmd, 8) + _lsb(~cmd & 0xFF, 8)
    return _pdwm((4500, 4500), (550, 550), (550, 1650), bits, stop_mark=550)


def _encode_rca(addr: int, cmd: int) -> list[int]:
    addr &= 0xF
    cmd &= 0xFF
    bits = _lsb(addr, 4) + _lsb(cmd, 8) + _lsb(~addr & 0xF, 4) + _lsb(~cmd & 0xFF, 8)
    return _pdwm((4000, 4000), (500, 1000), (500, 2000), bits, stop_mark=500)


def _encode_pioneer(addr: int, cmd: int) -> list[int]:
    addr &= 0xFF
    cmd &= 0xFF
    # 32 data bits. The Flipper encoder appends a 33rd zero bit, but captures of real
    # Pioneer remotes (and the Flipper unit-test fixtures) are 32 bits + stop mark.
    bits = _lsb(addr, 8) + _lsb(~addr & 0xFF, 8) + _lsb(cmd, 8) + _lsb(~cmd & 0xFF, 8)
    frame = _pdwm((8500, 4225), (500, 500), (500, 1500), bits, stop_mark=500)
    return _repeat(frame, 2, 26000)


def _encode_kaseikyo(addr: int, cmd: int) -> list[int]:
    ident = (addr >> 24) & 3
    vendor = (addr >> 8) & 0xFFFF
    genre1 = (addr >> 4) & 0xF
    genre2 = addr & 0xF
    cmd &= 0x3FF
    b0, b1 = vendor & 0xFF, vendor >> 8
    parity = b0 ^ b1
    parity = (parity & 0xF) ^ (parity >> 4)
    b2 = (parity & 0xF) | (genre1 << 4)
    b3 = genre2 | ((cmd & 0xF) << 4)
    b4 = (ident << 6) | (cmd >> 4)
    b5 = b2 ^ b3 ^ b4
    bits: list[int] = []
    for byte in (b0, b1, b2, b3, b4, b5):
        bits += _lsb(byte, 8)
    return _pdwm((3456, 1728), (432, 432), (432, 1296), bits, stop_mark=432)


# ---------------------------------------------------------------------------
# Sony SIRC (12/15/20 bit)
# ---------------------------------------------------------------------------

_SIRC_PERIOD = 45000   # start-to-start of consecutive frames
_SIRC_FRAMES = 3       # receivers expect at least 3 frames


def _encode_sirc(addr: int, cmd: int, addr_bits: int = 5) -> list[int]:
    """SIRC: 7 command bits then ``addr_bits`` address bits, LSB first."""
    bits = _lsb(cmd & 0x7F, 7) + _lsb(addr & ((1 << addr_bits) - 1), addr_bits)
    frame = [2400, 600]
    for b in bits:
        frame += [1200 if b else 600, 600]
    frame.pop()  # the last space is folded into the inter-frame gap
    gap = _SIRC_PERIOD - sum(frame)
    return _repeat(frame, _SIRC_FRAMES, gap)


# ---------------------------------------------------------------------------
# Manchester protocols (RC5 / RC5X / RC6)
# ---------------------------------------------------------------------------

def _manchester(
    bits: list[int],
    unit: int,
    *,
    one_space_first: bool = True,
    double_at: int | None = None,
) -> list[int]:
    """Biphase-encode ``bits`` into alternating mark/space durations.

    ``one_space_first`` selects the polarity: RC5 sends a 1 as space→mark, RC6
    as mark→space. ``double_at`` is the index of a bit whose halves are twice as
    long (the RC6 toggle bit). Adjacent half-bits of the same level merge. Idle
    line before the first mark and after the last one is dropped, so the result
    starts and ends with a mark.
    """
    halves: list[tuple[bool, int]] = []  # (is_mark, duration)
    for i, b in enumerate(bits):
        dur = unit * (2 if i == double_at else 1)
        first_is_mark = (not b) if one_space_first else bool(b)
        halves += [(first_is_mark, dur), (not first_is_mark, dur)]

    merged: list[tuple[bool, int]] = []
    for is_mark, dur in halves:
        if merged and merged[-1][0] == is_mark:
            merged[-1] = (is_mark, merged[-1][1] + dur)
        else:
            merged.append((is_mark, dur))

    while merged and not merged[0][0]:
        merged.pop(0)
    while merged and not merged[-1][0]:
        merged.pop()
    return [dur for _, dur in merged]


def _encode_rc5(addr: int, cmd: int, extended: bool = False, toggle: int = 0) -> list[int]:
    """RC5 / RC5X: start, start2, toggle, 5 address bits, 6 command bits.

    Flipper tells the two apart only by the second start bit (1 = RC5, 0 = RC5X)
    and carries a 6-bit command in both; Flipper-IRDB entries were decoded that way.
    """
    bits = [1, 0 if extended else 1, toggle & 1] + _msb(addr & 0x1F, 5) + _msb(cmd & 0x3F, 6)
    return _manchester(bits, 888, one_space_first=True)


def _encode_rc6(addr: int, cmd: int, toggle: int = 0) -> list[int]:
    """RC6 mode 0: start, 3 mode bits, double-width toggle, 8 address, 8 command."""
    bits = [1, 0, 0, 0, toggle & 1] + _msb(addr & 0xFF, 8) + _msb(cmd & 0xFF, 8)
    return [2666, 889] + _manchester(bits, 444, one_space_first=False, double_at=4)


# ---------------------------------------------------------------------------
# Flipper `parsed` entry → waveform
# ---------------------------------------------------------------------------

def _field(c: dict[str, Any], key: str) -> int:
    """Flipper stores multi-byte fields as little-endian hex bytes: "EA C7 00 00"."""
    raw = bytes.fromhex("".join(c[key].split()))
    return int.from_bytes(raw, "little")


def encode_parsed(c: dict[str, Any]) -> dict[str, Any] | None:
    protocol = c.get("protocol", "").upper()
    try:
        addr = _field(c, "address")
        cmd = _field(c, "command")
    except (KeyError, ValueError):
        return None

    freq = 38000
    if protocol == "NEC":
        timings = _encode_nec(addr, cmd)
    elif protocol == "NECEXT":
        timings = _encode_nec_ext(addr, cmd)
    elif protocol == "NEC42":
        timings = _encode_nec42(addr, cmd)
    elif protocol == "NEC42EXT":
        timings = _encode_nec42_ext(addr, cmd)
    elif protocol == "SAMSUNG32":
        timings = _encode_samsung32(addr, cmd)
    elif protocol == "RCA":
        timings = _encode_rca(addr, cmd)
    elif protocol == "PIONEER":
        timings, freq = _encode_pioneer(addr, cmd), 40000
    elif protocol == "KASEIKYO":
        timings = _encode_kaseikyo(addr, cmd)
    elif protocol in ("RC5", "RC5X"):
        timings, freq = _encode_rc5(addr, cmd, extended=protocol == "RC5X"), 36000
    elif protocol == "RC6":
        timings, freq = _encode_rc6(addr, cmd), 36000
    elif protocol in ("SIRC", "SIRC15", "SIRC20"):
        addr_bits = {"SIRC": 5, "SIRC15": 8, "SIRC20": 13}[protocol]
        timings, freq = _encode_sirc(addr, cmd, addr_bits), 40000
    else:
        return None

    return {"name": c.get("name", "?"), "freq": freq, "duty": 0.33, "data": timings_to_bytes(timings)}
