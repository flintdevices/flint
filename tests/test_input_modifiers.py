"""Shift / CapsLock handling in the evdev reader.

The tca8418 driver reports Shift as a plain KEY_LEFTSHIFT (42) event and the
letter keys with their unshifted keycodes — applying Shift is userspace's job
(XKB does it under Wayland). A double-tap on Shift makes the driver emit
KEY_CAPSLOCK (58). flint reads raw evdev, so it must apply both itself.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import queue

from flint.input import evdev_input as mod

_SHIFT = 42
_CAPS = 58
_A = 30
_ONE = 2
_TWO = 3
_SYM_9 = 53  # Sym+9 → "("
_UP = 103


class _Ev:
    def __init__(self, code: int, value: int):
        self.type = 1
        self.code = code
        self.value = value


class _Reader:
    def __init__(self):
        self.q: queue.SimpleQueue = queue.SimpleQueue()
        self.press_times: dict[int, float] = {}
        self.locks: set[str] = set()
        self.t = 1000.0

    def ev(self, code: int, value: int) -> None:
        self.t += 0.05
        mod._process_key_event(self.q, self.press_times, _Ev(code, value), self.t, self.locks)

    def tap(self, code: int) -> None:
        self.ev(code, 1)
        self.ev(code, 0)

    def drain(self) -> list[str]:
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out


def test_shift_is_not_emitted_as_a_key():
    r = _Reader()
    r.tap(_SHIFT)
    assert r.drain() == []


def test_shift_held_uppercases_letter():
    r = _Reader()
    r.ev(_SHIFT, 1)
    r.tap(_A)
    r.ev(_SHIFT, 0)
    assert r.drain() == ["A"]


def test_shift_released_letter_is_lowercase_again():
    r = _Reader()
    r.ev(_SHIFT, 1)
    r.ev(_SHIFT, 0)
    r.tap(_A)
    assert r.drain() == ["a"]


def test_shift_held_applies_us_symbols_to_digits():
    r = _Reader()
    r.ev(_SHIFT, 1)
    r.tap(_ONE)
    r.tap(_TWO)
    r.ev(_SHIFT, 0)
    assert r.drain() == ["!", "@"]


def test_shift_does_not_change_sym_layer_chars():
    r = _Reader()
    r.ev(_SHIFT, 1)
    r.tap(_SYM_9)
    r.ev(_SHIFT, 0)
    assert r.drain() == ["("]


def test_shift_does_not_change_navigation_tokens():
    r = _Reader()
    r.ev(_SHIFT, 1)
    r.tap(_UP)
    r.ev(_SHIFT, 0)
    assert r.drain() == ["UP"]


def test_capslock_toggles_uppercase_letters_only():
    r = _Reader()
    r.tap(_CAPS)
    r.tap(_A)
    r.tap(_ONE)
    r.tap(_CAPS)
    r.tap(_A)
    assert r.drain() == ["A", "1", "a"]


def test_shift_with_capslock_gives_lowercase_letter():
    r = _Reader()
    r.tap(_CAPS)
    r.ev(_SHIFT, 1)
    r.tap(_A)
    r.ev(_SHIFT, 0)
    assert r.drain() == ["a"]


def test_locks_param_is_optional_for_existing_callers():
    q: queue.SimpleQueue = queue.SimpleQueue()
    mod._process_key_event(q, {}, _Ev(_A, 1), 1000.0)
    assert q.get_nowait() == "a"
