"""Flipper .sub parse/write — RAW and Key files, round trips, errors."""
import pytest

from tools.rf._subfile import (
    DEFAULT_PRESET, KEY_FILETYPE, RAW_FILETYPE, RAW_VALUES_PER_LINE, SubFile, SubFileError,
    dumps, from_signal, load, parse, save,
)

RAW_TEXT = """Filetype: Flipper SubGhz RAW File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetOok650Async
Protocol: RAW
RAW_Data: 350 -1050 350 -1050
RAW_Data: 1050 -350
"""

KEY_TEXT = """Filetype: Flipper SubGhz Key File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetOok650Async
Protocol: Princeton
Bit: 24
Key: 00 00 00 00 00 95 D5 D4
TE: 400
Latitute: 38.7223
Longitude: -9.1393
"""

CUSTOM_TEXT = """Filetype: Flipper SubGhz RAW File
Version: 1
Frequency: 433920000
Preset: FuriHalSubGhzPresetCustom
Custom_preset_module: CC1101
Custom_preset_data: 02 0D 03 07
Protocol: RAW
RAW_Data: 100 -200
"""


def test_parse_raw_joins_every_raw_data_line():
    sub = parse(RAW_TEXT)
    assert sub.is_raw
    assert sub.frequency == 433_920_000
    assert sub.preset == DEFAULT_PRESET
    assert sub.raw == [350, -1050, 350, -1050, 1050, -350]


def test_parse_key_file():
    sub = parse(KEY_TEXT)
    assert not sub.is_raw
    assert sub.protocol == "Princeton"
    assert (sub.bits, sub.key, sub.te) == (24, 0x95D5D4, 400)


def test_unknown_fields_survive_a_round_trip():
    sub = parse(KEY_TEXT)
    assert ("Latitute", "38.7223") in sub.extra
    again = parse(dumps(sub))
    assert again.extra == sub.extra
    assert (again.key, again.bits, again.te) == (sub.key, sub.bits, sub.te)


def test_custom_preset_fields_stay_right_after_preset():
    text = dumps(parse(CUSTOM_TEXT))
    lines = text.splitlines()
    i = lines.index("Preset: FuriHalSubGhzPresetCustom")
    assert lines[i + 1].startswith("Custom_preset_module:")
    assert lines[i + 2].startswith("Custom_preset_data:")


def test_dumps_raw_splits_long_recordings_into_lines():
    sub = SubFile(frequency=433_920_000, raw=[100, -100] * RAW_VALUES_PER_LINE)
    text = dumps(sub)
    assert text.startswith(f"Filetype: {RAW_FILETYPE}\n")
    data_lines = [ln for ln in text.splitlines() if ln.startswith("RAW_Data:")]
    assert len(data_lines) == 2
    assert parse(text).raw == sub.raw


def test_dumps_key_writes_eight_hex_bytes():
    sub = SubFile(frequency=315_000_000, protocol="Princeton", bits=24, key=0xABCDE1, te=350)
    text = dumps(sub)
    assert f"Filetype: {KEY_FILETYPE}" in text
    assert "Key: 00 00 00 00 00 AB CD E1" in text


@pytest.mark.parametrize("text,needle", [
    ("Filetype: IR signals file\nVersion: 1\n", "Not a Sub-GHz file"),
    ("Filetype: Flipper SubGhz RAW File\nVersion: 1\nProtocol: RAW\nRAW_Data: 1 -1\n", "Frequency"),
    ("Filetype: Flipper SubGhz RAW File\nVersion: 1\nFrequency: 433920000\nProtocol: RAW\n", "RAW_Data"),
    ("Filetype: Flipper SubGhz RAW File\nVersion: 1\nFrequency: 433920000\nProtocol: RAW\nRAW_Data: 1 x\n", "RAW_Data"),
    ("Filetype: Flipper SubGhz Key File\nVersion: 1\nFrequency: 433920000\nProtocol: CAME\nBit: 12\n", "key"),
])
def test_malformed_files_raise_a_readable_error(text, needle):
    with pytest.raises(SubFileError) as exc:
        parse(text)
    assert needle.lower() in str(exc.value).lower()


def test_save_and_load_round_trip(tmp_path):
    path = tmp_path / "a" / "gate.sub"
    save(path, parse(KEY_TEXT))
    assert load(path).key == 0x95D5D4
    assert not (tmp_path / "a" / "gate.sub.tmp").exists()


def test_load_missing_file_raises_subfile_error(tmp_path):
    with pytest.raises(SubFileError):
        load(tmp_path / "nope.sub")


def test_from_signal_turns_a_princeton_decode_into_a_key_file():
    sig = {"freq_hz": 433_920_000, "protocol": "Princeton (EV1527)", "key": 0xABCDE1,
           "bit_len": 24, "te": 350, "data": "1 -1", "preset": "FuriHalSubGhzPresetOok650Async"}
    sub = from_signal(sig)
    assert (sub.protocol, sub.key, sub.bits, sub.te) == ("Princeton", 0xABCDE1, 24, 350)


def test_from_signal_keeps_undecoded_captures_as_raw_and_fixes_bogus_presets():
    sub = from_signal({"freq_hz": 315_000_000, "protocol": "RcSwitch", "preset": "1",
                       "data": "350 -1050 1050 -350"})
    assert sub.is_raw
    assert sub.raw == [350, -1050, 1050, -350]
    assert sub.preset == DEFAULT_PRESET


def test_from_signal_turns_a_came_decode_into_a_key_file():
    sig = {"freq_hz": 433_920_000, "protocol": "CAME", "key": 0xABCDE1, "bit_len": 24,
           "te": 320, "data": "1 -1", "preset": "FuriHalSubGhzPresetOok650Async"}
    sub = from_signal(sig)
    assert (sub.protocol, sub.key, sub.bits, sub.te) == ("CAME", 0xABCDE1, 24, 320)


def test_from_signal_falls_back_to_raw_when_the_key_cant_be_re_encoded():
    """A protocol/bit-count combination unknown to the registry (here a bit count no
    CAME variant supports) must not be claimed as a Key file flint can't actually send."""
    sig = {"freq_hz": 433_920_000, "protocol": "CAME", "key": 1, "bit_len": 13,
           "te": 320, "data": "350 -1050 1050 -350", "preset": "FuriHalSubGhzPresetOok650Async"}
    sub = from_signal(sig)
    assert sub.is_raw
    assert sub.raw == [350, -1050, 1050, -350]
