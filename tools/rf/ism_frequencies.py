"""Curated SubGHz ISM frequency table shared by the RF tools.

Ported from Bruce's subghz_frequency_list (src/modules/rf/rf_utils.cpp),
covering the 300-348 and 387-464 MHz sub-bands. Real-world SubGHz remotes
cluster on these known points rather than a continuum — e.g. a remote at
434.075 MHz sits ~150 kHz from 433.92 MHz, outside the CC1101's receive
filter bandwidth at that setting, so probing 433.92 alone misses it.

Shared by tools/rf/rf_scan.py (find-and-capture) and tools/rf/rf_spectrum.py
(live RSSI-across-band view) — both need the same discrete sweep grid.
"""
from __future__ import annotations
import threading
from typing import Any, Callable

from flint.core.i18n import N_, tr

ISM_FREQUENCIES_MHZ: tuple[float, ...] = (
    300.000, 302.757, 303.875, 303.900, 304.250, 307.000, 307.500, 307.800,
    309.000, 310.000, 312.000, 312.100, 312.200, 313.000, 313.850, 314.000,
    314.350, 314.980, 315.000, 318.000, 330.000, 345.000, 348.000, 350.000,
    387.000, 390.000, 418.000, 430.000, 430.500, 431.000, 431.500, 433.075,
    433.220, 433.420, 433.657, 433.889, 433.920, 434.075, 434.177, 434.190,
    434.390, 434.420, 434.620, 434.775, 438.900, 440.175,
)

# Second curated sweep grid: the CC1101's upper two physical bands
# (779-899 and 900-928 MHz — see flint/hal/real/rf.py's _BANDS), for
# RF Spectrum's band-switch. Same density/spacing approach as the table
# above: real-world 868/915 MHz remotes and sensors cluster on a handful
# of known points rather than a continuum.
ISM_FREQUENCIES_HIGH_MHZ: tuple[float, ...] = (
    779.000, 783.000, 787.000, 791.000, 795.000, 799.000, 803.000, 807.000,
    811.000, 815.000, 819.000, 823.000, 827.000, 831.000, 835.000, 839.000,
    843.000, 847.000, 851.000, 855.000, 859.000, 863.000, 865.000, 866.000,
    867.000, 868.000, 868.300, 868.350, 868.500, 869.000, 873.000, 877.000,
    881.000, 885.000, 889.000, 893.000, 897.000, 902.000, 906.000, 908.000,
    910.000, 912.000, 914.000, 914.500, 915.000, 915.500, 916.000, 918.000,
    920.000, 922.000, 924.000, 926.000, 928.000,
)

# Default probe frequency (433.92 MHz — most common SubGHz band).
DEFAULT_FREQ_MHZ = 433.92

# One-tap band presets (UP/DOWN in RF Listen): the bands most remotes live on.
BAND_PRESETS_MHZ: tuple[float, ...] = (315.0, 433.92, 868.35, 915.0)

# (low, high, plain-language description) — what a beginner would recognise.
_BAND_NOTES: tuple[tuple[float, float, str], ...] = (
    (300.0, 348.0, N_("Car keys & garage")),
    (387.0, 464.0, N_("Remotes & sensors")),
    (779.0, 899.0, N_("Smart home, alarms")),
    (900.0, 928.0, N_("Meters & sensors")),
)


def describe_frequency(mhz: float) -> str:
    """Plain-language hint for what usually transmits on `mhz` — shown next to
    the number so a first-time user knows why 433.92 is the one to try."""
    for lo, hi, note in _BAND_NOTES:
        if lo <= mhz <= hi:
            return tr(note)
    return tr("Custom frequency")


def next_preset(current_mhz: float, direction: int) -> float:
    """Jump to the next/previous band preset from `current_mhz` (wraps)."""
    ordered = sorted(BAND_PRESETS_MHZ)
    if direction > 0:
        for p in ordered:
            if p > current_mhz + 1e-6:
                return p
        return ordered[0]
    for p in reversed(ordered):
        if p < current_mhz - 1e-6:
            return p
    return ordered[-1]


# Short per-frequency dwell so a full sweep of the table stays within a few
# seconds — a quick RSSI probe per point, not a long wait (see rf_scan_freq's
# docstring in flint/hal/base.py: it checks one frequency, not a band).
SWEEP_PER_FREQ_TIMEOUT_S = 0.15


def find_active_frequency(
    hal: Any,
    last_freq_mhz: float,
    stop: threading.Event,
    per_freq_timeout_s: float = SWEEP_PER_FREQ_TIMEOUT_S,
    on_probe: "Callable[[float, int, int], None] | None" = None,
) -> float | None:
    """Sweep the curated ISM table for an active frequency, trying
    last_freq_mhz first (fast re-lock). Shared by tools/rf/rf_scan.py
    (find-and-capture) and tools/rf/subghz_wardriving.py (opportunistic
    capture-while-moving) — both need the same "is anything on the air
    right now" search over hal.rf_scan_freq().
    """
    candidates = [last_freq_mhz]
    candidates += [f for f in ISM_FREQUENCIES_MHZ if f != last_freq_mhz]

    for i, freq in enumerate(candidates):
        if stop.is_set():
            return None
        if on_probe is not None:
            on_probe(freq, i, len(candidates))  # lets a screen draw sweep progress
        found = hal.rf_scan_freq(freq, timeout_s=per_freq_timeout_s)
        if found is not None:
            return found
    return None
