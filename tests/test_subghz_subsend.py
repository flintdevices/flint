"""What a SubFile puts on the air."""
from tools.rf import _subsend, protocols
from tools.rf._subfile import SubFile
from tools.rf.protocols import encode_princeton


def _raw(**kw):
    return SubFile(frequency=433_920_000, raw=[350, -1050, 1050, -350], **kw)


def test_raw_goes_out_exactly_as_recorded_in_one_pass():
    signal, reason = _subsend.signal_for(_raw())
    assert reason is None
    assert signal["data"] == "350 -1050 1050 -350"
    assert signal["freq_hz"] == 433_920_000


def test_princeton_key_is_encoded_and_repeated_ten_times():
    sub = SubFile(frequency=433_920_000, protocol="Princeton", bits=24, key=0xABCDE1, te=400)
    signal, reason = _subsend.signal_for(sub)
    assert reason is None
    frame = encode_princeton(0xABCDE1, te=400)
    assert signal["data"] == " ".join([frame] * _subsend.REPEATS)
    assert _subsend.REPEATS == 10


def test_princeton_with_a_bit_count_we_cannot_encode_is_blocked():
    sub = SubFile(frequency=433_920_000, protocol="Princeton", bits=12, key=1, te=400)
    signal, reason = _subsend.signal_for(sub)
    assert signal is None and "Princeton" in reason


def test_came_key_is_encoded_and_repeated():
    sub = SubFile(frequency=433_920_000, protocol="CAME", bits=24, key=0xABCDE1, te=320)
    signal, reason = _subsend.signal_for(sub)
    assert reason is None
    frame = protocols.encode("CAME", 0xABCDE1, 24, 320)
    assert signal["data"] == " ".join([frame] * _subsend.REPEATS)


def test_unregistered_protocols_are_blocked_with_their_name():
    sub = SubFile(frequency=433_920_000, protocol="KeeLoq", bits=66, key=1, te=320)
    signal, reason = _subsend.signal_for(sub)
    assert signal is None
    assert reason == "Protocol not supported yet: KeeLoq"


def test_fsk_presets_are_blocked():
    signal, reason = _subsend.signal_for(_raw(preset="FuriHalSubGhzPreset2FSKDev476Async"))
    assert signal is None and reason == _subsend.REASON_FSK


def test_custom_presets_are_blocked():
    signal, reason = _subsend.signal_for(_raw(preset="FuriHalSubGhzPresetCustom"))
    assert signal is None and reason == _subsend.REASON_CUSTOM


def test_empty_raw_is_blocked():
    signal, reason = _subsend.signal_for(SubFile(frequency=433_920_000))
    assert signal is None and reason == _subsend.REASON_EMPTY
