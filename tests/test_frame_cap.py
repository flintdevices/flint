"""UI frame-rate cap while a tool runs a hard-deadline worker (round 31).

The main loop re-renders every screen every frame (~62 ms of CPU per frame on
the Pi Zero-class device, i.e. ~95% of a core at 30 FPS). Its C-level text
rendering holds the GIL for ~4 ms at a time, so a worker thread with a ~5 ms
deadline -- NFC card emulation replying to a reader -- cannot be scheduled in
time. A tool that runs such a worker asks the main loop to render less often
through `ctx.ui_fps_cap`; only animations suffer.
"""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest

from flint.config import TARGET_FPS
from flint.core.context import FlintContext
from flint.hal.factory import get_hal
from flint.main import _frame_time


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def test_context_has_no_cap_by_default(ctx):
    assert ctx.ui_fps_cap is None


def test_frame_time_defaults_to_the_target_fps(ctx):
    assert _frame_time(ctx) == pytest.approx(1.0 / TARGET_FPS)


def test_frame_time_follows_a_lower_cap(ctx):
    ctx.ui_fps_cap = 3.0
    assert _frame_time(ctx) == pytest.approx(1.0 / 3.0)


def test_a_cap_can_never_raise_the_frame_rate_above_the_target(ctx):
    ctx.ui_fps_cap = TARGET_FPS * 10
    assert _frame_time(ctx) == pytest.approx(1.0 / TARGET_FPS)


@pytest.mark.parametrize("bad", [0, -1, -0.5])
def test_a_nonsensical_cap_is_ignored(ctx, bad):
    ctx.ui_fps_cap = bad
    assert _frame_time(ctx) == pytest.approx(1.0 / TARGET_FPS)
