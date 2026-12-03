"""Shared timing-parse helpers used by more than one protocol module."""
from __future__ import annotations

from typing import Callable, Iterable


def _parse(data: str) -> list[int] | None:
    """Space-separated signed-microsecond durations, or None if malformed."""
    if not data:
        return None
    try:
        return [int(x) for x in data.split()]
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# "CAME family" shape: a LOW header, a single HIGH start bit, then           #
# data_count_bit bit-pairs of (LOW, HIGH) where a "0" is (short, long) and a  #
# "1" is (long, short). Shared by CAME, Nice FLO, Holtek and GateTX — they    #
# differ only in te_short/te_long/te_delta, header/start-bit length, the     #
# end-of-frame gap threshold and the valid bit counts.                       #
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
