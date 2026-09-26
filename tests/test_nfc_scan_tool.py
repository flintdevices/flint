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
    tool.deinit(ctx)  # stop the auto-started listener before injecting state
    tool._state = "scanning"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_scan_render_results(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)  # stop the auto-started listener before injecting state
    tool._state = "results"
    tool._tags = [
        {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8},
        {"uid": "E0:04:01:23:45:67:89:AB", "type": "NFC-V", "atqa": None, "sak": None},
    ]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_scan_render_results_with_ndef(tool, ctx):
    """Issue #65: tags with NDEF content (from the native Type2 read) must
    render without crashing."""
    tool.init(ctx)
    tool.deinit(ctx)  # stop the auto-started listener before injecting state
    tool._state = "results"
    tool._tags = [
        {
            "uid": "04:81:B9:52", "type": "NFC-A", "atqa": "00:44", "sak": 0,
            "ndef": {"supported": True, "readable": True, "capacity": 48, "message": b"https://flint.dev"},
        },
    ]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# NDEF summary decoding (issue #65)
# ---------------------------------------------------------------------------

def test_ndef_summary_no_ndef_key():
    from tools.nfc.nfc_scan import _ndef_summary
    assert _ndef_summary({"type": "NFC-A"}) == "-"


def test_ndef_summary_unsupported():
    from tools.nfc.nfc_scan import _ndef_summary
    assert _ndef_summary({"ndef": None}) == "-"


def test_ndef_summary_empty_message():
    from tools.nfc.nfc_scan import _ndef_summary
    tag = {"ndef": {"supported": True, "readable": True, "capacity": 48, "message": None}}
    assert _ndef_summary(tag) == "empty"


def test_ndef_summary_locked():
    from tools.nfc.nfc_scan import _ndef_summary
    tag = {"ndef": {"supported": True, "readable": False, "capacity": 48, "message": None}}
    assert _ndef_summary(tag) == "locked"


def test_ndef_summary_decodes_https_uri():
    from tools.nfc.nfc_scan import _ndef_summary
    # TNF=well-known, SR, type_len=1, payload_len=10, type='U', payload=[0x04, "flint.dev"]
    payload = bytes([0x04]) + b"flint.dev"
    message = bytes([0xD1, 0x01, len(payload), ord("U")]) + payload
    tag = {"ndef": {"supported": True, "readable": True, "capacity": 48, "message": message}}
    assert _ndef_summary(tag) == "https://flint.dev"


def test_ndef_summary_decodes_text_record():
    from tools.nfc.nfc_scan import _ndef_summary
    payload = bytes([0x02]) + b"en" + b"Hi"
    message = bytes([0xD1, 0x01, len(payload), ord("T")]) + payload
    tag = {"ndef": {"supported": True, "readable": True, "capacity": 48, "message": message}}
    assert _ndef_summary(tag) == "Hi"


def test_ndef_summary_falls_back_to_byte_count_for_unknown_type():
    from tools.nfc.nfc_scan import _ndef_summary
    payload = bytes(range(5))
    message = bytes([0xD1, 0x03, len(payload)]) + b"abc" + payload
    tag = {"ndef": {"supported": True, "readable": True, "capacity": 48, "message": message}}
    assert _ndef_summary(tag) == f"{len(message)}B"


def test_nfc_scan_key_back_stops(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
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
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert len(result["data"]["tags"]) == 3
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Scan failures must be visible, not an empty screen (issue #65)
# ---------------------------------------------------------------------------

class _FailingScanHAL:
    def nfc_capabilities(self):
        return {"has_nfc": True}

    def nfc_scan(self, timeout_s=3.0):
        raise OSError("SPI xfer failed")


def _run_scan_and_wait(tool):
    """init() starts listening on its own; wait for the listener to give up."""
    deadline = time.monotonic() + 2.0
    while tool._state == "scanning" and time.monotonic() < deadline:
        time.sleep(0.01)


def _render_pixels(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)
    return img.tobytes()


def test_nfc_scan_failure_is_logged(tool, caplog):
    tool.init(FlintContext(hal=_FailingScanHAL()))
    with caplog.at_level("ERROR"):
        _run_scan_and_wait(tool)
    assert "SPI xfer failed" in caplog.text
    tool.deinit(tool._ctx)


def test_nfc_scan_failure_is_rendered(tool):
    tool.init(FlintContext(hal=_FailingScanHAL()))
    _run_scan_and_wait(tool)
    assert tool._error == "SPI xfer failed"
    with_error = _render_pixels(tool)
    tool._error = None
    assert with_error != _render_pixels(tool), "error must change what is drawn"
    tool.deinit(tool._ctx)


class _NoHardwareHAL:
    def __init__(self, caps):
        self._caps = caps

    def nfc_capabilities(self):
        return self._caps

    def nfc_scan(self, timeout_s=3.0):
        raise AssertionError("scan must not run without hardware")


def test_nfc_scan_reports_capability_error_reason(tool):
    reason = "/dev/spidev0.2 needs the 'spi0-spidev2-gpio22-overlay' overlay"
    tool.init(FlintContext(hal=_NoHardwareHAL({"has_nfc": False, "protocols": [], "error": reason})))
    _run_scan_and_wait(tool)
    assert tool._error == reason
    tool.deinit(tool._ctx)


def test_nfc_scan_falls_back_to_generic_message_without_reason(tool):
    tool.init(FlintContext(hal=_NoHardwareHAL({"has_nfc": False, "protocols": []})))
    _run_scan_and_wait(tool)
    assert tool._error == "No NFC hardware detected"
    tool.deinit(tool._ctx)


# ---------------------------------------------------------------------------
# Continuous listening: no OK needed, the table grows as new tags appear
# ---------------------------------------------------------------------------

def _tag(uid, sak=8):
    return {"uid": uid, "type": "NFC-A", "atqa": "00:04", "sak": sak}


class _ScriptedHAL:
    """nfc_scan() returns the next scripted result each call (the last one repeats)."""

    def __init__(self, script):
        self._script = list(script)
        self.scan_calls = 0

    def nfc_capabilities(self):
        return {"has_nfc": True, "protocols": ["NFC-A"]}

    def nfc_scan(self, timeout_s=3.0):
        i = min(self.scan_calls, len(self._script) - 1)
        self.scan_calls += 1
        time.sleep(0.005)
        return [dict(t) for t in self._script[i]]


def _wait_for(cond, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture(autouse=True)
def _fast_polling(monkeypatch):
    import tools.nfc.nfc_scan as mod
    monkeypatch.setattr(mod, "_POLL_PAUSE_S", 0.01)


def test_nfc_scan_starts_listening_on_init_without_a_key(tool):
    hal = _ScriptedHAL([[_tag("04:AA")]])
    tool.init(FlintContext(hal=hal))
    assert tool._state == "scanning"
    assert _wait_for(lambda: [t["uid"] for t in tool._tags] == ["04:AA"])
    tool.deinit(tool._ctx)


def test_nfc_scan_adds_only_new_tags_to_the_table(tool):
    hal = _ScriptedHAL([[], [_tag("04:AA")], [_tag("04:AA")], [_tag("04:AA"), _tag("04:BB")]])
    tool.init(FlintContext(hal=hal))
    assert _wait_for(lambda: len(tool._tags) == 2)
    time.sleep(0.05)  # further polls of the same tags must not duplicate rows
    assert [t["uid"] for t in tool._tags] == ["04:AA", "04:BB"]
    tool.deinit(tool._ctx)


def test_nfc_scan_ok_clears_and_a_present_tag_is_read_again(tool):
    hal = _ScriptedHAL([[_tag("04:AA")]])
    tool.init(FlintContext(hal=hal))
    assert _wait_for(lambda: len(tool._tags) == 1)
    tool.on_key(tool._ctx, "OK")
    assert _wait_for(lambda: len(tool._tags) == 1), "the tag still on the reader must reappear after Clear"
    assert tool._state == "scanning", "Clear must not stop listening"
    tool.deinit(tool._ctx)


def test_nfc_scan_back_stops_polling_the_hal(tool):
    hal = _ScriptedHAL([[]])
    tool.init(FlintContext(hal=hal))
    assert _wait_for(lambda: hal.scan_calls > 2)
    assert tool.on_key(tool._ctx, "BACK") == "BACK"
    tool.deinit(tool._ctx)
    calls = hal.scan_calls
    time.sleep(0.1)
    assert hal.scan_calls == calls, "no HAL scan may run after leaving the screen"
    assert not tool._thread.is_alive()


def test_nfc_scan_deinit_joins_the_listener_and_is_idempotent(tool):
    tool.init(FlintContext(hal=_ScriptedHAL([[]])))
    tool.deinit(tool._ctx)
    assert not tool._thread.is_alive()
    tool.deinit(tool._ctx)


def test_nfc_scan_error_stops_listening_and_ok_retries(tool):
    class Flaky(_ScriptedHAL):
        def nfc_scan(self, timeout_s=3.0):
            self.scan_calls += 1
            if self.scan_calls == 1:
                raise OSError("SPI xfer failed")
            return [_tag("04:AA")]

    hal = Flaky([[]])
    tool.init(FlintContext(hal=hal))
    assert _wait_for(lambda: tool._state == "idle")
    assert tool._error == "SPI xfer failed"
    tool.on_key(tool._ctx, "OK")  # retry
    assert _wait_for(lambda: len(tool._tags) == 1)
    assert tool._error is None
    tool.deinit(tool._ctx)


def test_nfc_scan_render_distinguishes_waiting_from_idle(tool):
    tool.init(FlintContext(hal=_ScriptedHAL([[]])))
    tool.deinit(tool._ctx)
    tool._state = "scanning"
    waiting = _render_pixels(tool)
    tool._state = "idle"
    assert waiting != _render_pixels(tool), "'waiting for a tag' must look different from idle"


def test_nfc_scan_render_shows_rows_as_they_arrive(tool):
    tool.init(FlintContext(hal=_ScriptedHAL([[]])))
    tool.deinit(tool._ctx)
    tool._state = "scanning"
    empty = _render_pixels(tool)
    tool._tags = [_tag("04:AA")]
    assert empty != _render_pixels(tool)


def test_nfc_scan_scrolls_with_up_down(tool):
    tool.init(FlintContext(hal=_ScriptedHAL([[]])))
    tool.deinit(tool._ctx)
    tool._state = "scanning"
    tool._tags = [_tag(f"04:{i:02X}") for i in range(20)]
    bottom = _render_pixels(tool)
    for _ in range(19):
        tool.on_key(tool._ctx, "UP")
    assert bottom != _render_pixels(tool), "UP must scroll the table away from the newest rows"
