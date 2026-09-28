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
from typing import Any

ISM_FREQUENCIES_MHZ: tuple[float, ...] = (
    300.000, 302.757, 303.875, 303.900, 304.250, 307.000, 307.500, 307.800,
    309.000, 310.000, 312.000, 312.100, 312.200, 313.000, 313.850, 314.000,
    314.350, 314.980, 315.000, 318.000, 330.000, 345.000, 348.000, 350.000,
    387.000, 390.000, 418.000, 430.000, 430.500, 431.000, 431.500, 433.075,
    433.220, 433.420, 433.657, 433.889, 433.920, 434.075, 434.177, 434.190,
    434.390, 434.420, 434.620, 434.775, 438.900, 440.175,
)

# Default probe frequency (433.92 MHz — most common SubGHz band).
DEFAULT_FREQ_MHZ = 433.92

# Short per-frequency dwell so a full sweep of the table stays within a few
# seconds — a quick RSSI probe per point, not a long wait (see rf_scan_freq's
# docstring in flint/hal/base.py: it checks one frequency, not a band).
SWEEP_PER_FREQ_TIMEOUT_S = 0.15


def find_active_frequency(
    hal: Any,
    last_freq_mhz: float,
    stop: threading.Event,
    per_freq_timeout_s: float = SWEEP_PER_FREQ_TIMEOUT_S,
) -> float | None:
    """Sweep the curated ISM table for an active frequency, trying
    last_freq_mhz first (fast re-lock). Shared by tools/rf/rf_scan.py
    (find-and-capture) and tools/rf/subghz_wardriving.py (opportunistic
    capture-while-moving) — both need the same "is anything on the air
    right now" search over hal.rf_scan_freq().
    """
    candidates = [last_freq_mhz]
    candidates += [f for f in ISM_FREQUENCIES_MHZ if f != last_freq_mhz]

    for freq in candidates:
        if stop.is_set():
            return None
        found = hal.rf_scan_freq(freq, timeout_s=per_freq_timeout_s)
        if found is not None:
            return found
    return None
