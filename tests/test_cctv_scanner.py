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
    from tools.net.cctv_scanner import CctvScannerTool
    return CctvScannerTool()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("cctv_scanner")
    assert t is not None
    assert t.name
    assert t.category


def test_init_returns_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    time.sleep(0.05)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "BACK")
    tool.deinit(ctx)


def test_on_key_up_down_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "UP")
    tool.on_key(ctx, "DOWN")
    tool.deinit(ctx)


def test_on_key_tab_cycles_mode(tool, ctx):
    # KEY1 was a redundant alias for TAB — removed (ADR-0014). TAB is the canonical key.
    tool.init(ctx)
    initial_mode = tool._mode_idx
    tool.on_key(ctx, "TAB")
    assert tool._mode_idx != initial_mode or len(tool._MODES) == 1
    tool.deinit(ctx)


def test_render_scanning_state(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._scanning = True
    tool._status = "Scanning..."
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_with_results(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    tool._cameras = [
        {"ip": "192.168.1.100", "brand": "Hikvision", "open_ports": [80, 554],
         "streams": ["rtsp://192.168.1.100:554/live"], "mjpeg_urls": [], "creds": None},
        {"ip": "192.168.1.101", "brand": "Dahua", "open_ports": [8080],
         "streams": [], "mjpeg_urls": ["/video.mjpg"], "creds": ("admin", "admin")},
    ]
    tool._stats = {"scanned": 5, "cameras": 2, "streams": 1, "creds": 1}
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_assets_exist():
    from pathlib import Path
    assets = Path(__file__).parent.parent / "tools" / "net" / "assets"
    assert (assets / "cctv_default_creds.json").exists()
    assert (assets / "cctv_rtsp_paths.json").exists()
    assert (assets / "cctv_mjpeg_paths.json").exists()
    assert (assets / "cctv_brand_sigs.json").exists()


def test_assets_valid_json():
    import json
    from pathlib import Path
    assets = Path(__file__).parent.parent / "tools" / "net" / "assets"
    creds = json.loads((assets / "cctv_default_creds.json").read_text())
    assert isinstance(creds, list)
    assert len(creds) > 0
    assert all(isinstance(pair, list) and len(pair) == 2 for pair in creds)

    rtsp = json.loads((assets / "cctv_rtsp_paths.json").read_text())
    assert isinstance(rtsp, list) and len(rtsp) > 0

    mjpeg = json.loads((assets / "cctv_mjpeg_paths.json").read_text())
    assert isinstance(mjpeg, list) and len(mjpeg) > 0

    brands = json.loads((assets / "cctv_brand_sigs.json").read_text())
    assert isinstance(brands, dict) and len(brands) > 0
