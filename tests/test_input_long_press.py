import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest

_LONG_THRESHOLD = 0.5  # seconds — must match implementation


class _FakeEvent:
    def __init__(self, type_: int, code: int, value: int):
        self.type = type_
        self.code = code
        self.value = value


def _make_evdev_reader():
    """Return an EvdevInput instance without starting the reader thread."""
    from flint.input import evdev_input as mod
    import queue

    class _NoThreadEvdevInput:
        """EvdevInput without the background thread, for unit testing."""
        def __init__(self):
            self._q = queue.SimpleQueue()
            self._press_times: dict[int, float] = {}

        def _process_event(self, event, now: float) -> None:
            mod._process_key_event(self._q, self._press_times, event, now)

        def get_key(self):
            try:
                return self._q.get_nowait()
            except Exception:
                return None

    return _NoThreadEvdevInput()


def test_short_ok_press_emits_ok():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 28, 1), t0)          # key-down OK
    reader._process_event(_FakeEvent(1, 28, 0), t0 + 0.1)    # key-up < 500ms
    assert reader.get_key() == "OK"
    assert reader.get_key() is None


def test_long_ok_press_emits_long_ok():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 28, 1), t0)
    reader._process_event(_FakeEvent(1, 28, 0), t0 + 0.6)    # >= 500ms
    assert reader.get_key() == "LONG_OK"
    assert reader.get_key() is None


def test_non_ok_key_up_is_discarded():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 103, 1), t0)          # key-down UP
    reader._process_event(_FakeEvent(1, 103, 0), t0 + 1.0)   # key-up UP (long)
    assert reader.get_key() == "UP"   # normal UP emitted on key-down
    assert reader.get_key() is None   # no LONG_UP


def test_repeat_event_does_not_reset_press_time():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 28, 1), t0)           # key-down
    reader._process_event(_FakeEvent(1, 28, 2), t0 + 0.2)    # key-repeat
    reader._process_event(_FakeEvent(1, 28, 0), t0 + 0.6)    # key-up — still >= 500ms from t0
    assert reader.get_key() == "LONG_OK"
