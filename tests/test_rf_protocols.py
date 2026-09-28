from tools.rf.protocols import decode_princeton, encode_princeton, try_decode


def test_encode_then_decode_round_trips_the_key():
    data = encode_princeton(0xA1B2C3, te=350)
    result = decode_princeton(data)
    assert result is not None
    assert result["protocol"] == "Princeton (EV1527)"
    assert result["key"] == 0xA1B2C3
    assert result["bit_len"] == 24
    assert result["te"] == 350


def test_encode_then_decode_round_trips_zero_key():
    data = encode_princeton(0x000000, te=598)
    result = decode_princeton(data)
    assert result is not None
    assert result["key"] == 0x000000
    assert result["te"] == 598


def test_encode_then_decode_round_trips_all_ones():
    data = encode_princeton(0xFFFFFF, te=270)
    result = decode_princeton(data)
    assert result is not None
    assert result["key"] == 0xFFFFFF


def test_decode_skips_leading_garbage_before_sync():
    noise = "100 -100 200 -200"
    data = noise + " " + encode_princeton(0x005628A2, te=598)
    result = decode_princeton(data)
    assert result is not None
    assert result["key"] == 0x005628A2


def test_decode_returns_none_for_non_princeton_raw_noise():
    raw = "350 -1050 350 -1050 1050 -350 350 -1050 1050 -350 1050 -350"
    assert decode_princeton(raw) is None


def test_decode_returns_none_for_too_short_data():
    assert decode_princeton("350 -10850") is None


def test_decode_returns_none_for_empty_data():
    assert decode_princeton("") is None


def test_try_decode_overlays_decoded_fields_onto_raw_signal():
    """This is how tools/rf/rf_scan.py and rf_listen.py get real protocol
    decoding on hardware: hal.rf_receive() only ever returns RAW timings
    (decoding isn't a hardware primitive — see RealRfHAL.receive), the tool
    layer runs try_decode() over the result."""
    raw_signal = {
        "freq_hz": 434075000,
        "protocol": "RAW",
        "preset": "FuriHalSubGhzPresetOok270Async",
        "key": 0,
        "bit_len": 100,
        "te": 270,
        "data": encode_princeton(0x005628A2, te=598),
        "manufacturer": "Unknown",
    }
    result = try_decode(raw_signal)
    assert result["protocol"] == "Princeton (EV1527)"
    assert result["key"] == 0x005628A2
    assert result["bit_len"] == 24
    assert result["te"] == 598
    assert result["freq_hz"] == 434075000  # untouched fields survive


def test_try_decode_returns_input_unchanged_when_no_match():
    raw_signal = {
        "freq_hz": 433920000, "protocol": "RAW", "preset": "0",
        "key": 0, "bit_len": 12, "te": 270,
        "data": "350 -1050 350 -1050 1050 -350 350 -1050 1050 -350 1050 -350",
        "manufacturer": "Unknown",
    }
    result = try_decode(raw_signal)
    assert result == raw_signal
