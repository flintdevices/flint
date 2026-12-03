import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
from types import SimpleNamespace

import pytest
from PIL import Image

from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from pixie.keys import KEY1, KEY2


def _fake_ctx(send):
    return SimpleNamespace(hal=SimpleNamespace(ir_send=send))


@pytest.fixture
def tool():
    from tools.ir.ir_remote import IrRemoteTool
    return IrRemoteTool()


def _wait_for(pred, timeout=3.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.005)
    return False


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("ir_remote")
    assert t is not None
    assert t.name
    assert t.category


def test_render_does_not_raise(tool):
    tool.init(SimpleNamespace(hal=SimpleNamespace()))
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)


def _enter_tv_power_pad(tool, ctx):
    from tools.ir import _universal as universal
    tool.init(ctx)
    cat = next(c for c in universal.CATEGORIES if c.id == "tv")
    tool._uni_select(universal.CATEGORIES.index(cat))
    tool._pad.focus = "Power"
    tool.on_key(ctx, "OK")   # start the blast


@pytest.fixture
def fast_gap(monkeypatch):
    import tools.ir.ir_remote as ir
    monkeypatch.setattr(ir, "_GAP_S", 0.02)
    return ir


def test_key1_starts_blast_mirroring_ok(tool):
    from tools.ir import _universal as universal
    ctx = _fake_ctx(lambda d, f, duty=None: None)
    tool.init(ctx)
    cat = next(c for c in universal.CATEGORIES if c.id == "tv")
    tool._uni_select(universal.CATEGORIES.index(cat))
    tool._pad.focus = "Power"
    tool.on_key(ctx, KEY1)
    assert tool._blast["state"] in ("running", "done", "error")
    tool.deinit(ctx)


def test_key1_pauses_a_running_blast(tool, fast_gap):
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: len(sent) >= 2)
    tool.on_key(ctx, KEY1)
    assert tool._blast["state"] == "paused"
    tool.deinit(ctx)


def test_key2_sends_focused_code_while_paused(tool, monkeypatch):
    import tools.ir.ir_remote as ir
    monkeypatch.setattr(ir, "_GAP_S", 1.0)
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: len(sent) >= 1)
    tool.on_key(ctx, "OK")   # pause
    before = len(sent)
    tool.on_key(ctx, KEY2)  # send (mirrors OK)
    assert _wait_for(lambda: len(sent) == before + 1)
    tool.deinit(ctx)


def test_ok_pauses_a_running_blast(tool, fast_gap):
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: len(sent) >= 2)
    tool.on_key(ctx, "OK")
    assert tool._blast["state"] == "paused"
    frozen = len(sent)
    time.sleep(0.1)
    assert len(sent) == frozen   # worker is idle, not still blasting
    tool.deinit(ctx)


def test_paused_arrows_move_focus_without_sending(tool, fast_gap):
    ctx = _fake_ctx(lambda d, f, duty=None: None)
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: tool._blast["i"] >= 1)
    tool.on_key(ctx, "OK")   # pause
    assert tool._blast["state"] == "paused"
    start = tool._blast["focus"]
    tool.on_key(ctx, "RIGHT")
    assert tool._blast["focus"] == min(tool._blast["n"] - 1, start + 1)
    tool.on_key(ctx, "LEFT")
    assert tool._blast["focus"] == start
    tool.deinit(ctx)


def test_paused_ok_sends_only_the_focused_code(tool, monkeypatch):
    import tools.ir.ir_remote as ir
    monkeypatch.setattr(ir, "_GAP_S", 1.0)   # keep the worker from auto-advancing mid-test
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: len(sent) >= 1)
    tool.on_key(ctx, "OK")   # pause
    assert tool._blast["state"] == "paused"
    tool.on_key(ctx, "RIGHT")   # focus moves ahead of the auto cursor
    focused_code = tool._blast["codes"][tool._blast["focus"]]
    before = len(sent)
    tool.on_key(ctx, "OK")      # manual send of the focused code
    assert _wait_for(lambda: len(sent) == before + 1)
    assert sent[-1] == focused_code["data"]
    assert tool._blast["state"] == "paused"   # still paused, auto cursor untouched
    tool.deinit(ctx)


def test_key1_resumes_blast_from_focus(tool, fast_gap):
    ctx = _fake_ctx(lambda d, f, duty=None: None)
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: tool._blast["i"] >= 1)
    tool.on_key(ctx, "OK")   # pause
    for _ in range(5):
        tool.on_key(ctx, "RIGHT")
    jumped_to = tool._blast["focus"]
    tool.on_key(ctx, KEY1)   # resume
    assert tool._blast["state"] == "running"
    assert _wait_for(lambda: tool._blast["i"] > jumped_to)
    tool.deinit(ctx)


def test_back_while_paused_cancels(tool, fast_gap):
    ctx = _fake_ctx(lambda d, f, duty=None: None)
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: tool._blast["i"] >= 1)
    tool.on_key(ctx, "OK")   # pause
    tool.on_key(ctx, "BACK")
    assert tool._blast["state"] == "stopped"
    tool.deinit(ctx)


def test_paused_manual_send_sets_sent_at_for_feedback(tool, monkeypatch):
    import tools.ir.ir_remote as ir
    monkeypatch.setattr(ir, "_GAP_S", 1.0)
    sent = []
    ctx = _fake_ctx(lambda d, f, duty=None: sent.append(d))
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: len(sent) >= 1)
    tool.on_key(ctx, "OK")   # pause
    before = len(sent)
    tool.on_key(ctx, "OK")   # manual send
    assert _wait_for(lambda: len(sent) == before + 1)
    assert _wait_for(lambda: tool._blast.get("sent_at") is not None)
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)   # must not raise while showing "Sent!"
    tool.deinit(ctx)


def test_render_paused_state_does_not_raise(tool, fast_gap):
    ctx = _fake_ctx(lambda d, f, duty=None: None)
    _enter_tv_power_pad(tool, ctx)
    assert _wait_for(lambda: tool._blast["i"] >= 1)
    tool.on_key(ctx, "OK")
    assert tool._blast["state"] == "paused"
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)
    tool.deinit(ctx)
