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


def test_key1_resumes_when_paused(tool, ctx):
    from pixie.keys import KEY1
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    if tool._state == "running":
        tool.on_key(ctx, "OK")  # pause
        tool.on_key(ctx, KEY1)  # resume
        assert tool._state == "running"
    tool.deinit(ctx)


def test_ok_while_paused_sends_focused_code_not_resume(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.05)
    if tool._state == "running":
        tool.on_key(ctx, "OK")  # pause
        tool.on_key(ctx, "OK")  # send focused code — must NOT resume
        assert tool._state == "paused"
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


def test_paused_manual_send_sets_sent_at_for_feedback(tool, monkeypatch):
    from tools.ir.tvbgone import _brand_index, _codes_for_brand
    brand = next(b for b in _brand_index if len(_codes_for_brand(b)) >= 2)
    import tools.ir.tvbgone as tv
    monkeypatch.setattr(tv, "_GAP_S", 1.0)
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    tool.init(ctx)
    tool._focus.select(1)
    tool._brand_sel.value = brand
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: len(sent) >= 1)
    tool.on_key(ctx, "OK")   # pause
    before = len(sent)
    tool.on_key(ctx, "OK")   # manual send
    assert _wait_for(lambda: len(sent) == before + 1)
    assert _wait_for(lambda: tool._manual_sent_at is not None)
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)   # must not raise while showing "Sent!"
    tool.deinit(ctx)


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
    assert result["data"] == {"sent": 1, "failed": 0, "total": 1, "state": "done", "error": None}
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


# ---------------------------------------------------------------------------
# Run control, failure policy, data hygiene (regressions for the 2026-11 review)
# ---------------------------------------------------------------------------

import errno  # noqa: E402
import threading  # noqa: E402
from types import SimpleNamespace  # noqa: E402


def _fake_ctx(send):
    return SimpleNamespace(hal=SimpleNamespace(ir_send=send))


@pytest.fixture
def fast_gap(monkeypatch):
    import tools.ir.tvbgone as tv
    monkeypatch.setattr(tv, "_GAP_S", 0.001)
    return tv


def _wait_for(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.005)
    return False


def _multi_code_brand(minimum=4):
    from tools.ir.tvbgone import _brand_index, _codes_for_brand
    return next(b for b in _brand_index if len(_codes_for_brand(b)) >= minimum)


def test_cancel_then_restart_does_not_resurrect_old_worker(tool, monkeypatch):
    """BACK then OK within the inter-code gap used to leave two workers sending."""
    import tools.ir.tvbgone as tv
    monkeypatch.setattr(tv, "_GAP_S", 0.05)
    senders: list[tuple[int, float]] = []

    def send(data, freq, duty=None):
        senders.append((threading.get_ident(), time.monotonic()))
        time.sleep(0.02)

    ctx = _fake_ctx(send)
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.12)
    tool.on_key(ctx, "BACK")
    restarted_at = time.monotonic()
    tool.on_key(ctx, "OK")
    time.sleep(0.5)
    tool.deinit(ctx)
    assert len({tid for tid, t in senders if t > restarted_at}) == 1


def test_reentering_tool_does_not_resume_previous_run(tool, monkeypatch):
    import tools.ir.tvbgone as tv
    monkeypatch.setattr(tv, "_GAP_S", 0.05)
    senders: list[tuple[int, float]] = []
    ctx = _fake_ctx(lambda d, f, duty=None: senders.append((threading.get_ident(), time.monotonic())))
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    time.sleep(0.08)
    tool.deinit(ctx)
    tool.init(ctx)            # leaving and re-entering quickly
    marker = time.monotonic()
    time.sleep(0.3)
    tool.deinit(ctx)
    assert [t for _, t in senders if t > marker] == []
    assert tool._state == "idle"


def test_failed_code_is_skipped_not_fatal(tool, fast_gap):
    brand = _multi_code_brand()
    calls = []

    def send(data, freq, duty=None):
        calls.append(1)
        if len(calls) == 2:
            raise OSError(errno.EINVAL, "Invalid argument")

    ctx = _fake_ctx(send)
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": brand}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")["data"]
    assert result["state"] == "done"
    assert result["failed"] == 1
    assert result["sent"] == result["total"] - 1
    assert any("failed 2/" in e["text"] and "EINVAL" in e["text"] for e in events if e["type"] == "line")
    tool.deinit(ctx)


def test_missing_device_aborts_immediately(tool, fast_gap):
    brand = _multi_code_brand()
    calls = []

    def send(data, freq, duty=None):
        calls.append(1)
        raise FileNotFoundError(errno.ENOENT, "No such file or directory", "/dev/lirc0")

    ctx = _fake_ctx(send)
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": brand}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")["data"]
    assert result["state"] == "error"
    assert "/dev/lirc0" in result["error"] and "ENOENT" in result["error"]
    assert len(calls) == 1
    tool.deinit(ctx)


def test_repeated_failures_abort_after_threshold(tool, fast_gap):
    from tools.ir.tvbgone import _MAX_CONSECUTIVE_FAILURES
    brand = _multi_code_brand(minimum=_MAX_CONSECUTIVE_FAILURES + 2)
    calls = []

    def send(data, freq, duty=None):
        calls.append(1)
        raise OSError(errno.EBUSY, "Device or resource busy")

    ctx = _fake_ctx(send)
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": brand}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")["data"]
    assert result["state"] == "error"
    assert len(calls) == _MAX_CONSECUTIVE_FAILURES
    assert result["sent"] == 0
    tool.deinit(ctx)


def test_failure_in_tui_run_ends_in_error_with_message(tool, fast_gap):
    ctx = _fake_ctx(lambda d, f, duty=None: (_ for _ in ()).throw(PermissionError(errno.EACCES, "Permission denied", "/dev/lirc0")))
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: tool._state == "error")
    assert "EACCES" in tool._error and "/dev/lirc0" in tool._error
    tool.deinit(ctx)


def test_back_in_done_and_error_returns_to_idle_without_exiting(tool):
    for state in ("done", "error"):
        tool._state = state
        assert tool.on_key(None, "BACK") is None
        assert tool._state == "idle"
    assert tool.on_key(None, "BACK") == "BACK"   # idle BACK still exits


def test_ok_in_done_restarts_run(tool, fast_gap):
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(1))
    tool.init(ctx)
    tool._focus.select(1)   # brand row
    tool._brand_sel.value = _multi_code_brand(minimum=1)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: tool._state == "done")
    first = len(sent)
    tool.on_key(ctx, "OK")            # "Again"
    assert _wait_for(lambda: len(sent) >= 2 * first and tool._state == "done")
    tool.deinit(ctx)


def test_pause_stops_sending_until_resumed(tool, monkeypatch):
    import tools.ir.tvbgone as tv
    from pixie.keys import KEY1
    monkeypatch.setattr(tv, "_GAP_S", 0.02)
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(time.monotonic()))
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: len(sent) >= 2)
    tool.on_key(ctx, "OK")
    assert tool._state == "paused"
    time.sleep(0.1)                   # let an in-flight code finish
    frozen = len(sent)
    time.sleep(0.2)
    assert len(sent) == frozen
    tool.on_key(ctx, KEY1)            # resume the automatic blast
    assert _wait_for(lambda: len(sent) > frozen)
    tool.deinit(ctx)


def test_paused_arrows_move_focus_without_sending(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: tool._state == "running")
    tool.on_key(ctx, "OK")   # pause
    assert tool._state == "paused"
    start = tool._focus_index
    tool.on_key(ctx, "RIGHT")
    assert tool._focus_index == min(tool._total - 1, start + 1)
    tool.on_key(ctx, "LEFT")
    assert tool._focus_index == start
    tool.deinit(ctx)


def test_paused_ok_sends_only_the_focused_code(tool, monkeypatch):
    from tools.ir.tvbgone import _brand_index, _codes_for_brand
    from pixie.keys import KEY1
    brand = next(b for b in _brand_index if len(_codes_for_brand(b)) >= 3)
    import tools.ir.tvbgone as tv
    monkeypatch.setattr(tv, "_GAP_S", 1.0)   # keep the worker from auto-advancing mid-test
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    tool.init(ctx)
    tool._focus.select(1)
    tool._brand_sel.value = brand
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: len(sent) >= 1)
    tool.on_key(ctx, "OK")   # pause
    assert tool._state == "paused"
    tool.on_key(ctx, "RIGHT")           # focus moves ahead of the auto cursor
    focused_code = tool._codes[tool._focus_index]
    before = len(sent)
    tool.on_key(ctx, "OK")              # manual send of the focused code
    assert _wait_for(lambda: len(sent) == before + 1)
    assert sent[-1] == focused_code["data"]
    assert tool._state == "paused"      # still paused, auto cursor untouched
    tool.on_key(ctx, KEY1)
    tool.deinit(ctx)


def test_cli_progress_counts_only_successful_sends(tool, fast_gap):
    brand = _multi_code_brand(minimum=2)
    n = {"i": 0}

    def send(data, freq, duty=None):
        n["i"] += 1
        if n["i"] == 1:
            raise OSError(errno.EINVAL, "Invalid argument")

    ctx = _fake_ctx(send)
    tool.init(ctx)
    events = []
    tool.cli_run(ctx, {"brand": brand}, events.append, lambda: False)
    lines = [e["text"] for e in events if e["type"] == "line"]
    assert not any(line.startswith("sent 1/") for line in lines)   # code 1 failed
    assert any(line.startswith("failed 1/") for line in lines)
    assert any(line.startswith("sent 2/") for line in lines)
    tool.deinit(ctx)


def test_region_all_has_no_duplicate_waveforms():
    from tools.ir.tvbgone import _REGION_COUNTS, _codes_for_region
    codes = _codes_for_region("ALL")
    assert len(codes) == _REGION_COUNTS["ALL"]
    assert len({(c["freq"], c["data"]) for c in codes}) == len(codes)
    assert len(codes) < len(_codes_for_region("NA")) + len(_codes_for_region("EU"))


def test_describe_error_keeps_errno_name_and_path():
    from tools.ir.tvbgone import _describe_error
    assert _describe_error(OSError(errno.EFAULT, "Bad address")) == "EFAULT: Bad address"
    assert _describe_error(FileNotFoundError(errno.ENOENT, "No such file or directory", "/dev/lirc0")) \
        == "ENOENT: No such file or directory (/dev/lirc0)"
    assert _describe_error(ValueError("empty IR pattern")) == "empty IR pattern"


def test_render_error_wraps_long_message(tool):
    tool._state = "error"
    tool._error = "ENOENT: No such file or directory (/dev/lirc0) — IR transmitter not found on this board"
    tool._total, tool._sent = 276, 12
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)


def test_render_done_with_failures(tool):
    tool._state = "done"
    tool._total, tool._sent, tool._failed = 7, 6, 1
    tool._error = "EINVAL: Invalid argument"
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)


def test_long_gap_code_is_sent_in_parts_with_exact_wait(tool, monkeypatch):
    import tools.ir.tvbgone as tv
    monkeypatch.setattr(tv, "_GAP_S", 0.001)
    from tools.ir._encoders import timings_to_bytes
    code = {"name": "X_000", "freq": 38000, "duty": 0.33,
            "data": timings_to_bytes([9000, 4500, 560, 65535, 9000, 560]),
            "parts": [(timings_to_bytes([9000, 4500, 560]), 80000), (timings_to_bytes([9000, 560]), 0)]}
    monkeypatch.setattr(tv, "_codes_for_brand", lambda b: [code])
    calls: list[tuple[bytes, int, float]] = []
    ctx = _fake_ctx(lambda d, f, duty=None: calls.append((d, f, duty)))
    tool.init(ctx)
    events = []
    t0 = time.monotonic()
    tool.cli_run(ctx, {"brand": "X"}, events.append, lambda: False)
    assert time.monotonic() - t0 >= 0.08
    assert [c[0] for c in calls] == [p[0] for p in code["parts"]]
    assert all(c[1] == 38000 and c[2] == 0.33 for c in calls)
    assert next(e for e in events if e["type"] == "result")["data"]["sent"] == 1
    tool.deinit(ctx)


def test_cancel_during_long_gap_stops_before_next_part(tool, monkeypatch):
    import tools.ir.tvbgone as tv
    from tools.ir._encoders import timings_to_bytes
    code = {"name": "X_000", "freq": 38000, "data": b"\x00\x01",
            "parts": [(timings_to_bytes([9000]), 2_000_000), (timings_to_bytes([9000]), 0)]}
    monkeypatch.setattr(tv, "_codes_for_brand", lambda b: [code])
    calls = []
    ctx = _fake_ctx(lambda d, f, duty=None: calls.append(d))
    tool.init(ctx)
    tool._focus.select(1)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: len(calls) == 1)
    t0 = time.monotonic()
    tool.on_key(ctx, "BACK")
    time.sleep(0.15)
    assert len(calls) == 1 and tool._state == "idle"
    assert time.monotonic() - t0 < 1.0
    tool.deinit(ctx)
