"""Protocol timing reference table (issue #279, ProtoPirate port).

Ported from ProtoPirate's protocols/protocol_timings.{c,h}
(``protopirate_get_protocol_timing``) -- one entry per protocol in the
origin firmware, not just the ones flint has ported so far, so the
table stays useful as later phases land. Two names differ from flint's
own registry (``tools/rf/protocols.py``) and are bridged below rather
than silently failing to match: "VW" here is "VAG" in flint, and
"Star Line" (with a space) is "StarLine".
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProtocolTiming:
    name: str
    te_short: int
    te_long: int
    te_delta: int
    min_count_bit: int


_TIMINGS: tuple[ProtocolTiming, ...] = (
    ProtocolTiming("Honda Static", 63, 700, 120, 64),
    ProtocolTiming("Honda V1", 1000, 2000, 400, 64),
    ProtocolTiming("Kia V0", 250, 500, 100, 61),
    ProtocolTiming("Kia V1", 800, 1600, 200, 56),
    ProtocolTiming("Kia V2", 500, 1000, 150, 51),
    ProtocolTiming("Kia V3/V4", 400, 800, 150, 64),
    ProtocolTiming("Kia V5", 400, 800, 150, 64),
    ProtocolTiming("Kia V6", 200, 400, 100, 144),
    ProtocolTiming("Kia V7", 250, 500, 100, 64),
    ProtocolTiming("Ford V0", 250, 500, 100, 64),
    ProtocolTiming("Chrysler V0", 300, 3700, 400, 80),
    ProtocolTiming("Ford V1", 65, 130, 39, 136),
    ProtocolTiming("Ford V2", 200, 400, 260, 104),
    ProtocolTiming("Ford V3", 240, 480, 60, 104),
    ProtocolTiming("Fiat V0", 200, 400, 100, 64),
    ProtocolTiming("Fiat V1", 250, 500, 100, 102),
    ProtocolTiming("Fiat V2", 210, 420, 100, 112),
    ProtocolTiming("Renault V0", 125, 250, 60, 82),
    ProtocolTiming("Renault V1", 125, 250, 50, 88),
    ProtocolTiming("Mazda V0", 250, 500, 100, 64),
    ProtocolTiming("Honda V2", 250, 500, 100, 81),
    ProtocolTiming("Subaru", 800, 1600, 200, 64),
    ProtocolTiming("VW", 500, 1000, 120, 80),
    ProtocolTiming("Scher-Khan", 750, 1100, 180, 35),
    ProtocolTiming("Star Line", 250, 500, 120, 64),
    ProtocolTiming("PSA", 250, 500, 100, 128),
)

# protopirate_get_protocol_timing's own alias table, transliterated: an
# ORIGIN-side alternate protocol name -> the table entry's canonical name.
_ORIGIN_ALIASES: tuple[tuple[str, str], ...] = (
    ("Honda V0", "Kia V0"),
    ("Land Rover V0", "Honda V2"),
    ("Mitsu", "Kia V0"),
    ("Mitsubishi V0", "Kia V0"),
    ("Suzuki", "Kia V0"),
    ("V3", "Kia V3/V4"),
    ("V4", "Kia V3/V4"),
)

# flint-registry-side aliases (not in the origin table at all): flint's own
# protocol name -> the table entry it should resolve to. Exact match only
# (not substring), checked before the origin's own substring-based lookup,
# since "VAG" has no substring relationship with "VW" and "StarLine" none
# with "Star Line".
_FLINT_ALIASES: dict[str, str] = {
    "VAG": "VW",
    "StarLine": "Star Line",
}


def get_protocol_timing(protocol_name: str) -> ProtocolTiming | None:
    """protopirate_get_protocol_timing, transliterated (plus the
    flint-registry alias bridge above). Tries, in order: an exact or
    substring match against the table (`_TIMINGS`); the flint-registry
    alias bridge; then the origin's own alias table (substring of
    `protocol_name`, then substring of the alias's canonical name against
    the table)."""
    if not protocol_name:
        return None

    for timing in _TIMINGS:
        if protocol_name == timing.name or timing.name in protocol_name:
            return timing

    if protocol_name in _FLINT_ALIASES:
        canonical = _FLINT_ALIASES[protocol_name]
        for timing in _TIMINGS:
            if canonical in timing.name:
                return timing

    for alias, canonical in _ORIGIN_ALIASES:
        if alias not in protocol_name:
            continue
        for timing in _TIMINGS:
            if canonical in timing.name:
                return timing

    return None


_EXACT_DELTA_US = 15  # protopirate_timing_tuner_plugin.c's own hardcoded threshold


def analyze_timing(durations: list[int], timing: ProtocolTiming | None) -> dict:
    """calculate_timing_stats + the derived diff/ok/exact fields
    get_result_line computes inline, transliterated together into one
    dict (protopirate_timing_tuner_plugin.c). `durations` are signed
    microsecond pulses (positive = carrier on), the same shape as a HAL
    signal's ``data`` string split into ints -- one capture, not a
    continuously-fed ring buffer (see the module docstring in
    timing_tuner.py for why)."""
    if timing is not None:
        threshold = (timing.te_short + timing.te_long) // 2
        min_valid = max(100, timing.te_short - 2 * timing.te_delta)
        max_valid = timing.te_long + 2 * timing.te_delta
    else:
        threshold, min_valid, max_valid = 400, 100, 1200

    short_sum = short_count = 0
    long_sum = long_count = 0
    min_short = max_short = 0
    min_long = max_long = 0
    short_seen = long_seen = False

    for d in durations:
        mag = abs(d)
        if mag < min_valid or mag > max_valid:
            continue
        if mag < threshold:
            short_sum += mag
            short_count += 1
            min_short = mag if not short_seen else min(min_short, mag)
            max_short = mag if not short_seen else max(max_short, mag)
            short_seen = True
        else:
            long_sum += mag
            long_count += 1
            min_long = mag if not long_seen else min(min_long, mag)
            max_long = mag if not long_seen else max(max_long, mag)
            long_seen = True

    avg_short = short_sum // short_count if short_count else 0
    avg_long = long_sum // long_count if long_count else 0
    if not short_seen:
        min_short = max_short = 0
    if not long_seen:
        min_long = max_long = 0

    stats = {
        "short_count": short_count, "long_count": long_count,
        "avg_short": avg_short, "min_short": min_short, "max_short": max_short,
        "avg_long": avg_long, "min_long": min_long, "max_long": max_long,
        "short_jitter": max_short - min_short, "long_jitter": max_long - min_long,
    }
    if timing is None:
        return stats

    short_diff = avg_short - timing.te_short
    long_diff = avg_long - timing.te_long
    stats.update({
        "short_diff": short_diff, "long_diff": long_diff,
        "short_ok": short_count > 0 and abs(short_diff) <= timing.te_delta,
        "long_ok": long_count > 0 and abs(long_diff) <= timing.te_delta,
        "short_exact": abs(short_diff) <= _EXACT_DELTA_US,
        "long_exact": abs(long_diff) <= _EXACT_DELTA_US,
    })
    return stats
