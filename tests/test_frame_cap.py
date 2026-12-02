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

from flint.core.context import FlintContext
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def test_context_has_no_cap_by_default(ctx):
    assert ctx.ui_fps_cap is None


# How the cap is applied (min with the target rate, ignoring nonsense values,
# never speeding the loop up) is covered in tests/test_frame_pacer.py.
