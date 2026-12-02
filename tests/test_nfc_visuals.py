"""Visual layer of the NFC tools: every state renders and looks different from
the others (issue #206). No hardware."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from pixie.render_target import MockRenderTarget
from pixie.tokens import BG_PRIMARY
from pixie.widgets import CardGlyph
from tools.nfc import _visuals as v


def _shot(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)
    return img.tobytes()


def _wait_for(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def test_card_glyph_paints_and_found_differs():
    a, b = MockRenderTarget(80, 50), MockRenderTarget(80, 50)
    for rt in (a, b):
        rt.rectangle([(0, 0), (80, 50)], fill=BG_PRIMARY)
    CardGlyph(found=False).render(a, a.image, (4, 4, 72, 42))
    CardGlyph(found=True).render(b, b.image, (4, 4, 72, 42))
    assert a.image.tobytes() != b.image.tobytes()


def test_card_glyph_tolerates_tiny_rect():
    rt = MockRenderTarget(10, 10)
    CardGlyph().render(rt, rt.image, (0, 0, 4, 4))


@pytest.mark.parametrize("error,headline", [
    ("no ISO-DEP tag found", "No tag found"),
    ("not an EMV card (PPSE not answered)", "Not a bank card"),
    ("tag is read-only", "Tag is locked"),
    ("boom", "Something went wrong"),
])
def test_error_tips_say_what_to_do(error, headline):
    h, tips = v.error_tips(error)
    assert h == headline and tips


# ------------------------------ emv_read ------------------------------------

def test_emv_states_all_differ(ctx):
    from tools.nfc.emv_read import EmvReadTool
    t = EmvReadTool()
    t.init(ctx)
    assert _wait_for(lambda: t._detail is not None)
    summary = _shot(t)
    t.on_key(ctx, "DOWN")
    details = _shot(t)
    t.on_key(ctx, "BACK")
    assert _shot(t) == summary          # BACK in the fields returns to the summary
    t.on_key(ctx, "OK")                  # save feedback shows on the summary
    saved = _shot(t)
    t.on_key(ctx, "BACK")
    idle = _shot(t)
    t._error = "no ISO-DEP tag found"
    error = _shot(t)
    t._error = None
    t._reading = True
    t._found = None
    waiting = _shot(t)
    t._found = {"uid": "x"}
    reading = _shot(t)
    shots = [summary, details, saved, idle, error, waiting, reading]
    assert len({bytes(s) for s in shots}) >= 6
    t.deinit(ctx)


# ---------------------------------- nfc -------------------------------------

def test_nfc_read_waiting_detected_and_error_differ(ctx):
    # `_render_read` has exactly three states -- Read acts on the first tag
    # it sees and jumps straight to read_detail instead of building a
    # browsable list (issue #224 follow-up), so there is no fourth "table"
    # state to render here. A `_read_tags` attribute used to be set in this
    # test for a since-removed "table" case; `_render_read` never read it,
    # and that old assertion only ever passed because the animated card/
    # radar's time-based phase made two renders a moment apart differ by
    # chance (found when round 32's static card -- no animation -- removed
    # that chance difference, 2026-12-02). `_read_detected` ("Don't move")
    # was added the same round: on_detected now fires once anticollision/
    # SELECT succeeds, before the slower per-page reads.
    from tools.nfc.nfc import NfcTool
    t = NfcTool()
    t.init(ctx)
    t._screen = "read"
    waiting = _shot(t)
    t._read_detected = True
    detected = _shot(t)
    t._read_detected = False
    t._read_error = "no tag found"
    error = _shot(t)
    assert len({waiting, detected, error}) == 3
    t.deinit(ctx)


# ------------------------------ nfc_apdu ------------------------------------

def test_apdu_states_differ(ctx):
    from tools.nfc.nfc_apdu import NfcApduTool
    t = NfcApduTool()
    t._ctx = ctx
    t._started = time.monotonic()
    waiting = _shot(t)
    t._error = "no ISO-DEP tag found"
    error = _shot(t)
    t._error = None
    t._selected = {"uid": "04:AA", "sak": 0x20, "ats": b""}
    session = _shot(t)
    t._replied = True
    replied = _shot(t)
    t._busy = True
    busy = _shot(t)
    assert len({waiting, error, session, replied, busy}) == 5


# ------------------------------- nfc (write) --------------------------------

def test_nfc_write_states_differ(ctx):
    from tools.nfc.nfc import NfcTool
    t = NfcTool()
    t.init(ctx)
    t._screen = "write"
    build = _shot(t)
    t._writing = True
    t._write_step = 1
    t._write_started = time.monotonic()
    waiting = _shot(t)
    t._writing = False
    t._write_step = 2
    t._write_outcome = ("ok", "UID 04:AA")
    done = _shot(t)
    t._write_outcome = ("error", "no tag found")
    error = _shot(t)
    assert len({build, waiting, done, error}) == 4
    t.deinit(ctx)


def test_nfc_write_ok_after_error_retries_and_after_success_returns_to_build(ctx):
    from tools.nfc.nfc import NfcTool
    t = NfcTool()
    t.init(ctx)
    t._screen = "write"
    t._write_step = 2
    t._write_outcome = ("ok", "UID 04:AA")
    t.on_key(ctx, "OK")
    assert t._write_outcome is None and t._write_step == 0
    t._write_step = 2
    t._write_outcome = ("error", "no tag found")
    t.on_key(ctx, "OK")
    assert t._write_outcome is None and t._write_step == 0
    t.deinit(ctx)
