"""Sub-GHz tool: contract, Home, and the screens added in later tasks."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from tools.rf._subfile import SubFile
from tools.rf._sublibrary import SubLibrary


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def lib(tmp_path):
    return SubLibrary(tmp_path)


@pytest.fixture
def tool(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    t.init(ctx)
    yield t
    t.deinit(ctx)


def _render(t):
    img = Image.new("RGB", (320, 170))
    t.render(ScaledDraw(img), img)
    return img


def _wait(pred, timeout=2.0):
    end = time.time() + timeout
    while not pred() and time.time() < end:
        time.sleep(0.01)
    return pred()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("subghz")
    assert t is not None and t.category == "RF" and t.name == "Sub-GHz"


def test_init_returns_under_16ms(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    start = time.perf_counter()
    t.init(ctx)
    elapsed = time.perf_counter() - start
    t.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms"


def test_deinit_idempotent(tool, ctx):
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_home_renders_and_back_exits(tool, ctx):
    _render(tool)
    assert tool.on_key(ctx, "BACK") == "BACK"


@pytest.mark.xfail(strict=True, reason="Read/Read RAW handlers land in Tasks 9-10")
def test_home_navigation_opens_each_screen(tool, ctx):
    from tools.rf import subghz
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._READ
    tool.on_key(ctx, "BACK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._RAW
    tool.on_key(ctx, "BACK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._BROWSE


def test_home_shows_a_no_radio_alert(tool, ctx):
    assert _wait(lambda: tool._has_radio is not None)   # let the probe worker finish first
    before = _render(tool).tobytes()
    tool._has_radio = False
    assert _render(tool).tobytes() != before
    tool.on_key(ctx, "OK")                       # Read is disabled
    from tools.rf import subghz
    assert tool._screen == subghz._HOME


def test_send_marks_sent_and_blocks_unsupported(tool, ctx):
    tool._start_send(SubFile(frequency=433_920_000, raw=[350, -1050]))
    assert tool._sending
    assert _wait(lambda: not tool._sending)
    assert tool._sent_at is not None
    tool._start_send(SubFile(frequency=433_920_000, protocol="CAME", bits=12, key=1))
    assert not tool._sending and "CAME" in tool._notice


def test_save_name_flow_writes_a_file_and_asks_before_replacing(tool, ctx, lib, tmp_path):
    from tools.rf import subghz
    sub = SubFile(frequency=433_920_000, raw=[350, -1050])
    saved = []
    tool._ask_name(sub, "Gate", subghz._HOME, on_saved=saved.append)
    assert tool._screen == subghz._NAME
    _render(tool)
    tool.on_key(ctx, "OK")
    assert (tmp_path / "Gate.sub").exists() and saved and tool._screen == subghz._HOME
    tool._ask_name(sub, "Gate", subghz._HOME)
    tool.on_key(ctx, "OK")
    assert tool._modal is not None                  # replace?
    tool.on_key(ctx, "OK")                          # YES is focused first
    assert tool._screen == subghz._HOME
