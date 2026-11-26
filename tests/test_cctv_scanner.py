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


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"mode"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool.init(ctx)
    tool._scanning = True
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool.deinit(ctx)


def test_cli_run_sets_ctx_without_requiring_init_first(tool, ctx, monkeypatch):
    # The real CliDispatcher (flint/web/cli_api.py) calls cli_run() directly,
    # never init() -- unlike every other test in this file, which calls
    # tool.init(ctx) first and so never exercised this path. Before this
    # fix, self._ctx stayed None, and _arp_hosts()/_gateway_hosts() silently
    # returned [] / a hardcoded fallback instead of touching ctx.hal --
    # confirmed live on a real CardputerZero: `cctv_scanner` via `flint-cli`
    # returned "scanned: 0" in 0.2s on a populated LAN.
    import threading as th

    monkeypatch.setattr(th, "Thread", lambda target=None, daemon=None, **kw: type(
        "T", (), {"start": lambda self: None})())

    events = []
    tool.cli_run(ctx, {}, events.append, lambda: True)
    assert tool._ctx is ctx


def test_cli_run_starts_scan_with_mode(tool, ctx, monkeypatch):
    import threading as th

    started: list = []

    class FakeThread:
        def __init__(self, target=None, daemon=None, **kw):
            started.append(target)

        def start(self) -> None:
            pass

    monkeypatch.setattr(th, "Thread", FakeThread)

    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"mode": "Single"}, events.append, lambda: True)

    assert tool._worker in started
    assert tool._mode_idx == tool._MODES.index("Single")
    assert tool._stop is True
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("scan starting" in line for line in lines)
    assert any(e["type"] == "result" for e in events)
    tool.deinit(ctx)


def test_cli_run_reports_found_cameras(tool, ctx, monkeypatch):
    import threading as th

    class FakeThread:
        def __init__(self, target=None, daemon=None, **kw):
            self._target = target

        def start(self) -> None:
            if self._target == tool._worker:
                with tool._lock:
                    tool._cameras = [{
                        "ip": "10.0.0.5", "brand": "Hikvision", "open_ports": [80],
                        "login_url": "", "creds": None, "streams": [], "mjpeg_urls": [],
                    }]

    monkeypatch.setattr(th, "Thread", FakeThread)
    monkeypatch.setattr("tools.net.cctv_scanner.time.sleep", lambda s: None)

    tool.init(ctx)
    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return call_count["n"] > 1  # let the loop run exactly once

    events = []
    tool.cli_run(ctx, {}, events.append, should_stop)

    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("10.0.0.5" in line for line in lines)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["cameras"][0]["ip"] == "10.0.0.5"
    tool.deinit(ctx)
