import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.wifi.pmkid_capture import PMKIDCaptureTool
    return PMKIDCaptureTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("pmkid_capture")
    assert t is not None
    assert t.name
    assert t.category


def test_tool_id():
    from tools.wifi.pmkid_capture import PMKIDCaptureTool
    assert PMKIDCaptureTool.id == "pmkid_capture"


def test_tool_has_yaml():
    from tools.wifi.pmkid_capture import PMKIDCaptureTool
    assert PMKIDCaptureTool.tool_yaml == "tools/wifi/pmkid_capture.yaml"


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_display_parser_passes_through_normal_line(tool):
    line = "[00:11:22:33:44:55] PMKID captured"
    assert tool.display_parser(line) == line


def test_display_parser_suppresses_empty_line(tool):
    assert tool.display_parser("") is None


def test_display_parser_suppresses_verbose_noise(tool):
    assert tool.display_parser("info: already running") is None
