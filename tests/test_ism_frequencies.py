import os
os.environ["FLINT_MOCK_HAL"] = "1"

from tools.rf.ism_frequencies import (
    ISM_FREQUENCIES_MHZ,
    ISM_FREQUENCIES_HIGH_MHZ,
)


def test_high_band_table_is_sorted_and_nonempty():
    assert len(ISM_FREQUENCIES_HIGH_MHZ) > 0
    assert list(ISM_FREQUENCIES_HIGH_MHZ) == sorted(ISM_FREQUENCIES_HIGH_MHZ)


def test_high_band_table_stays_within_cc1101_upper_bands():
    # flint/hal/real/rf.py's _BANDS: (779, 899, ...) and (900, 928, ...) —
    # the two upper physical bands the CC1101 HAL already tunes correctly.
    for f in ISM_FREQUENCIES_HIGH_MHZ:
        assert 779.0 <= f <= 928.0


def test_high_band_table_includes_868_and_915_presets():
    # BAND_PRESETS_MHZ already names these as the common high-band remotes;
    # the sweep table must actually sample at or very near them.
    assert any(abs(f - 868.35) < 0.5 for f in ISM_FREQUENCIES_HIGH_MHZ)
    assert any(abs(f - 915.0) < 0.5 for f in ISM_FREQUENCIES_HIGH_MHZ)


def test_low_band_table_is_unchanged():
    # Regression guard: rf_scan.py and subghz_wardriving.py depend on this
    # exact name/content for the low band only — this change must not
    # touch it.
    assert ISM_FREQUENCIES_MHZ[0] == 300.000
    assert ISM_FREQUENCIES_MHZ[-1] == 440.175
    assert len(ISM_FREQUENCIES_MHZ) == 46
