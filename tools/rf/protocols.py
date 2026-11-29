"""SubGHz fixed-code protocol encode/decode — pure signal-timing logic, no
hardware involved (see tools/CLAUDE.md layer isolation: this is tool-layer
domain logic shared across the RF tools, not a HAL primitive).

Protocol registry (issue #216): a decode/encode pair per static OOK
protocol, ported from Momentum firmware's lib/subghz/protocols/*.c —
Princeton (EV1527), CAME, Nice FLO, Linear, Holtek, GateTX and Cham_Code
(Chamberlain garage-door code). Dynamic/rolling-code protocols (KeeLoq,
Security+ 2.0, Star Line, ...) are out of scope: decode-and-display-only
policy is an open decision (see issue #216 comment), not needed for this
first static-code batch.

Timing model: every protocol here is OOK, described as a sequence of
signed-microsecond durations (flint's signal["data"] format — positive =
carrier on, negative = off). Each protocol decoder scans for its sync/header
pattern anywhere in the string (so leading noise or a partial repeat before
the real frame still decodes) and each encoder builds one frame's durations
from a key.

Two registry entry points tie this together (what the issue asks for):

* decode(data) -> dict | None       try every registered protocol in turn.
* encode(protocol, key, bits, te) -> str | None   build one frame, or None
  if the protocol/bit-count combination can't be transmitted.

Decoders report the protocol's *nominal* te_short (a fixed constant, as
Flipper's own decoders do for every protocol here except Princeton — none
of them measure Te from the capture) so a decoded signal can be re-encoded
immediately. Encoders honour whatever `te` is given (e.g. from a loaded
.sub file), since a real file is free to record a different Te.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

# --------------------------------------------------------------------------- #
# Princeton (EV1527) — 24-bit fixed code, the original MVP (issue #117).      #
# Kept exactly as shipped: te is measured from the sync pulse itself,        #
# unlike every other protocol below, and "Princeton (EV1527)" is the        #
# display string already relied on by rf_scan.py, rf_signal_gen.py,         #
# rf_bruteforce.py and their tests — do not change it.                      #
# --------------------------------------------------------------------------- #

_BIT_LEN = 24
_SYNC_LOW_UNITS = 31
_SYNC_RATIO_MIN = 20.0  # generous tolerance around the nominal 31x sync gap
_SYNC_RATIO_MAX = 42.0


def _parse(data: str) -> list[int] | None:
    """Space-separated signed-microsecond durations, or None if malformed."""
    if not data:
        return None
    try:
        return [int(x) for x in data.split()]
    except ValueError:
        return None


def decode_princeton(data: str) -> dict | None:
    """Decode a space-separated signed-microsecond timing string (flint's
    signal["data"] format — positive=high, negative=low) as a Princeton/
    EV1527 24-bit fixed code. Returns None if no valid sync+24-bit pattern
    is found anywhere in the string (so a capture with leading noise or a
    partial repeat before the real sync still decodes).
    """
    parts = _parse(data)
    if parts is None:
        return None

    n = len(parts)
    needed_after_sync = _BIT_LEN * 2
    for start in range(0, n - 1):
        h, low = parts[start], parts[start + 1]
        if h <= 0 or low >= 0:
            continue
        ratio = -low / h
        if not (_SYNC_RATIO_MIN <= ratio <= _SYNC_RATIO_MAX):
            continue

        te = h
        bits_start = start + 2
        if bits_start + needed_after_sync > n:
            continue

        value = 0
        ok = True
        for i in range(_BIT_LEN):
            bh = parts[bits_start + i * 2]
            bl = parts[bits_start + i * 2 + 1]
            if bh <= 0 or bl >= 0:
                ok = False
                break
            bh_units = round(bh / te)
            bl_units = round(-bl / te)
            if (bh_units, bl_units) == (1, 3):
                bit = 0
            elif (bh_units, bl_units) == (3, 1):
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit

        if ok:
            return {
                "protocol": "Princeton (EV1527)",
                "key": value,
                "bit_len": _BIT_LEN,
                "te": te,
            }

    return None


def encode_princeton(key: int, te: int = 350) -> str:
    """Build the timing string for a Princeton/EV1527 24-bit fixed code —
    the inverse of decode_princeton(). Used both by tests and by
    tools/rf/rf_signal_gen.py (#119) to construct a payload for
    hal.rf_transmit().
    """
    parts: list[int] = [te, -te * _SYNC_LOW_UNITS]
    for i in range(_BIT_LEN - 1, -1, -1):
        bit = (key >> i) & 1
        if bit:
            parts += [te * 3, -te]
        else:
            parts += [te, -te * 3]
    return " ".join(str(p) for p in parts)


def _encode_princeton_entry(key: int, bits: int, te: int) -> str | None:
    if bits not in (0, _BIT_LEN):
        return None
    return encode_princeton(key, te or 350)


# --------------------------------------------------------------------------- #
# "CAME family": CAME, Nice FLO, Holtek, GateTX. All four share one frame    #
# shape in Flipper's firmware: a LOW header, a single HIGH start bit, then   #
# data_count_bit bit-pairs of (LOW, HIGH) where a "0" is (short, long) and a #
# "1" is (long, short) — they differ only in te_short/te_long/te_delta, the  #
# header's length, the start bit's length, how long a LOW has to be before  #
# it means "end of frame" rather than "part of a bit", and the valid bit    #
# counts. Holtek additionally requires its top nibble to read 0x5.          #
# --------------------------------------------------------------------------- #


def _decode_came_family(
    parts: list[int], n: int, *,
    header_center: int, header_tol: int,
    start_center: int, start_tol: int,
    te_short: int, te_long: int, short_tol: int, long_tol: int,
    gap_threshold: int, valid_bit_counts: Iterable[int], max_bits: int,
    header_validator: Callable[[int, int], bool] | None = None,
) -> tuple[int, int] | None:
    for start in range(n - 1):
        h = parts[start]
        if h >= 0 or abs(-h - header_center) >= header_tol:
            continue
        idx = start + 1
        if idx >= n or parts[idx] <= 0 or abs(parts[idx] - start_center) >= start_tol:
            continue
        idx += 1

        value, count = 0, 0
        while count < max_bits:
            if idx + 1 >= n:
                break
            low, high = parts[idx], parts[idx + 1]
            if low >= 0 or high <= 0:
                break
            low_abs = -low
            if low_abs >= gap_threshold:
                break
            if abs(low_abs - te_short) < short_tol and abs(high - te_long) < long_tol:
                bit = 0
            elif abs(low_abs - te_long) < long_tol and abs(high - te_short) < short_tol:
                bit = 1
            else:
                break
            value = (value << 1) | bit
            count += 1
            idx += 2

        if count in valid_bit_counts and (header_validator is None or header_validator(value, count)):
            return value, count
    return None


def _encode_came_family(key: int, bits: int, te: int, *, header_mult: int, start_is_long: bool) -> str:
    te_long = te * 2
    start = te_long if start_is_long else te
    parts: list[int] = [-(te * header_mult), start]
    for i in range(bits - 1, -1, -1):
        bit = (key >> i) & 1
        parts += [-te_long, te] if bit else [-te, te_long]
    return " ".join(str(p) for p in parts)


# --- CAME: 12 or 24-bit fixed code ---------------------------------------- #

_CAME_TE_SHORT, _CAME_TE_LONG, _CAME_TE_DELTA = 320, 640, 150
_CAME_BIT_COUNTS = frozenset({12, 24})


def decode_came(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_CAME_TE_SHORT * 56, header_tol=_CAME_TE_DELTA * 63,
        start_center=_CAME_TE_SHORT, start_tol=_CAME_TE_DELTA,
        te_short=_CAME_TE_SHORT, te_long=_CAME_TE_LONG,
        short_tol=_CAME_TE_DELTA, long_tol=_CAME_TE_DELTA,
        gap_threshold=_CAME_TE_SHORT * 4, valid_bit_counts=_CAME_BIT_COUNTS, max_bits=24,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "CAME", "key": key, "bit_len": bits, "te": _CAME_TE_SHORT}


def encode_came(key: int, bits: int = 24, te: int = 320) -> str | None:
    if bits not in _CAME_BIT_COUNTS:
        return None
    header_mult = 76 if bits == 24 else 47
    return _encode_came_family(key, bits, te or _CAME_TE_SHORT, header_mult=header_mult, start_is_long=False)


# --- Nice FLO: 12..24-bit fixed code -------------------------------------- #

_NICE_FLO_TE_SHORT, _NICE_FLO_TE_LONG, _NICE_FLO_TE_DELTA = 700, 1400, 200
_NICE_FLO_BIT_COUNTS = range(12, 25)


def decode_nice_flo(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_NICE_FLO_TE_SHORT * 36, header_tol=_NICE_FLO_TE_DELTA * 36,
        start_center=_NICE_FLO_TE_SHORT, start_tol=_NICE_FLO_TE_DELTA,
        te_short=_NICE_FLO_TE_SHORT, te_long=_NICE_FLO_TE_LONG,
        short_tol=_NICE_FLO_TE_DELTA, long_tol=_NICE_FLO_TE_DELTA,
        gap_threshold=_NICE_FLO_TE_SHORT * 4, valid_bit_counts=_NICE_FLO_BIT_COUNTS, max_bits=24,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "Nice FLO", "key": key, "bit_len": bits, "te": _NICE_FLO_TE_SHORT}


def encode_nice_flo(key: int, bits: int = 12, te: int = 700) -> str | None:
    if bits not in _NICE_FLO_BIT_COUNTS:
        return None
    return _encode_came_family(key, bits, te or _NICE_FLO_TE_SHORT, header_mult=36, start_is_long=False)


# --- Holtek: 40-bit fixed code, top nibble must read 0x5 ------------------ #

_HOLTEK_TE_SHORT, _HOLTEK_TE_LONG, _HOLTEK_TE_DELTA = 430, 860, 100
_HOLTEK_BITS = 40
_HOLTEK_HEADER_NIBBLE = 0x5


def _holtek_header_ok(value: int, count: int) -> bool:
    return count == _HOLTEK_BITS and (value >> (count - 4)) & 0xF == _HOLTEK_HEADER_NIBBLE


def decode_holtek(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_HOLTEK_TE_SHORT * 36, header_tol=_HOLTEK_TE_DELTA * 36,
        start_center=_HOLTEK_TE_SHORT, start_tol=_HOLTEK_TE_DELTA,
        te_short=_HOLTEK_TE_SHORT, te_long=_HOLTEK_TE_LONG,
        short_tol=_HOLTEK_TE_DELTA, long_tol=_HOLTEK_TE_DELTA * 2,
        gap_threshold=_HOLTEK_TE_SHORT * 10 + _HOLTEK_TE_DELTA,
        valid_bit_counts=(_HOLTEK_BITS,), max_bits=_HOLTEK_BITS,
        header_validator=_holtek_header_ok,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "Holtek", "key": key, "bit_len": bits, "te": _HOLTEK_TE_SHORT}


def encode_holtek(key: int, bits: int = _HOLTEK_BITS, te: int = 430) -> str | None:
    if bits != _HOLTEK_BITS:
        return None
    return _encode_came_family(key, bits, te or _HOLTEK_TE_SHORT, header_mult=36, start_is_long=False)


# --- GateTX: 24-bit fixed code, HIGH start bit is the long unit ----------- #

_GATE_TX_TE_SHORT, _GATE_TX_TE_LONG, _GATE_TX_TE_DELTA = 350, 700, 100
_GATE_TX_BITS = 24


def decode_gate_tx(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    result = _decode_came_family(
        parts, len(parts),
        header_center=_GATE_TX_TE_SHORT * 47, header_tol=_GATE_TX_TE_DELTA * 47,
        start_center=_GATE_TX_TE_LONG, start_tol=_GATE_TX_TE_DELTA * 3,
        te_short=_GATE_TX_TE_SHORT, te_long=_GATE_TX_TE_LONG,
        short_tol=_GATE_TX_TE_DELTA, long_tol=_GATE_TX_TE_DELTA * 3,
        gap_threshold=_GATE_TX_TE_SHORT * 10 + _GATE_TX_TE_DELTA,
        valid_bit_counts=(_GATE_TX_BITS,), max_bits=_GATE_TX_BITS,
    )
    if result is None:
        return None
    key, bits = result
    return {"protocol": "GateTX", "key": key, "bit_len": bits, "te": _GATE_TX_TE_SHORT}


def encode_gate_tx(key: int, bits: int = _GATE_TX_BITS, te: int = 350) -> str | None:
    if bits != _GATE_TX_BITS:
        return None
    return _encode_came_family(key, bits, te or _GATE_TX_TE_SHORT, header_mult=49, start_is_long=True)


# --------------------------------------------------------------------------- #
# Linear: 10-bit fixed code. Opposite pulse order from the CAME family —    #
# each bit is (HIGH, LOW), "0" = (short, long), "1" = (long, short) — and   #
# the very last bit's LOW slot is a long end-of-frame gap (not a normal     #
# short/long duration) whose length also happens to double as the sync gap  #
# the next frame's decode scans for.                                       #
# --------------------------------------------------------------------------- #

_LINEAR_TE_SHORT, _LINEAR_TE_LONG, _LINEAR_TE_DELTA = 500, 1500, 350
_LINEAR_BITS = 10
_LINEAR_GAP_CENTER = _LINEAR_TE_SHORT * 42
_LINEAR_GAP_TOL = _LINEAR_TE_DELTA * 15


def decode_linear(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        h = parts[start]
        if h >= 0 or abs(-h - _LINEAR_GAP_CENTER) >= _LINEAR_GAP_TOL:
            continue
        idx = start + 1
        value = 0
        ok = True
        for i in range(_LINEAR_BITS):
            if idx + 1 >= n:
                ok = False
                break
            hi, lo = parts[idx], parts[idx + 1]
            if hi <= 0 or lo >= 0:
                ok = False
                break
            lo_abs = -lo
            is_last = i == _LINEAR_BITS - 1
            lo_ok_long = abs(lo_abs - _LINEAR_GAP_CENTER) < _LINEAR_GAP_TOL if is_last else \
                abs(lo_abs - _LINEAR_TE_LONG) < _LINEAR_TE_DELTA
            lo_ok_short = abs(lo_abs - _LINEAR_GAP_CENTER) < _LINEAR_GAP_TOL if is_last else \
                abs(lo_abs - _LINEAR_TE_SHORT) < _LINEAR_TE_DELTA
            if abs(hi - _LINEAR_TE_SHORT) < _LINEAR_TE_DELTA and lo_ok_long:
                bit = 0
            elif abs(hi - _LINEAR_TE_LONG) < _LINEAR_TE_DELTA and lo_ok_short:
                bit = 1
            else:
                ok = False
                break
            value = (value << 1) | bit
            idx += 2
        if ok:
            return {"protocol": "Linear", "key": value, "bit_len": _LINEAR_BITS, "te": _LINEAR_TE_SHORT}
    return None


def encode_linear(key: int, bits: int = _LINEAR_BITS, te: int = 500) -> str | None:
    if bits != _LINEAR_BITS:
        return None
    te = te or _LINEAR_TE_SHORT
    te_long = te * 3
    parts: list[int] = []
    for i in range(bits - 1, 0, -1):
        bit = (key >> i) & 1
        parts += [te_long, -te] if bit else [te, -te_long]
    if key & 1:
        parts += [te_long, -(te * 42)]
    else:
        parts += [te, -(te * 44)]
    return " ".join(str(p) for p in parts)


# --------------------------------------------------------------------------- #
# Cham_Code (Chamberlain garage-door DIP code): the odd one out. A 7, 8 or  #
# 9-bit DIP switch setting is packed into a fixed-size "tetrad" frame (each #
# DIP bit becomes a 4-chip symbol: STOP=0b0001, BIT_1=0b0011, BIT_0=0b0111, #
# i.e. (LOW, HIGH) = (3,1)/(2,2)/(1,3) chips of te_short each), with the    #
# DIP tetrads interleaved among fixed framing tetrads per bit-width. Ported #
# bit-for-bit from chamberlain_code.c's check_mask_and_parse/bit_to_code —  #
# the arithmetic is idiosyncratic by design, not derivable from first      #
# principles, so this is a literal translation rather than a re-derivation.#
# --------------------------------------------------------------------------- #

_CHAM_TE_SHORT, _CHAM_TE_DELTA = 1000, 200
_CHAM_MIN_BITS = 10  # Flipper's min_count_bit_for_found (tetrad count, not DIP bits)
_CHAM_MAX_TETRADS = 11
_CHAM_HEADER_CENTER = _CHAM_TE_SHORT * 39
_CHAM_HEADER_TOL = _CHAM_TE_DELTA * 20

_CHAM_STOP, _CHAM_BIT1, _CHAM_BIT0 = 0b0001, 0b0011, 0b0111
_CHAM_TETRAD_CHIPS = {_CHAM_STOP: (3, 1), _CHAM_BIT1: (2, 2), _CHAM_BIT0: (1, 3)}

_CHAM_MASK7, _CHAM_CHECK7 = 0xF000000FF0F, 0x10000001101
_CHAM_MASK8, _CHAM_CHECK8 = 0xF00000F00F, 0x1000001001
_CHAM_MASK9, _CHAM_CHECK9 = 0xF000000000F, 0x10000000001
_CHAM_FULL_MASK = (1 << 48) - 1


def _cham_bit_to_code(key: int, size: int) -> int:
    data = 0
    for i in range(size):
        bit = (key >> (size - i - 1)) & 1
        data = (data << 4) | (_CHAM_BIT1 if bit else _CHAM_BIT0)
    return data


def _cham_code_to_bit(data: int, size: int) -> int | None:
    value = 0
    for i in range(size):
        nibble = data & 0xF
        if nibble == _CHAM_BIT0:
            bit = 0
        elif nibble == _CHAM_BIT1:
            bit = 1
        else:
            return None
        value |= bit << i
        data >>= 4
    return value


def _cham_check_mask_and_parse(decode_data: int, count: int) -> tuple[int, int] | None:
    if count > _CHAM_MIN_BITS + 1:
        return None
    if (decode_data & _CHAM_MASK7) == _CHAM_CHECK7:
        cleared = decode_data & (~_CHAM_MASK7 & _CHAM_FULL_MASK)
        value, bits = (cleared >> 12) | ((cleared >> 4) & 0xF), 7
    elif (decode_data & _CHAM_MASK8) == _CHAM_CHECK8:
        cleared = decode_data & (~_CHAM_MASK8 & _CHAM_FULL_MASK)
        value, bits = (cleared >> 4) | (_CHAM_BIT0 << 8), 8
    elif (decode_data & _CHAM_MASK9) == _CHAM_CHECK9:
        cleared = decode_data & (~_CHAM_MASK9 & _CHAM_FULL_MASK)
        value, bits = cleared >> 4, 9
    else:
        return None
    key = _cham_code_to_bit(value, bits)
    if key is None:
        return None
    return key, bits


def decode_cham_code(data: str) -> dict | None:
    parts = _parse(data)
    if parts is None:
        return None
    n = len(parts)
    for start in range(n - 1):
        h = parts[start]
        if h >= 0 or abs(-h - _CHAM_HEADER_CENTER) >= _CHAM_HEADER_TOL:
            continue
        idx = start + 1
        if idx >= n or parts[idx] <= 0 or abs(parts[idx] - _CHAM_TE_SHORT) >= _CHAM_TE_DELTA:
            continue
        idx += 1

        decode_data, count, ok = _CHAM_STOP, 1, True
        while count < _CHAM_MAX_TETRADS:
            if idx >= n or parts[idx] >= 0:
                break
            low_abs = -parts[idx]
            if low_abs > _CHAM_TE_SHORT * 5:
                break
            idx += 1
            if idx >= n or parts[idx] <= 0:
                ok = False
                break
            high = parts[idx]
            idx += 1
            if abs(low_abs - _CHAM_TE_SHORT * 3) < _CHAM_TE_DELTA and abs(high - _CHAM_TE_SHORT) < _CHAM_TE_DELTA:
                tetrad = _CHAM_STOP
            elif abs(low_abs - _CHAM_TE_SHORT * 2) < _CHAM_TE_DELTA and abs(high - _CHAM_TE_SHORT * 2) < _CHAM_TE_DELTA:
                tetrad = _CHAM_BIT1
            elif abs(low_abs - _CHAM_TE_SHORT) < _CHAM_TE_DELTA and abs(high - _CHAM_TE_SHORT * 3) < _CHAM_TE_DELTA:
                tetrad = _CHAM_BIT0
            else:
                ok = False
                break
            decode_data = (decode_data << 4) | tetrad
            count += 1

        if not ok or count < _CHAM_MIN_BITS:
            continue
        parsed = _cham_check_mask_and_parse(decode_data, count)
        if parsed is None:
            continue
        key, bits = parsed
        return {"protocol": "Cham_Code", "key": key, "bit_len": bits, "te": _CHAM_TE_SHORT}
    return None


def encode_cham_code(key: int, bits: int, te: int = 1000) -> str | None:
    te = te or _CHAM_TE_SHORT
    data = _cham_bit_to_code(key, bits)
    if bits == 7:
        composite, n_tetrads = ((data >> 4) << 16) | ((data & 0xF) << 4) | _CHAM_CHECK7, 11
    elif bits == 8:
        composite, n_tetrads = ((data >> 12) << 16) | ((data & 0xFF) << 4) | _CHAM_CHECK8, 10
    elif bits == 9:
        composite, n_tetrads = (data << 4) | _CHAM_CHECK9, 11
    else:
        return None

    chips: list[tuple[int, int]] = []
    for i in range(n_tetrads - 1, -1, -1):
        tetrad = (composite >> (i * 4)) & 0xF
        pair = _CHAM_TETRAD_CHIPS.get(tetrad)
        if pair is None:
            return None
        chips.append(pair)

    guard_low, first_high = chips[0]
    parts: list[int] = [-(te * (36 + guard_low)), te * first_high]
    for low_units, high_units in chips[1:]:
        parts += [-(te * low_units), te * high_units]
    return " ".join(str(p) for p in parts)


# --------------------------------------------------------------------------- #
# Registry                                                                   #
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Protocol:
    name: str
    decode: Callable[[str], dict | None]
    encode: Callable[[int, int, int], str | None]


_REGISTRY: tuple[_Protocol, ...] = (
    _Protocol("Princeton", decode_princeton, _encode_princeton_entry),
    _Protocol("Holtek", decode_holtek, encode_holtek),
    _Protocol("GateTX", decode_gate_tx, encode_gate_tx),
    _Protocol("CAME", decode_came, encode_came),
    _Protocol("Nice FLO", decode_nice_flo, encode_nice_flo),
    _Protocol("Linear", decode_linear, encode_linear),
    _Protocol("Cham_Code", decode_cham_code, encode_cham_code),
)


def canonical_name(protocol: str) -> str:
    """Strip a live-decode display suffix (e.g. "Princeton (EV1527)") down
    to the canonical name used in .sub files and by encode()."""
    return protocol.split(" (")[0]


def decode(data: str) -> dict | None:
    """Try every registered protocol in turn; first match wins."""
    for proto in _REGISTRY:
        result = proto.decode(data)
        if result is not None:
            return result
    return None


def encode(protocol: str, key: int, bits: int, te: int | None) -> str | None:
    """Build one frame's durations for `protocol`, or None if it isn't a
    known, transmittable protocol/bit-count combination."""
    name = canonical_name(protocol)
    for proto in _REGISTRY:
        if proto.name == name:
            return proto.encode(key, bits, te or 0)
    return None


def try_decode(signal: dict) -> dict:
    """Best-effort protocol decode over a captured signal dict. If its
    timing data (signal["data"]) matches a known protocol, returns a new
    dict with protocol/key/bit_len/te replaced by the decode; otherwise
    returns the input unchanged (still RAW).

    hal.rf_receive() only ever returns raw timings — decoding is not a
    hardware primitive, so it never happens inside the HAL (see
    RealRfHAL.receive). Tools call this to get real protocol decoding.
    """
    decoded = decode(signal.get("data", ""))
    if decoded is None:
        return signal
    result = dict(signal)
    result.update(decoded)
    return result
