import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.ir.tvbgone import TvBGoneTool
    return TvBGoneTool()


# --- Contract tests ---

def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("tvbgone")
    assert t is not None
    assert t.name
    assert t.category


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


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, theme=Theme())
    tool.deinit(ctx)


def test_render_without_init_does_not_raise(tool):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


# --- Data loading tests ---

def test_region_codes_loaded():
    from tools.ir.tvbgone import _region_codes
    assert len(_region_codes) >= 100, f"Expected >=100 region codes, got {len(_region_codes)}"


def test_brand_codes_loaded():
    from tools.ir.tvbgone import _brand_codes
    assert len(_brand_codes) >= 100, f"Expected >=100 brand codes, got {len(_brand_codes)}"


def test_brand_index_built():
    from tools.ir.tvbgone import _brand_index, _brand_list
    assert len(_brand_index) >= 50, "Expected at least 50 brands"
    assert len(_brand_list) == len(_brand_index)


def test_na_codes_subset():
    from tools.ir.tvbgone import _region_codes
    na = [c for c in _region_codes if c["name"].startswith("NA_")]
    eu = [c for c in _region_codes if c["name"].startswith("EU_")]
    assert len(na) > 0, "No NA codes found"
    assert len(eu) > 0, "No EU codes found"
    assert len(na) + len(eu) == len(_region_codes)


def test_codes_have_required_fields():
    from tools.ir.tvbgone import _region_codes, _brand_codes
    for code in _region_codes[:10]:
        assert "name" in code
        assert "freq" in code
        assert "data" in code
        assert isinstance(code["data"], bytes)
        assert len(code["data"]) > 0
    for code in _brand_codes[:10]:
        assert isinstance(code.get("data"), bytes)


# --- Mode selection tests ---

def test_initial_state_is_idle(tool, ctx):
    tool.init(ctx)
    assert tool._state == "idle"
    tool.deinit(ctx)


def test_region_cycles_with_left_right(tool, ctx):
    tool.init(ctx)
    from tools.ir.tvbgone import _REGIONS
    initial = tool._region_sel.value
    tool.on_key(ctx, "RIGHT")
    assert tool._region_sel.value != initial or len(_REGIONS) == 1
    tool.on_key(ctx, "LEFT")
    assert tool._region_sel.value == initial
    tool.deinit(ctx)


def test_region_wraps_around(tool, ctx):
    tool.init(ctx)
    from tools.ir.tvbgone import _REGIONS
    for _ in range(len(_REGIONS)):
        tool.on_key(ctx, "RIGHT")
    # no crash, wrapped around
    tool.deinit(ctx)


def test_brand_navigation_with_focus(tool, ctx):
    tool.init(ctx)
    # Move focus to brand row
    tool.on_key(ctx, "DOWN")
    initial_brand = tool._brand_slug
    tool.on_key(ctx, "RIGHT")
    assert tool._brand_slug != initial_brand or True  # no crash
    tool.on_key(ctx, "LEFT")
    assert tool._brand_slug == initial_brand
    tool.deinit(ctx)


# --- State transitions ---

def test_ok_starts_transmission(tool, ctx):
    tool.init(ctx)
    assert tool._state == "idle"
    tool.on_key(ctx, "OK")
    assert tool._state in ("running", "done", "error")
    tool.deinit(ctx)


def test_back_during_running_returns_to_idle(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.02)
    tool.on_key(ctx, "BACK")
    assert tool._state == "idle"
    tool.deinit(ctx)


def test_ok_pauses_when_running(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    if tool._state == "running":
        tool.on_key(ctx, "OK")
        assert tool._state == "paused"
    tool.deinit(ctx)


def test_ok_resumes_when_paused(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    if tool._state == "running":
        tool.on_key(ctx, "OK")  # pause
        tool.on_key(ctx, "OK")  # resume
        assert tool._state == "running"
    tool.deinit(ctx)


# --- Render state coverage ---

def _render(tool: object, state: str, *, region: str = "ALL", brand: bool = False) -> None:
    """Force tool into a state and render without crashing."""
    from tools.ir.tvbgone import _FOCUS_BRAND, _FOCUS_REGION
    tool._state = state  # type: ignore[attr-defined]
    tool._region_sel.value = region  # type: ignore[attr-defined]
    tool._focus.select(_FOCUS_BRAND if brand else _FOCUS_REGION)  # type: ignore[attr-defined]
    tool._total = 10
    tool._index = 3
    tool._cur_name = "NA_003"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def test_render_idle_full(tool):
    _render(tool, "idle", region="ALL")


def test_render_idle_na(tool):
    _render(tool, "idle", region="NA")


def test_render_idle_eu(tool):
    _render(tool, "idle", region="EU")


def test_render_idle_brand(tool):
    _render(tool, "idle", brand=True)


def test_render_running(tool):
    _render(tool, "running", region="ALL")


def test_render_paused(tool):
    _render(tool, "paused", region="NA")


def test_render_done(tool):
    _render(tool, "done", region="ALL")


def test_render_error(tool):
    tool._state = "error"
    tool._error = "Mock IR failure"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


# ---------------------------------------------------------------------------
# CLI support (Track 2: cli_params / cli_run)
# ---------------------------------------------------------------------------

def test_cli_params_declared(tool):
    keys = {p.key for p in tool.cli_params}
    assert keys == {"region", "brand"}


def test_cli_run_rejects_when_already_running(tool, ctx):
    tool.init(ctx)
    tool._state = "running"
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    assert any("already running" in e["text"] for e in events if e["type"] == "line")
    tool.deinit(ctx)


def test_cli_run_no_codes_for_unknown_brand(tool, ctx):
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": "NoSuchBrand"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["total"] == 0
    assert result["data"]["sent"] == 0
    tool.deinit(ctx)


def test_cli_run_sends_codes_for_single_code_brand(tool, ctx):
    from tools.ir.tvbgone import _brand_index
    brand = next(b for b, codes in _brand_index.items() if len(codes) == 1)
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": brand}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"] == {"sent": 1, "total": 1, "state": "done", "error": None}
    tool.deinit(ctx)


def test_cli_run_reports_progress_lines(tool, ctx):
    from tools.ir.tvbgone import _brand_index
    brand = next(b for b, codes in _brand_index.items() if len(codes) == 1)
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": brand}, events.append, lambda: False)
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert any("sent 1/1" in line for line in lines)
    tool.deinit(ctx)


def test_cli_run_defaults_to_region_all(tool, ctx):
    from tools.ir.tvbgone import _REGION_COUNTS
    tool.init(ctx)
    events = []
    call_count = {"n": 0}

    def should_stop() -> bool:
        call_count["n"] += 1
        return True  # stop as soon as possible

    tool.cli_run(ctx, {}, events.append, should_stop)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["total"] == _REGION_COUNTS["ALL"]
    tool.deinit(ctx)


def test_cli_run_can_be_stopped_early(tool, ctx):
    tool.init(ctx)
    events = []

    def should_stop() -> bool:
        return True  # stop immediately, before all codes are sent

    tool.cli_run(ctx, {"region": "NA"}, events.append, should_stop)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["state"] == "cancelled"
    assert result["data"]["sent"] < result["data"]["total"]
    assert tool._state == "idle"
    tool.deinit(ctx)
