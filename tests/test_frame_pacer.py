"""FramePacer: when is the next UI frame due? (round 31)

Measured on the device: one frame costs ~40 ms of CPU, so a loop that renders
every frame at 30 FPS pins a core (~95% CPU on EVERY screen, menus included) and
starves the NFC emulation thread of the GIL for tens of milliseconds -- a
Flipper Zero gives up a 135-page read at the first reply that is late.
The pacer (1) drops to a low rate while the picture is not changing, (2) honours
`ctx.ui_fps_cap` set by a tool with a hard-deadline worker, and (3) lets a key
press force the next frame, because the loop polls input every ~10 ms
independently of rendering.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import signal
import threading
import time

import pytest
from PIL import Image

from flint.frame_pacer import FramePacer


class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return _Clock()


@pytest.fixture
def pacer(clock):
    return FramePacer(target_fps=30.0, idle_fps=4.0, idle_after=3, clock=clock)


def test_the_first_frame_is_due_immediately(pacer):
    assert pacer.due() is True


def test_frames_follow_the_target_rate_while_the_picture_changes(pacer, clock):
    pacer.frame_rendered(changed=True)
    assert pacer.due() is False
    clock.t += 1 / 30 - 0.001
    assert pacer.due() is False
    clock.t += 0.002
    assert pacer.due() is True


def test_after_a_few_identical_frames_it_drops_to_the_idle_rate(pacer, clock):
    for _ in range(3):
        pacer.frame_rendered(changed=False)
    assert pacer.frame_time() == pytest.approx(1 / 4)
    clock.t += 0.1
    assert pacer.due() is False            # 100 ms < 250 ms
    clock.t += 0.16
    assert pacer.due() is True


def test_a_changed_frame_restores_the_full_rate(pacer):
    for _ in range(5):
        pacer.frame_rendered(changed=False)
    assert pacer.frame_time() == pytest.approx(1 / 4)
    pacer.frame_rendered(changed=True)
    assert pacer.frame_time() == pytest.approx(1 / 30)


def test_two_identical_frames_are_not_yet_idle(pacer):
    pacer.frame_rendered(changed=False)
    pacer.frame_rendered(changed=False)
    assert pacer.frame_time() == pytest.approx(1 / 30)


def test_a_key_forces_the_next_frame_even_in_the_idle_rate_or_under_a_cap(pacer, clock):
    for _ in range(4):
        pacer.frame_rendered(changed=False)
    assert pacer.due(cap=0.2) is False
    pacer.key_seen()
    assert pacer.due(cap=0.2) is True
    pacer.frame_rendered(changed=True)
    assert pacer.due(cap=0.2) is False     # the force is spent
    assert pacer.frame_time() == pytest.approx(1 / 30)   # and a key ends idle mode


def test_a_cap_slows_the_rate_and_never_speeds_it_up(pacer):
    assert pacer.frame_time(cap=0.2) == pytest.approx(5.0)
    assert pacer.frame_time(cap=3.0) == pytest.approx(1 / 3)
    assert pacer.frame_time(cap=300.0) == pytest.approx(1 / 30)


@pytest.mark.parametrize("bad", [None, 0, -1, "fast", float("nan")])
def test_a_missing_or_nonsensical_cap_is_ignored(pacer, bad):
    assert pacer.frame_time(cap=bad) == pytest.approx(1 / 30)


def test_idle_rate_never_exceeds_a_lower_cap(pacer):
    for _ in range(4):
        pacer.frame_rendered(changed=False)
    assert pacer.frame_time(cap=0.2) == pytest.approx(5.0)    # not 0.25 s


# --------------------------------------------------------------------------- #
# The real loop, with a fake shell / display / input
# --------------------------------------------------------------------------- #

class _Shell:
    def __init__(self):
        self._running = True
        self.renders = 0
        self.keys = []
        self.frame_value = 0

    def render(self):
        self.renders += 1
        return Image.new("RGB", (8, 8), (self.frame_value, 0, 0))

    def on_key(self, key):
        self.keys.append(key)

    def exit(self):
        self._running = False


class _Display:
    def show(self, img):
        pass


class _Cast:
    def max_scale(self):
        return 1

    def broadcast_sync(self, *a):
        pass


class _Input:
    """Returns the scripted (time offset, key) events, then stops the shell."""

    def __init__(self, shell, run_for, events=()):
        self._shell, self._end = shell, run_for
        self._events = list(events)
        self._t0 = time.monotonic()

    def get_key(self):
        elapsed = time.monotonic() - self._t0
        if elapsed >= self._end:
            self._shell._running = False
            return None
        if self._events and elapsed >= self._events[0][0]:
            return self._events.pop(0)[1]
        return None


class _Ctx:
    ui_fps_cap = None


@pytest.fixture
def restore_signals():
    saved = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM)}
    yield
    for s, h in saved.items():
        signal.signal(s, h)


def _run(shell, inp, ctx):
    from flint.main import _run_loop
    assert threading.current_thread() is threading.main_thread()
    _run_loop(shell, _Display(), [inp], _Cast(), ctx)


def test_a_static_screen_stops_burning_cpu(restore_signals):
    shell = _Shell()
    _run(shell, _Input(shell, run_for=1.0), _Ctx())
    # 30 FPS for ~1 s would be ~30 frames; idle after 3 identical ones -> ~4 FPS
    assert 3 <= shell.renders <= 9, shell.renders


def test_an_animated_screen_keeps_the_full_rate(restore_signals):
    shell = _Shell()
    original = shell.render

    def animated():
        shell.frame_value = (shell.frame_value + 1) % 250
        return original()

    shell.render = animated
    _run(shell, _Input(shell, run_for=0.5), _Ctx())
    assert shell.renders >= 10, shell.renders


def test_a_key_press_is_drawn_immediately_even_when_idle(restore_signals):
    shell = _Shell()
    seen = []
    original = shell.render

    def spy():
        seen.append(time.monotonic())
        return original()

    shell.render = spy
    t0 = time.monotonic()
    _run(shell, _Input(shell, run_for=1.2, events=[(0.8, "OK")]), _Ctx())
    assert shell.keys == ["OK"]
    key_at = t0 + 0.8
    assert any(0 <= t - key_at < 0.1 for t in seen), "no frame within 100 ms of the key"


def test_the_ui_cap_slows_rendering_but_keys_stay_responsive(restore_signals):
    shell = _Shell()
    ctx = _Ctx()
    ctx.ui_fps_cap = 0.2                      # one frame per 5 s
    seen = []
    original = shell.render

    def spy():
        seen.append(time.monotonic())
        return original()

    shell.render = spy
    t0 = time.monotonic()
    _run(shell, _Input(shell, run_for=1.2, events=[(0.6, "BACK")]), ctx)
    assert shell.keys == ["BACK"]
    assert shell.renders <= 3                  # first frame + the key's frame (+ slack)
    assert any(0 <= t - (t0 + 0.6) < 0.1 for t in seen)
