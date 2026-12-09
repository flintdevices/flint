import pytest

from tools.rf import protocols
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
    """This is how tools/rf/rf_scan.py and subghz.py get real protocol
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


# --- registry: decode() / encode() dispatch -------------------------------- #

def test_decode_tries_every_protocol_and_returns_the_first_match():
    data = protocols.encode_came(0xABCDE1, bits=24, te=320)
    result = protocols.decode(data)
    assert result is not None
    assert result["protocol"] == "CAME"
    assert result["key"] == 0xABCDE1


def test_decode_returns_none_when_nothing_matches():
    assert protocols.decode("1 -1 1 -1") is None


def test_encode_dispatches_by_canonical_protocol_name():
    data = protocols.encode("Princeton (EV1527)", 0xABCDE1, 24, 350)
    assert data == encode_princeton(0xABCDE1, te=350)


def test_encode_returns_none_for_an_unregistered_protocol():
    assert protocols.encode("KeeLoq", 1, 66, 0) is None


def test_canonical_name_strips_the_display_suffix():
    assert protocols.canonical_name("Princeton (EV1527)") == "Princeton"
    assert protocols.canonical_name("CAME") == "CAME"


# --- rolling-code registry (#244) -------------------------------------------
# A throwaway fake protocol validates the registry mechanics -- no real
# rolling-code protocol exists yet (that starts with Phase 1).

def _fake_rolling_decode(data: str) -> dict | None:
    if not data.startswith("FAKE-ROLLING:"):
        return None
    serial, counter = (int(x) for x in data.split(":")[1].split(","))
    return {
        "protocol": "FakeRolling", "preset": "ook", "key": 0, "bit_len": 64,
        "te": 400, "data": data, "manufacturer": "Unknown",
        "serial": serial, "counter": counter, "encrypted": True,
    }


def _fake_rolling_encode_with_key(key: bytes, counter: int, bits: int, te: int) -> "str | None":
    if bits != 64:
        return None
    return f"FAKE-ROLLING:{int.from_bytes(key, 'big')},{counter}"


@pytest.fixture
def fake_rolling_registry(monkeypatch):
    fake = protocols._RollingProtocol("FakeRolling", _fake_rolling_decode, _fake_rolling_encode_with_key)
    monkeypatch.setattr(protocols, "_ROLLING_REGISTRY", (fake,))
    return fake


def test_rolling_registry_has_chrysler_v0_registered():
    names = [rolling.name for rolling in protocols._ROLLING_REGISTRY]
    assert "Chrysler V0" in names


def test_decode_falls_through_to_the_rolling_registry(fake_rolling_registry):
    result = protocols.decode("FAKE-ROLLING:1234,5")
    assert result is not None
    assert result["protocol"] == "FakeRolling"
    assert result["serial"] == 1234
    assert result["counter"] == 5
    assert result["encrypted"] is True


def test_decode_still_tries_the_static_registry_first(fake_rolling_registry):
    data = protocols.encode_came(0xABCDE1, bits=24, te=320)
    result = protocols.decode(data)
    assert result["protocol"] == "CAME"


def test_encode_with_key_round_trips_through_decode(fake_rolling_registry):
    data = protocols.encode_with_key("FakeRolling", key=(42).to_bytes(4, "big"), counter=7, bits=64, te=400)
    assert data is not None
    decoded = protocols.decode(data)
    assert decoded["serial"] == 42
    assert decoded["counter"] == 7


def test_encode_with_key_returns_none_for_an_unregistered_protocol(fake_rolling_registry):
    assert protocols.encode_with_key("NotRegistered", key=b"\x00", counter=0, bits=64, te=0) is None


def test_encode_with_key_returns_none_when_the_protocol_has_no_encoder(monkeypatch):
    decode_only = protocols._RollingProtocol("DecodeOnlyRolling", _fake_rolling_decode, None)
    monkeypatch.setattr(protocols, "_ROLLING_REGISTRY", (decode_only,))
    assert protocols.encode_with_key("DecodeOnlyRolling", key=b"\x00", counter=0, bits=64, te=0) is None


def test_encode_with_key_strips_the_display_suffix(fake_rolling_registry):
    data = protocols.encode_with_key("FakeRolling (fake)", key=(1).to_bytes(4, "big"), counter=0, bits=64, te=400)
    assert data is not None


def test_try_decode_overlays_rolling_fields(fake_rolling_registry):
    signal = {"protocol": "RAW", "data": "FAKE-ROLLING:99,3", "key": 0, "bit_len": 1, "te": 1,
              "preset": "ook", "manufacturer": "Unknown", "freq_hz": 433920000}
    result = try_decode(signal)
    assert result["protocol"] == "FakeRolling"
    assert result["serial"] == 99
    assert result["counter"] == 3


# --- CAME ------------------------------------------------------------------- #

@pytest.mark.parametrize("bits", [12, 24])
def test_came_round_trips(bits):
    key = 0xABC if bits == 12 else 0xABCDE1
    data = protocols.encode_came(key, bits=bits, te=320)
    result = protocols.decode_came(data)
    assert result == {"protocol": "CAME", "key": key, "bit_len": bits, "te": 320}


def test_came_rejects_an_unsupported_bit_count():
    assert protocols.encode_came(1, bits=13, te=320) is None


def test_came_decode_skips_leading_garbage():
    noise = "100 -100 50 -50"
    data = noise + " " + protocols.encode_came(0x123456, bits=24, te=320)
    result = protocols.decode_came(data)
    assert result is not None and result["key"] == 0x123456


def test_came_decode_rejects_non_came_noise():
    assert protocols.decode_came("350 -1050 350 -1050 1050 -350") is None


# --- Nice FLO ---------------------------------------------------------------- #

@pytest.mark.parametrize("bits", [12, 18, 24])
def test_nice_flo_round_trips(bits):
    key = (1 << bits) - 1  # all-ones, exercises the full width
    data = protocols.encode_nice_flo(key, bits=bits, te=700)
    result = protocols.decode_nice_flo(data)
    assert result == {"protocol": "Nice FLO", "key": key, "bit_len": bits, "te": 700}


def test_nice_flo_rejects_bit_counts_outside_12_to_24():
    assert protocols.encode_nice_flo(1, bits=11, te=700) is None
    assert protocols.encode_nice_flo(1, bits=25, te=700) is None


# --- Holtek ------------------------------------------------------------------ #

_HOLTEK_KEY = 0x5A1B2C3D4E  # top nibble must read 0x5 (Holtek's header check)


def test_holtek_round_trips():
    data = protocols.encode_holtek(_HOLTEK_KEY, bits=40, te=430)
    result = protocols.decode_holtek(data)
    assert result == {"protocol": "Holtek", "key": _HOLTEK_KEY, "bit_len": 40, "te": 430}


def test_holtek_rejects_a_bad_header_nibble():
    data = protocols.encode_holtek(0x1234567890, bits=40, te=430)
    assert protocols.decode_holtek(data) is None


def test_holtek_rejects_other_bit_counts():
    assert protocols.encode_holtek(1, bits=24, te=430) is None


# --- GateTX ------------------------------------------------------------------ #

def test_gate_tx_round_trips():
    data = protocols.encode_gate_tx(0x123456, bits=24, te=350)
    result = protocols.decode_gate_tx(data)
    assert result == {"protocol": "GateTX", "key": 0x123456, "bit_len": 24, "te": 350}


def test_gate_tx_rejects_other_bit_counts():
    assert protocols.encode_gate_tx(1, bits=12, te=350) is None


# --- Linear ------------------------------------------------------------------- #

@pytest.mark.parametrize("key", [0x000, 0x3FF, 0x155, 0x2AA])
def test_linear_round_trips(key):
    """Linear's sync gap is the END of a frame (it doubles as the next repeat's
    header), so — like real hardware — a lone single frame with nothing before it
    has no header to decode from; two repeats back to back is what a real capture
    (and flint's own repeated Send) actually produces."""
    frame = protocols.encode_linear(key, bits=10, te=500)
    result = protocols.decode_linear(frame + " " + frame)
    assert result == {"protocol": "Linear", "key": key, "bit_len": 10, "te": 500}


def test_linear_rejects_other_bit_counts():
    assert protocols.encode_linear(1, bits=11, te=500) is None


# --- Cham_Code ---------------------------------------------------------------- #

@pytest.mark.parametrize("bits", [7, 9])
def test_cham_code_round_trips(bits):
    key = (1 << bits) - 1
    data = protocols.encode_cham_code(key, bits=bits, te=1000)
    result = protocols.decode_cham_code(data)
    assert result == {"protocol": "Cham_Code", "key": key, "bit_len": bits, "te": 1000}


def test_cham_code_8bit_drops_dip_6_like_real_hardware():
    """Flipper's own firmware comment calls this out directly ("DIP 6 no use"):
    the 8-bit variant's composite frame has no room for that bit, so it's
    always decoded back as 0 regardless of what was encoded."""
    data = protocols.encode_cham_code(0xFF, bits=8, te=1000)
    result = protocols.decode_cham_code(data)
    assert result == {"protocol": "Cham_Code", "key": 0xFF & ~0x04, "bit_len": 8, "te": 1000}


def test_cham_code_round_trips_zero_key():
    data = protocols.encode_cham_code(0, bits=9, te=1000)
    result = protocols.decode_cham_code(data)
    assert result == {"protocol": "Cham_Code", "key": 0, "bit_len": 9, "te": 1000}


def test_cham_code_rejects_other_bit_counts():
    assert protocols.encode_cham_code(1, bits=10, te=1000) is None


# --- Legrand (issue #235) ----------------------------------------------------- #

@pytest.mark.parametrize("key", [0x00000, 0x3FFFF, 0x2E37F, 0x155AA])
def test_legrand_round_trips(key):
    data = protocols.encode_legrand(key, bits=18, te=375)
    result = protocols.decode_legrand(data)
    assert result == {"protocol": "Legrand", "key": key, "bit_len": 18, "te": 375}


def test_legrand_rejects_other_bit_counts():
    assert protocols.encode_legrand(1, bits=24, te=375) is None


def test_legrand_decode_skips_leading_garbage():
    noise = "100 -100 50 -50"
    data = noise + " " + protocols.encode_legrand(0x2E37F, bits=18, te=375)
    result = protocols.decode_legrand(data)
    assert result is not None and result["key"] == 0x2E37F


def test_legrand_decode_rejects_non_legrand_noise():
    assert protocols.decode_legrand("350 -1050 350 -1050 1050 -350") is None


def test_legrand_decode_real_capture_from_a_flipper():
    """Durations lifted verbatim from Momentum firmware's own test fixture
    (applications/debug/unit_tests/resources/unit_tests/subghz/legrand_raw.sub,
    exercised by tests/subghz/subghz_test.c's subghz_decoder_legrand_test) — a
    window around the one real Legrand frame inside that capture, leading
    noise from unrelated signals kept in front of it on purpose. Confirms
    decode_legrand finds the frame mid-capture, not just in output encode_legrand
    itself produced. Expected key 0x2E37F matches that fixture's companion
    legrand.sub/legrand_2E37F.sub Key file."""
    real_capture = (
        "65 -364 65 -496 65 -200 297 -66 1725 -12958 63 -68 65 -164 67 -132 "
        "63 -200 131 -166 165 -696 131 -166 67 -200 65 -168 1061 -12848 199 "
        "-166 2039 -1660 201 -5822 1017 -1126 299 -414 1015 -388 1061 -380 "
        "1055 -1086 327 -1118 339 -1084 351 -360 1051 -376 1083 -1070 343 "
        "-346 1105 -350 1069 -354 1087 -346 1063 -362 1075 -372 1067 -334 "
        "1097 -5694 1083 -1074 351 -378 1057 -332 1101 -370"
    )
    result = protocols.decode_legrand(real_capture)
    assert result is not None
    assert result["key"] == 0x2E37F
    assert result["bit_len"] == 18


# --- Dooya (issue #235) ------------------------------------------------------- #

@pytest.mark.parametrize("key", [0x0000000000, 0xFFFFFFFFFF, 0xE1DC030511, 0xE1DC030555])
def test_dooya_round_trips(key):
    data = protocols.encode_dooya(key, bits=40, te=366)
    result = protocols.decode_dooya(data)
    assert result == {"protocol": "Dooya", "key": key, "bit_len": 40, "te": 366}


def test_dooya_rejects_other_bit_counts():
    assert protocols.encode_dooya(1, bits=24, te=366) is None


def test_dooya_decode_skips_leading_garbage():
    noise = "100 -100 50 -50"
    data = noise + " " + protocols.encode_dooya(0xE1DC030511, bits=40, te=366)
    result = protocols.decode_dooya(data)
    assert result is not None and result["key"] == 0xE1DC030511


def test_dooya_decode_rejects_non_dooya_noise():
    assert protocols.decode_dooya("350 -1050 350 -1050 1050 -350") is None


# --- Clemsa (issue #235) ------------------------------------------------------ #

@pytest.mark.parametrize("key", [0x00000, 0x3FFFF, 0x2AAAA, 0x15555])
def test_clemsa_round_trips(key):
    data = protocols.encode_clemsa(key, bits=18, te=385)
    result = protocols.decode_clemsa(data)
    assert result == {"protocol": "Clemsa", "key": key, "bit_len": 18, "te": 385}


def test_clemsa_rejects_other_bit_counts():
    assert protocols.encode_clemsa(1, bits=24, te=385) is None


def test_clemsa_decode_rejects_non_clemsa_noise():
    assert protocols.decode_clemsa("350 -1050 350 -1050 1050 -350") is None


# --- SMC5326 (issue #235) ----------------------------------------------------- #

@pytest.mark.parametrize("key", [0x0000000, 0x1FFFFFF, 0x1234567])
def test_smc5326_round_trips(key):
    data = protocols.encode_smc5326(key, bits=25, te=300)
    result = protocols.decode_smc5326(data)
    assert result == {"protocol": "SMC5326", "key": key, "bit_len": 25, "te": 300}


def test_smc5326_rejects_other_bit_counts():
    assert protocols.encode_smc5326(1, bits=24, te=300) is None


def test_smc5326_decode_rejects_non_smc5326_noise():
    assert protocols.decode_smc5326("350 -1050 350 -1050 1050 -350") is None


# --- Hormann HSM (issue #235) ------------------------------------------------- #
# Top 8 bits and bottom 2 bits are a fixed pattern in every real HSM frame
# (Momentum's own decoder uses it to validate a genuine frame boundary).

_HORMANN_KEY = (0xFF << 36) | (0x123456789 << 2) | 0b11


def test_hormann_round_trips():
    data = protocols.encode_hormann(_HORMANN_KEY, bits=44, te=500)
    result = protocols.decode_hormann(data)
    assert result == {"protocol": "Hormann HSM", "key": _HORMANN_KEY, "bit_len": 44, "te": 500}


def test_hormann_rejects_a_key_missing_the_fixed_pattern():
    data = protocols.encode_hormann(0x1234567890A, bits=44, te=500)
    assert protocols.decode_hormann(data) is None


def test_hormann_rejects_other_bit_counts():
    assert protocols.encode_hormann(1, bits=24, te=500) is None


# --- Intertechno_V3 (issue #235, 32-bit on/off variant) ----------------------- #

@pytest.mark.parametrize("key", [0x00000000, 0xFFFFFFFF, 0x3F86C59F])
def test_intertechno_v3_round_trips(key):
    data = protocols.encode_intertechno_v3(key, bits=32, te=275)
    result = protocols.decode_intertechno_v3(data)
    assert result == {"protocol": "Intertechno_V3", "key": key, "bit_len": 32, "te": 275}


def test_intertechno_v3_rejects_other_bit_counts():
    assert protocols.encode_intertechno_v3(1, bits=36, te=275) is None


def test_intertechno_v3_decode_rejects_non_intertechno_noise():
    assert protocols.decode_intertechno_v3("350 -1050 350 -1050 1050 -350") is None
