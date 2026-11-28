"""Visual layer of the IR tools: each state renders, differs from the others, and
the IR Remote flow (learn -> save -> send) works against the mock HAL."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time

import pytest
from PIL import Image, ImageChops

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from tools.ir._remotes import RemoteStore
from tools.ir._visuals import durations_of, signal_detail
from tools.ir.ir_remote import IrRemoteTool
from tools.ir.tvbgone import TvBGoneTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _shot(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img, 1), img)
    return img


def _differs(a, b):
    return ImageChops.difference(a, b).getbbox() is not None


def _wait(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


# ------------------------------ helpers ------------------------------------

def test_durations_alternate_signs_and_skip_zero():
    assert durations_of(b"\x00\x10\x00\x20\x00\x30") == [16, -32, 48]


def test_signal_detail_mentions_pulses_and_carrier():
    text = signal_detail(b"\x03\xe8\x03\xe8", 38000)
    assert "38 kHz" in text and "2 pulses" in text and "2 ms" in text


# ------------------------------ tv-b-gone ----------------------------------

def test_tvbgone_states_all_render_and_differ(ctx):
    t = TvBGoneTool()
    t.init(ctx)
    shots = {"idle": _shot(t)}
    t._cur_data = b"\x01\x00\x01\x00\x01\x00"
    t._total, t._index, t._cur_name = 10, 3, "Sony_001"
    t._state = "running"
    shots["running"] = _shot(t)
    t._state = "paused"
    shots["paused"] = _shot(t)
    t._state, t._sent, t._failed = "done", 10, 0
    shots["done"] = _shot(t)
    t._failed, t._error = 2, "ENODEV: no such device"
    shots["done_errors"] = _shot(t)
    t._state = "error"
    shots["error"] = _shot(t)
    names = list(shots)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert _differs(shots[a], shots[b]), f"{a} and {b} look identical"


def test_tvbgone_running_animates_with_clock(ctx, monkeypatch):
    t = TvBGoneTool()
    t.init(ctx)
    t._state, t._total, t._cur_data = "running", 5, b"\x01\x00\x01\x00"
    monkeypatch.setattr("tools.ir._visuals.time.monotonic", lambda: 0.0)
    a = _shot(t)
    monkeypatch.setattr("tools.ir._visuals.time.monotonic", lambda: 0.4)
    b = _shot(t)
    assert _differs(a, b)


# ------------------------------ ir remote ----------------------------------

def _tool(ctx):
    t = IrRemoteTool()
    t.init(ctx)
    return t


def _type(t, ctx, text):
    for ch in text:
        t.on_key(ctx, ch)


def test_remote_registered_and_init_fast(ctx):
    from flint.core.registry import Registry
    reg = Registry()
    reg.discover("tools")
    assert reg.get("ir_remote") is not None
    t = IrRemoteTool()
    start = time.perf_counter()
    t.init(ctx)
    assert time.perf_counter() - start < 0.016
    t.deinit(ctx)
    t.deinit(ctx)


def test_remote_learn_save_send_flow(ctx, monkeypatch):
    sent = []
    monkeypatch.setattr(ctx.hal, "ir_send", lambda d, f=38000, duty=None: sent.append((d, f)),
                        raising=False)
    monkeypatch.setattr(ctx.hal, "ir_receive",
                        lambda timeout: {"freq": 38000, "data": b"\x00\x23\x00\xff\x00\x23"},
                        raising=False)
    RemoteStore(ctx.hal, ctx)._save({})
    t = _tool(ctx)
    assert t._screen == "menu"
    t.on_key(ctx, "OK")                       # "+ New remote"
    assert t._screen == "name_remote"
    _type(t, ctx, "TV")
    t.on_key(ctx, "OK")
    assert t._screen == "learn"
    assert _wait(lambda: not t._listening)
    assert t._captured is not None
    t.on_key(ctx, "OK")                       # name the button
    assert t._screen == "name_button"
    t.on_key(ctx, "OK")                       # keep default name
    assert t._screen == "remote"
    assert [b["name"] for b in t._buttons()] == ["Button 1"]
    t.on_key(ctx, "OK")                       # send
    assert _wait(lambda: bool(sent))
    assert sent[0] == (b"\x00\x23\x00\xff\x00\x23", 38000)
    # persisted: a fresh tool sees it
    assert RemoteStore(ctx.hal, ctx).remote_names() == ["TV"]


def test_remote_each_screen_renders_and_differs(ctx, monkeypatch):
    gate = threading.Event()

    def slow_receive(timeout):
        gate.wait(2)
        return None

    monkeypatch.setattr(ctx.hal, "ir_receive", slow_receive, raising=False)
    RemoteStore(ctx.hal, ctx)._save({})
    t = _tool(ctx)
    shots = {"menu_empty": _shot(t)}
    t.on_key(ctx, "OK")
    shots["name_remote"] = _shot(t)
    _type(t, ctx, "TV")
    t.on_key(ctx, "OK")
    shots["listening"] = _shot(t)
    gate.set()
    assert _wait(lambda: not t._listening)
    shots["nothing_heard"] = _shot(t)
    t._captured = {"freq": 38000, "data": b"\x01\x00\x01\x00\x01\x00"}
    t._error = None
    shots["captured"] = _shot(t)
    names = list(shots)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert _differs(shots[a], shots[b]), f"{a} and {b} look identical"


def test_remote_delete_button_and_remote(ctx):
    store = RemoteStore(ctx.hal, ctx)
    store._save({})
    store.add_button("Fan", "Power", 38000, b"\x00\x10\x00\x10")
    store.add_button("Fan", "Speed", 38000, b"\x00\x20\x00\x20")
    t = _tool(ctx)
    t.on_key(ctx, "OK")                       # open Fan
    assert t._screen == "remote"
    t.on_key(ctx, "F2")
    t.on_key(ctx, "OK")                       # confirm
    assert [b["name"] for b in store.buttons("Fan")] == ["Speed"]
    t.on_key(ctx, "BACK")
    t.on_key(ctx, "F2")
    t.on_key(ctx, "OK")
    assert store.remote_names() == []


def test_store_ignores_corrupt_entries(ctx):
    ctx.hal.storage_set(ctx, "ir_remote", "remotes", "not json")
    assert RemoteStore(ctx.hal, ctx).load() == {}
    ctx.hal.storage_set(ctx, "ir_remote", "remotes",
                        '{"A": [{"name": "x", "freq": 38000, "data": "zz"}]}')
    assert RemoteStore(ctx.hal, ctx).load() == {"A": []}


def test_store_replaces_same_named_button(ctx):
    store = RemoteStore(ctx.hal, ctx)
    store._save({})
    store.add_button("R", "Power", 38000, b"\x00\x10")
    store.add_button("R", "power", 36000, b"\x00\x20")
    assert len(store.buttons("R")) == 1 and store.buttons("R")[0]["freq"] == 36000
