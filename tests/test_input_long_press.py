import os
os.environ["FLINT_MOCK_HAL"] = "1"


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


def _make_pygame_reader():
    """Return a KeyboardInput-like object that processes events without pygame running."""
    from flint.input import keyboard_input as mod

    class _FakePygameInput:
        def __init__(self):
            self._pending: list[str] = []
            self._pressed: set[int] = set()
            self._press_times: dict[int, float] = {}

        def process_event(self, event_type: int, key: int, unicode_: str, now: float) -> None:
            mod._process_pygame_event(
                self._pending, self._pressed, self._press_times, event_type, key, unicode_, now
            )

        def get_key(self):
            if self._pending:
                return self._pending.pop(0)
            return None

    return _FakePygameInput()


_KEYDOWN = 768   # pygame.KEYDOWN constant value
_KEYUP   = 769   # pygame.KEYUP constant value
_K_RETURN = 13   # pygame.K_RETURN


def test_pygame_short_ok_emits_ok():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_RETURN, "", t0)
    reader.process_event(_KEYUP,   _K_RETURN, "", t0 + 0.1)
    assert reader.get_key() == "OK"
    assert reader.get_key() is None


def test_pygame_long_ok_emits_long_ok():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_RETURN, "", t0)
    reader.process_event(_KEYUP,   _K_RETURN, "", t0 + 0.6)
    assert reader.get_key() == "LONG_OK"
    assert reader.get_key() is None


_K_ESCAPE = 27   # pygame.K_ESCAPE


def test_pygame_short_back_emits_back():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_ESCAPE, "", t0)
    reader.process_event(_KEYUP,   _K_ESCAPE, "", t0 + 0.5)
    assert reader.get_key() == "BACK"
    assert reader.get_key() is None


def test_pygame_long_back_emits_long_back():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_ESCAPE, "", t0)
    reader.process_event(_KEYUP,   _K_ESCAPE, "", t0 + 1.1)
    assert reader.get_key() == "LONG_BACK"
    assert reader.get_key() is None


def test_pygame_back_at_exactly_threshold_emits_long_back():
    reader = _make_pygame_reader()
    t0 = 1000.0
    reader.process_event(_KEYDOWN, _K_ESCAPE, "", t0)
    reader.process_event(_KEYUP,   _K_ESCAPE, "", t0 + 1.0)
    assert reader.get_key() == "LONG_BACK"


def test_evdev_short_back_emits_back():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 1, 1), t0)         # key-down BACK (keycode 1)
    reader._process_event(_FakeEvent(1, 1, 0), t0 + 0.5)  # key-up < 1s
    assert reader.get_key() == "BACK"
    assert reader.get_key() is None


def test_evdev_long_back_emits_long_back():
    reader = _make_evdev_reader()
    t0 = 1000.0
    reader._process_event(_FakeEvent(1, 1, 1), t0)
    reader._process_event(_FakeEvent(1, 1, 0), t0 + 1.1)
    assert reader.get_key() == "LONG_BACK"
    assert reader.get_key() is None
