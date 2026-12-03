"""Fixtures from real Flipper .sub files (issue #216's round-trip requirement).

The Key: values below are copied verbatim from Momentum firmware's own unit test
fixtures (applications/debug/unit_tests/resources/unit_tests/subghz/*.sub,
exercised by tests/subghz/subghz_test.c's subghz_encoder_test) — real remote
codes the firmware authors use to prove their own encoder/decoder round-trips,
not values flint invented. Each one here is parsed as a flint .sub Key file,
run through _subsend.signal_for() (what Saved's "Send" action actually builds),
and the resulting transmission is decoded back through the registry — proving
the same key a real Flipper would carry survives flint's own encode+decode.
"""
from tools.rf import _subsend, protocols
from tools.rf._subfile import parse

# Protocol, Bit, Key (as they appear in the real .sub file), expected decoded key.
_FIXTURES = [
    ("Princeton", 24, "00 00 00 00 00 95 D5 D4", 0x95D5D4),
    ("CAME", 24, "00 00 00 00 00 6A B2 34", 0x6AB234),
    ("Nice FLO", 24, "00 00 00 00 00 02 FE C4", 0x02FEC4),
    ("Linear", 10, "00 00 00 00 00 00 01 E4", 0x01E4),
    ("Holtek", 40, "00 00 00 50 00 00 AA BA", 0x500000AABA),
    ("GateTX", 24, "00 00 00 00 00 02 8F F3", 0x028FF3),
    ("Legrand", 18, "00 00 00 00 00 02 E3 7F", 0x02E37F),
    ("Dooya", 40, "00 00 00 E1 DC 03 05 11", 0xE1DC030511),
    ("Clemsa", 18, "00 00 00 00 00 02 FC AA", 0x02FCAA & 0x3FFFF),
    ("Intertechno_V3", 32, "00 00 00 00 3F 86 C5 9F", 0x3F86C59F),
]


def _key_file(protocol: str, bits: int, key_hex: str) -> str:
    return (
        "Filetype: Flipper SubGhz Key File\n"
        "Version: 1\n"
        "Frequency: 433920000\n"
        "Preset: FuriHalSubGhzPresetOok650Async\n"
        f"Protocol: {protocol}\n"
        f"Bit: {bits}\n"
        f"Key: {key_hex}\n"
    )


def test_real_flipper_key_files_round_trip_through_send_and_decode():
    for protocol, bits, key_hex, expected_key in _FIXTURES:
        sub = parse(_key_file(protocol, bits, key_hex))
        assert (sub.protocol, sub.bits, sub.key) == (protocol, bits, expected_key)

        signal, reason = _subsend.signal_for(sub)
        assert reason is None, f"{protocol}: {reason}"

        decoded = protocols.decode(signal["data"])
        assert decoded is not None, f"{protocol}: did not decode its own transmission"
        assert protocols.canonical_name(decoded["protocol"]) == protocol
        assert decoded["key"] == expected_key, f"{protocol}: key changed across the round trip"
