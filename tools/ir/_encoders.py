"""IR protocol encoders for Flipper-format parsed signals."""
from __future__ import annotations

import struct
from typing import Any


def timings_to_bytes(timings: list[int]) -> bytes:
    out = bytearray()
    for t in timings:
        out += struct.pack(">H", min(t, 65535))
    return bytes(out)


def encode_parsed(c: dict[str, Any]) -> dict[str, Any] | None:
    protocol = c.get("protocol", "").upper()
    try:
        addr = int(c["address"].split()[0], 16)
        cmd = int(c["command"].split()[0], 16)
    except (KeyError, ValueError, IndexError):
        return None

    if protocol == "NEC":
        timings = _encode_nec(addr, cmd)
        freq = 38000
    elif protocol in ("NECEXT", "NECEXT"):
        addr2 = int(c["address"].split()[1], 16) if len(c["address"].split()) > 1 else 0
        timings = _encode_nec_ext(addr, addr2, cmd)
        freq = 38000
    elif protocol == "SAMSUNG32":
        timings = _encode_samsung32(addr, cmd)
        freq = 38000
    elif protocol == "RC5":
        timings = _encode_rc5(addr, cmd)
        freq = 36000
    elif protocol == "RC6":
        timings = _encode_rc6(addr, cmd)
        freq = 36000
    elif protocol == "SIRC":
        timings = _encode_sirc(addr, cmd)
        freq = 40000
    else:
        return None

    return {"name": c.get("name", "?"), "freq": freq, "data": timings_to_bytes(timings)}


def _encode_nec(addr: int, cmd: int) -> list[int]:
    bits = _nec_bits(addr, addr ^ 0xFF, cmd, cmd ^ 0xFF)
    return [9000, 4500] + bits + [562]


def _encode_nec_ext(addr: int, addr_hi: int, cmd: int) -> list[int]:
    bits = _nec_bits(addr, addr_hi, cmd, cmd ^ 0xFF)
    return [9000, 4500] + bits + [562]


def _nec_bits(b0: int, b1: int, b2: int, b3: int) -> list[int]:
    out: list[int] = []
    for byte in (b0, b1, b2, b3):
        for i in range(8):
            if (byte >> i) & 1:
                out += [562, 1688]
            else:
                out += [562, 562]
    return out


def _encode_samsung32(addr: int, cmd: int) -> list[int]:
    bits: list[int] = []
    for byte in (addr, addr, cmd, cmd ^ 0xFF):
        for i in range(8):
            if (byte >> i) & 1:
                bits += [550, 1650]
            else:
                bits += [550, 550]
    return [4500, 4500] + bits + [550]


def _encode_rc5(addr: int, cmd: int) -> list[int]:
    unit = 889
    bits = [1, 1, 0]
    for i in range(4, -1, -1):
        bits.append((addr >> i) & 1)
    for i in range(5, -1, -1):
        bits.append((cmd >> i) & 1)
    return _manchester(bits, unit)


def _encode_rc6(addr: int, cmd: int) -> list[int]:
    unit = 444
    leader = [2666, 889]
    bits = [1] + [0, 0, 0] + [0]
    bits += [(addr >> (7 - i)) & 1 for i in range(8)]
    bits += [(cmd >> (7 - i)) & 1 for i in range(8)]
    return leader + _manchester(bits, unit)


def _manchester(bits: list[int], unit: int) -> list[int]:
    timings: list[int] = []
    for b in bits:
        if b:
            timings += [unit, unit]
        else:
            timings += [unit, unit]
    return timings


def _encode_sirc(addr: int, cmd: int) -> list[int]:
    start = [2400, 600]
    bits: list[int] = []
    for i in range(6, -1, -1):
        bits += [1200, 600] if (cmd >> i) & 1 else [600, 600]
    for i in range(4, -1, -1):
        bits += [1200, 600] if (addr >> i) & 1 else [600, 600]
    return start + bits
