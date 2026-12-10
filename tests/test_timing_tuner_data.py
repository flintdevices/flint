"""Timing Tuner data/analysis tests (issue #279, ProtoPirate port)."""
from tools.rf.timing_tuner_data import ProtocolTiming, analyze_timing, get_protocol_timing


def test_lookup_exact_match():
    t = get_protocol_timing("Fiat V0")
    assert t is not None
    assert t.name == "Fiat V0"
    assert (t.te_short, t.te_long, t.te_delta, t.min_count_bit) == (200, 400, 100, 64)


def test_lookup_substring_match():
    # protopirate_get_protocol_timing also matches when the table name is a
    # substring of the (possibly suffixed) decoded protocol name.
    t = get_protocol_timing("Fiat V0 (live)")
    assert t is not None and t.name == "Fiat V0"


def test_lookup_flint_registry_alias_vag():
    t = get_protocol_timing("VAG")
    assert t is not None and t.name == "VW"


def test_lookup_flint_registry_alias_starline():
    t = get_protocol_timing("StarLine")
    assert t is not None and t.name == "Star Line"


def test_lookup_origin_alias_honda_v0():
    t = get_protocol_timing("Honda V0")
    assert t is not None and t.name == "Kia V0"


def test_lookup_origin_alias_kia_v3_v4():
    t3 = get_protocol_timing("Kia V3")
    t4 = get_protocol_timing("Kia V4")
    assert t3 is not None and t3.name == "Kia V3/V4"
    assert t4 is not None and t4.name == "Kia V3/V4"


def test_lookup_unknown_protocol_returns_none():
    assert get_protocol_timing("Totally Unknown Protocol") is None
    assert get_protocol_timing("") is None
    assert get_protocol_timing(None) is None


def test_analyze_timing_without_a_protocol_uses_defaults():
    # threshold=400, valid range 100-1200 (calculate_timing_stats's "no
    # protocol ref" branch)
    durations = [200, -200, 800, -800] * 10
    stats = analyze_timing(durations, None)
    assert stats["short_count"] == 20
    assert stats["long_count"] == 20
    assert stats["avg_short"] == 200
    assert stats["avg_long"] == 800
    assert "short_diff" not in stats  # no diff/ok/exact without a protocol


def test_analyze_timing_with_a_matched_protocol():
    timing = ProtocolTiming("Fiat V0", 200, 400, 100, 64)
    durations = [205, -395, 195, -405] * 10
    stats = analyze_timing(durations, timing)
    assert stats["short_count"] == 20
    assert stats["long_count"] == 20
    assert stats["short_diff"] == 0
    assert stats["long_diff"] == 0
    assert stats["short_ok"] is True and stats["long_ok"] is True
    assert stats["short_exact"] is True and stats["long_exact"] is True


def test_analyze_timing_flags_mismatched_short_pulses():
    timing = ProtocolTiming("Fiat V0", 200, 400, 100, 64)
    durations = [400, -400] * 10  # both pulses land in the "long" bucket
    stats = analyze_timing(durations, timing)
    assert stats["short_count"] == 0
    assert stats["long_count"] == 20
    assert stats["short_ok"] is False  # no samples at all -> not ok
    assert stats["avg_short"] == 0 and stats["min_short"] == 0 and stats["max_short"] == 0


def test_analyze_timing_drops_out_of_range_durations():
    timing = ProtocolTiming("Fiat V0", 200, 400, 100, 64)
    # a huge inter-frame gap must not pollute either bucket
    durations = [200, -25000, 400, -200]
    stats = analyze_timing(durations, timing)
    assert stats["short_count"] == 2
    assert stats["long_count"] == 1


def test_analyze_timing_reports_jitter():
    timing = ProtocolTiming("Fiat V0", 200, 400, 100, 64)
    durations = [180, -200, 440, -560]  # threshold = (200+400)//2 = 300
    stats = analyze_timing(durations, timing)
    assert stats["short_jitter"] == 20   # max(180,200) - min(180,200)
    assert stats["long_jitter"] == 120   # max(440,560) - min(440,560)
