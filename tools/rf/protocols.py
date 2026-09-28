"""SubGHz fixed-code protocol encode/decode — pure signal-timing logic, no
hardware involved (see tools/CLAUDE.md layer isolation: this is tool-layer
domain logic shared across the RF tools, not a HAL primitive).

MVP scope: Princeton (a.k.a. PT2262/EV1527), 24-bit fixed code — the
protocol family in the bug report that motivated this module (issue #117).
KeeLoq, Nice Flor-S, CAME etc. are natural follow-ups, ported from Flipper's
lib/subghz/protocols/*.c, not required for this first landing.

Timing model (matches RcSwitch protocol #1 / Flipper's Princeton decoder):
a sync pulse (1 unit high, 31 units low) followed by 24 bit-pairs, each
either a "0" (1 unit high, 3 units low) or a "1" (3 units high, 1 unit low).
"Unit" (te) varies per remote (materially: Bruce/RcSwitch defaults commonly
sit at ~350us, the Flipper capture that prompted this had Te=598us) so it is
detected from the sync pulse itself rather than assumed fixed.
"""
from __future__ import annotations

_BIT_LEN = 24
_SYNC_LOW_UNITS = 31
_SYNC_RATIO_MIN = 20.0  # generous tolerance around the nominal 31x sync gap
_SYNC_RATIO_MAX = 42.0


def decode_princeton(data: str) -> dict | None:
    """Decode a space-separated signed-microsecond timing string (flint's
    signal["data"] format — positive=high, negative=low) as a Princeton/
    EV1527 24-bit fixed code. Returns None if no valid sync+24-bit pattern
    is found anywhere in the string (so a capture with leading noise or a
    partial repeat before the real sync still decodes).
    """
    if not data:
        return None
    try:
        parts = [int(x) for x in data.split()]
    except ValueError:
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


def try_decode(signal: dict) -> dict:
    """Best-effort protocol decode over a captured signal dict. If its
    timing data (signal["data"]) matches a known fixed-code protocol,
    returns a new dict with protocol/key/bit_len/te replaced by the decode;
    otherwise returns the input unchanged (still RAW).

    hal.rf_receive() only ever returns raw timings — decoding is not a
    hardware primitive, so it never happens inside the HAL (see
    RealRfHAL.receive). Tools call this to get real protocol decoding.
    """
    decoded = decode_princeton(signal.get("data", ""))
    if decoded is None:
        return signal
    result = dict(signal)
    result.update(decoded)
    return result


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
