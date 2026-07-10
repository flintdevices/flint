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
    from tools.nfc.nfc_scan import NfcScanTool
    return NfcScanTool()


def test_nfc_scan_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("nfc_scan")
    assert t is not None
    assert t.name
    assert t.category == "NFC"


def test_nfc_scan_init_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed*1000:.1f}ms, must be < 16ms"


def test_nfc_scan_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_nfc_scan_render_idle(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_scan_render_scanning(tool, ctx):
    tool.init(ctx)
    tool._state = "scanning"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_scan_render_results(tool, ctx):
    tool.init(ctx)
    tool._state = "results"
    tool._tags = [
        {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8},
        {"uid": "E0:04:01:23:45:67:89:AB", "type": "NFC-V", "atqa": None, "sak": None},
    ]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_scan_key_tab_starts_scan(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
    assert tool._state == "scanning"
    time.sleep(0.05)
    tool.deinit(ctx)


def test_nfc_scan_key_back_stops(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "TAB")
    tool.on_key(ctx, "BACK")
    assert tool._state == "idle"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    assert tool.cli_params == []


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool.init(ctx)
    tool._state = "scanning"
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool._state = "idle"
    tool.deinit(ctx)


def test_cli_run_reports_tags_in_result(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert len(result["data"]["tags"]) == 2
    tool.deinit(ctx)
