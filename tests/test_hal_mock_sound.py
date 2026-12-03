from flint.hal.mock.sound import MockSoundHAL


def test_beep_records_call_with_defaults():
    hal = MockSoundHAL()
    hal.beep()
    assert hal.calls == [(880, 300)]


def test_beep_records_call_with_explicit_args():
    hal = MockSoundHAL()
    hal.beep(freq_hz=440, duration_ms=50)
    assert hal.calls == [(440, 50)]


def test_beep_records_multiple_calls_in_order():
    hal = MockSoundHAL()
    hal.beep(freq_hz=880, duration_ms=100)
    hal.beep(freq_hz=1200, duration_ms=30)
    assert hal.calls == [(880, 100), (1200, 30)]


def test_notify_records_a_call():
    hal = MockSoundHAL()
    hal.notify()
    assert hal.notify_calls == 1


def test_notify_records_multiple_calls():
    hal = MockSoundHAL()
    hal.notify()
    hal.notify()
    assert hal.notify_calls == 2
