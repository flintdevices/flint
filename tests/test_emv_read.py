import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.hal.mock.nfc import _emv_response


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.nfc.emv_read import EmvReadTool
    return EmvReadTool()


def _wait_for(cond, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


def _render(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)


# ---------------------------------------------------------------------------
# Tool contract
# ---------------------------------------------------------------------------

def test_emv_read_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("emv_read")
    assert t is not None
    assert t.name
    assert t.category == "NFC"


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


def test_deinit_without_init_does_not_raise(tool, ctx):
    tool.deinit(ctx)


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
    _render(tool)
    tool.deinit(ctx)


def test_render_with_theme_does_not_raise(tool, ctx):
    from flint.ui.theme import Theme
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img, theme=Theme())
    tool.deinit(ctx)


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Read flow against the mock ISO-DEP/EMV tag
# ---------------------------------------------------------------------------

def test_read_succeeds_against_the_mock_card(tool, ctx):
    tool.init(ctx)
    assert _wait_for(lambda: tool._result is not None)
    assert tool._result.pan.replace(" ", "") == "4761739412345678"
    assert tool._detail is not None
    tool.deinit(ctx)


def test_render_after_a_successful_read_does_not_raise(tool, ctx):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    _render(tool)
    tool.deinit(ctx)


def test_detail_fields_show_masked_pan_not_the_full_number(tool, ctx):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    values = {f.label: f.value for f in tool._detail._fields}
    assert values["PAN"] == "476173 **** 5678"
    tool.deinit(ctx)


class _NoTagHAL:
    def nfc_apdu_select(self, timeout_s=8.0):
        return None

    def nfc_apdu_close(self):
        pass


def test_no_tag_sets_an_error(tool):
    ctx = FlintContext(hal=_NoTagHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._error is not None)
    assert "no ISO-DEP tag" in tool._error
    _render(tool)  # error state must render without crashing
    tool.deinit(ctx)


class _NonEmvHAL:
    def nfc_apdu_select(self, timeout_s=8.0):
        return {"uid": "04:AA", "type": "NFC-A", "atqa": "03:44", "sak": 0x20, "ats": b"\x02"}

    def nfc_apdu_transceive(self, apdu, timeout_s=3.0):
        return b"\x6A\x82"  # not found -> PPSE fails

    def nfc_apdu_close(self):
        pass


def test_non_emv_card_sets_an_error(tool):
    ctx = FlintContext(hal=_NonEmvHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._error is not None)
    assert "not an EMV card" in tool._error
    tool.deinit(ctx)


def test_apdu_session_is_always_closed_even_on_success():
    closed = []

    class _ClosingHAL:
        def nfc_apdu_select(self, timeout_s=8.0):
            return {"uid": "04:AA", "type": "NFC-A", "atqa": "03:44", "sak": 0x20, "ats": b"\x02"}

        def nfc_apdu_transceive(self, apdu, timeout_s=3.0):
            return _emv_response(bytes(apdu))

        def nfc_apdu_close(self):
            closed.append(1)

    from tools.nfc.emv_read import EmvReadTool
    tool = EmvReadTool()
    ctx = FlintContext(hal=_ClosingHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._result is not None)
    assert closed
    tool.deinit(ctx)


def test_deinit_swallows_a_close_failure(tool):
    class _HAL:
        def nfc_apdu_select(self, timeout_s=8.0):
            return None

        def nfc_apdu_close(self):
            raise OSError("SPI xfer failed")

    ctx = FlintContext(hal=_HAL())
    tool.init(ctx)
    tool.deinit(ctx)  # must not raise


def test_double_ok_does_not_start_a_second_read(tool):
    calls = []

    class _SlowHAL:
        def nfc_apdu_select(self, timeout_s=8.0):
            calls.append(1)
            time.sleep(0.2)
            return None

        def nfc_apdu_close(self):
            pass

    ctx = FlintContext(hal=_SlowHAL())
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # a read is already running from init(); must be a no-op
    _wait_for(lambda: not tool._reading)
    assert len(calls) == 1
    tool.deinit(ctx)


def test_ok_retries_after_a_failure(tool):
    class _CountingNoTagHAL(_NoTagHAL):
        def __init__(self):
            self.calls = 0

        def nfc_apdu_select(self, timeout_s=8.0):
            self.calls += 1
            return None

    hal = _CountingNoTagHAL()
    ctx = FlintContext(hal=hal)
    tool.init(ctx)
    assert _wait_for(lambda: tool._error is not None)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: hal.calls >= 2)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Detail navigation and save
# ---------------------------------------------------------------------------

def test_back_in_details_returns_to_the_status_screen(tool, ctx):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    assert tool.on_key(ctx, "BACK") is None
    assert tool._detail is None
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


@pytest.fixture
def loot(monkeypatch, tmp_path):
    import tools.nfc.emv_read as mod
    from tools.nfc._library import Library
    lib = Library(user_root=tmp_path / "nfc")
    monkeypatch.setattr(mod, "_library", lambda: lib)
    return lib


def test_ok_in_details_saves_full_unmasked_data(tool, ctx, loot):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    tool.on_key(ctx, "OK")
    saved = loot.listing()
    assert len(saved) == 1
    nfc_file = loot.open(saved[0])
    assert nfc_file.is_emv_extension is True
    # Full PAN in the file, masked only on screen.
    assert nfc_file.get("PAN") == "4761 7394 1234 5678"
    assert nfc_file.get("Cardholder") == "TEST CARDHOLDER"
    tool.deinit(ctx)


def test_saved_file_is_private(tool, ctx, loot):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    tool.on_key(ctx, "OK")
    (name,) = loot.listing()
    path = loot.resolve(name)
    assert (path.stat().st_mode & 0o777) == 0o600
    tool.deinit(ctx)


def test_save_confirms_on_screen(tool, ctx, loot):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    tool.on_key(ctx, "OK")
    values = {f.label: f.value for f in tool._detail._fields}
    assert values["SAVED"]


def test_save_failure_is_shown_not_raised(tool, ctx, monkeypatch, tmp_path):
    import tools.nfc.emv_read as mod
    from tools.nfc._library import Library
    blocker = tmp_path / "file"
    blocker.write_text("x")
    lib = Library(user_root=blocker / "nfc")  # mkdir under a file must fail
    monkeypatch.setattr(mod, "_library", lambda: lib)
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    tool.on_key(ctx, "OK")
    values = {f.label: f.value for f in tool._detail._fields}
    assert values["SAVE"].startswith("ERR")


# ---------------------------------------------------------------------------
# CLI support (Track 2)
# ---------------------------------------------------------------------------

def test_cli_run_reads_the_mock_card(tool, ctx):
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["pan"] == "4761 7394 1234 5678"
    assert result["data"]["name"] == "TEST CARDHOLDER"


def test_cli_run_reports_no_tag(tool):
    events = []
    tool.cli_run(FlintContext(hal=_NoTagHAL()), {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["pan"] is None


class _ExplodingHAL:
    """Selects a card fine, then the ISO-DEP exchange raises (as a real HAL
    does when the card never completes a chained response)."""

    def __init__(self):
        self.closed = False

    def nfc_apdu_select(self, timeout_s=8.0):
        return {"uid": "5C:12:97:74", "type": "NFC-A", "atqa": "04:00", "sak": 0x20, "ats": b"\x06\x75"}

    def nfc_apdu_transceive(self, apdu, timeout_s=3.0):
        raise RuntimeError("ISO-DEP exchange did not complete within 20s")

    def nfc_apdu_close(self):
        self.closed = True


def test_cli_run_reports_a_hal_exception_as_an_error_not_a_traceback(tool):
    hal = _ExplodingHAL()
    events = []
    tool.cli_run(FlintContext(hal=hal), {}, events.append, lambda: False)  # must not raise
    assert any(e["type"] == "line" and "ISO-DEP exchange did not complete" in e["text"] for e in events)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["pan"] is None
    assert hal.closed, "the ISO-DEP session must still be closed"


# ---------------------------------------------------------------------------
# UID always shown, diagnostics surfaced when no PAN (issue #67 follow-up,
# 2026-09-26: a real card only showed APP + STATUS, no way to tell why)
# ---------------------------------------------------------------------------

def test_detail_shows_the_uid_even_when_a_pan_is_read(tool, ctx):
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    values = {f.label: f.value for f in tool._detail._fields}
    assert values["UID"] == "04:11:22:33:44:55:66"


class _AppOnlyHAL:
    """Selects fine, PPSE lists an app, but GPO is rejected -- the exact
    real-hardware symptom (APP + STATUS only, no PAN, no way to tell why)."""

    def nfc_apdu_select(self, timeout_s=8.0):
        return {"uid": "04:AA:BB:CC", "type": "NFC-A", "atqa": "03:44", "sak": 0x20, "ats": b"\x02"}

    def nfc_apdu_transceive(self, apdu, timeout_s=3.0):
        apdu = bytes(apdu)
        if apdu[:2] == bytes.fromhex("00a4") and b"2PAY.SYS.DDF01" in apdu:
            aid_tlv = bytes([0x4F, 0x07]) + bytes.fromhex("A0000000031010")
            app_tpl = bytes([0x61, len(aid_tlv)]) + aid_tlv
            return bytes([0x6F, len(app_tpl)]) + app_tpl + b"\x90\x00"
        if apdu[:4] == bytes.fromhex("00a40400"):
            fci = bytes([0x50, 0x04]) + b"TEST"
            return bytes([0x6F, len(fci)]) + fci + b"\x90\x00"
        return b"\x6A\x82"  # GPO (and everything else) rejected

    def nfc_apdu_close(self):
        pass


def test_detail_shows_uid_and_why_when_the_app_selects_but_gpo_is_rejected(tool):
    ctx = FlintContext(hal=_AppOnlyHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._detail is not None)
    values = {f.label: f.value for f in tool._detail._fields}
    assert values["UID"] == "04:AA:BB:CC"
    assert values["STATUS"] == "app selected, no PAN read"
    assert "GPO" in values["WHY"] and "6A82" in values["WHY"]


def test_cli_run_reports_the_uid_and_diagnostics_when_no_pan(tool):
    events = []
    tool.cli_run(FlintContext(hal=_AppOnlyHAL()), {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["uid"] == "04:AA:BB:CC"
    assert result["data"]["pan"] == ""
    assert any("GPO" in d for d in result["data"]["diagnostics"])
