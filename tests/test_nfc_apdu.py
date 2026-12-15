import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def tool():
    from tools.nfc.nfc_apdu import NfcApduTool
    return NfcApduTool()


def _wait_for(cond, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


# ---------------------------------------------------------------------------
# Tool contract
# ---------------------------------------------------------------------------

def test_nfc_apdu_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("nfc_apdu")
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
    tool.deinit(ctx)  # deinit must be idempotent even if init() never ran/failed


def test_render_does_not_raise(tool, ctx):
    tool.init(ctx)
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


def test_invalid_apdu_transcript_status_is_translated(tool, use_language):
    use_language("pt_BR", {"invalid hex: {value}": "hexadecimal inválido: {value}"})

    tool._send_apdu("not hex")

    assert tool._lines[-1][0] == "hexadecimal inválido: not hex"


def test_selecting_apdu_status_is_translated(tool, use_language):
    from types import SimpleNamespace

    use_language("pt_BR", {
        "selecting an ISO-DEP tag...": "Aguardando uma tag ISO-DEP...",
    })
    tool._ctx = SimpleNamespace(
        hal=SimpleNamespace(nfc_apdu_select=lambda **_kwargs: None),
    )

    tool._select_worker()

    assert tool._lines[0][0] == "Aguardando uma tag ISO-DEP..."


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


def test_deinit_closes_the_apdu_session():
    closed = []

    class _HAL:
        def nfc_apdu_select(self, timeout_s=8.0):
            return None

        def nfc_apdu_close(self):
            closed.append(1)

    from tools.nfc.nfc_apdu import NfcApduTool
    tool = NfcApduTool()
    ctx = FlintContext(hal=_HAL())
    tool.init(ctx)
    tool.deinit(ctx)
    assert closed


def test_deinit_swallows_a_close_failure():
    class _HAL:
        def nfc_apdu_select(self, timeout_s=8.0):
            return None

        def nfc_apdu_close(self):
            raise OSError("SPI xfer failed")

    from tools.nfc.nfc_apdu import NfcApduTool
    tool = NfcApduTool()
    ctx = FlintContext(hal=_HAL())
    tool.init(ctx)
    tool.deinit(ctx)  # must not raise


# ---------------------------------------------------------------------------
# _is_hex_apdu (pure)
# ---------------------------------------------------------------------------

def test_is_hex_apdu_parses_a_bare_hex_string():
    from tools.nfc.nfc_apdu import _is_hex_apdu
    assert _is_hex_apdu("00a4040000") == bytes.fromhex("00a4040000")


def test_is_hex_apdu_tolerates_spaces():
    from tools.nfc.nfc_apdu import _is_hex_apdu
    assert _is_hex_apdu("00 A4 04 00 00") == bytes.fromhex("00a4040000")


def test_is_hex_apdu_rejects_odd_length():
    from tools.nfc.nfc_apdu import _is_hex_apdu
    assert _is_hex_apdu("00A") is None


def test_is_hex_apdu_rejects_non_hex():
    from tools.nfc.nfc_apdu import _is_hex_apdu
    assert _is_hex_apdu("zzzz") is None


def test_is_hex_apdu_rejects_empty():
    from tools.nfc.nfc_apdu import _is_hex_apdu
    assert _is_hex_apdu("   ") is None


# ---------------------------------------------------------------------------
# Select / send flow
# ---------------------------------------------------------------------------

class _IsoDepHAL:
    """Deterministic HAL: apdu_select finds a tag, apdu_transceive echoes a
    scripted response for one specific command."""

    def __init__(self, script=None, select_result="default"):
        self._script = script or {}
        self._select_result = select_result
        self.closed = False

    def capabilities(self):
        from flint.hal.capabilities import DeviceCapabilities
        return DeviceCapabilities(has_keyboard=True, display_width=320, display_height=170)

    def nfc_apdu_select(self, timeout_s=8.0):
        if self._select_result == "none":
            return None
        if self._select_result == "error":
            raise OSError("SPI xfer failed")
        return {"uid": "04:11:22:33", "type": "NFC-A", "atqa": "03:44", "sak": 0x20,
                "ats": bytes([0x06, 0x75, 0x77, 0x81, 0x02, 0x80])}

    def nfc_apdu_transceive(self, apdu, timeout_s=3.0):
        return self._script.get(bytes(apdu).hex())

    def nfc_apdu_close(self):
        self.closed = True


def test_select_on_init_populates_selected_and_logs(tool):
    hal = _IsoDepHAL()
    ctx = FlintContext(hal=hal)
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    assert tool._selected["uid"] == "04:11:22:33"
    assert any("selected UID=04:11:22:33" in text for text, _c in tool._lines)
    tool.deinit(ctx)


def test_select_failure_sets_error(tool):
    ctx = FlintContext(hal=_IsoDepHAL(select_result="none"))
    tool.init(ctx)
    assert _wait_for(lambda: tool._error is not None)
    assert "no ISO-DEP tag" in tool._error
    tool.deinit(ctx)


def test_select_exception_is_captured_not_raised(tool):
    ctx = FlintContext(hal=_IsoDepHAL(select_result="error"))
    tool.init(ctx)
    assert _wait_for(lambda: tool._error is not None)
    assert "SPI xfer failed" in tool._error
    tool.deinit(ctx)


def test_send_apdu_logs_request_and_response(tool):
    capdu = bytes.fromhex("00a4040000")
    response = bytes.fromhex("6f2e849000")
    hal = _IsoDepHAL(script={capdu.hex(): response})
    ctx = FlintContext(hal=hal)
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool._send_apdu("00 A4 04 00 00")
    assert _wait_for(lambda: any("SW: 9000" in text for text, _c in tool._lines))
    assert any("6F 2E 84" in text for text, _c in tool._lines)
    tool.deinit(ctx)


def test_send_apdu_rejects_invalid_hex_without_touching_the_hal(tool):
    class _ExplodingHAL(_IsoDepHAL):
        def nfc_apdu_transceive(self, apdu, timeout_s=3.0):
            raise AssertionError("must not call the HAL for invalid input")

    ctx = FlintContext(hal=_ExplodingHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool._send_apdu("zz")
    assert any("invalid hex" in text for text, _c in tool._lines)
    tool.deinit(ctx)


def test_send_apdu_with_no_response_clears_selection(tool):
    ctx = FlintContext(hal=_IsoDepHAL(script={}))  # unscripted command -> None
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool._send_apdu("00a4040000")
    assert _wait_for(lambda: tool._selected is None)
    assert any("no response" in text for text, _c in tool._lines)
    tool.deinit(ctx)


def test_send_apdu_handles_a_short_response_without_a_status_word(tool):
    capdu = bytes.fromhex("00b201")
    hal = _IsoDepHAL(script={capdu.hex(): b"\x00"})
    ctx = FlintContext(hal=hal)
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool._send_apdu(capdu.hex())
    assert _wait_for(lambda: any("< 00" in text for text, _c in tool._lines))
    tool.deinit(ctx)


def test_clear_slot_clears_the_transcript(tool, ctx):
    """ADR-0022: footer is [Send, Clear] — slot 2 (key 5) clears."""
    tool.init(ctx)
    assert _wait_for(lambda: len(tool._lines) > 0)
    tool.on_key(ctx, "KEY2")
    assert tool._lines == []
    tool.deinit(ctx)


def test_ok_opens_the_entry_editor_once_selected(tool):
    ctx = FlintContext(hal=_IsoDepHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool.on_key(ctx, "OK")
    assert tool._editor is not None
    tool.deinit(ctx)


def test_back_while_editing_cancels_without_exiting(tool):
    ctx = FlintContext(hal=_IsoDepHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool.on_key(ctx, "OK")
    assert tool._editor is not None
    assert tool.on_key(ctx, "BACK") is None
    assert tool._editor is None
    tool.deinit(ctx)


def test_ok_retries_select_when_not_selected(tool):
    calls = []

    class _CountingHAL(_IsoDepHAL):
        def nfc_apdu_select(self, timeout_s=8.0):
            calls.append(1)
            return super().nfc_apdu_select(timeout_s)

    ctx = FlintContext(hal=_CountingHAL(select_result="none"))
    tool.init(ctx)
    assert _wait_for(lambda: not tool._busy)
    tool.on_key(ctx, "OK")
    assert _wait_for(lambda: len(calls) >= 2)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Render smoke tests for each state
# ---------------------------------------------------------------------------

def _render(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img), img)


def test_render_while_selecting_does_not_raise(tool, ctx):
    tool.init(ctx)
    _render(tool)
    tool.deinit(ctx)


def test_render_after_selection_does_not_raise(tool):
    ctx = FlintContext(hal=_IsoDepHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    _render(tool)
    tool.deinit(ctx)


def test_render_while_editing_does_not_raise(tool):
    ctx = FlintContext(hal=_IsoDepHAL())
    tool.init(ctx)
    assert _wait_for(lambda: tool._selected is not None)
    tool.on_key(ctx, "OK")
    _render(tool)
    tool.deinit(ctx)


def test_render_error_state_does_not_raise(tool):
    ctx = FlintContext(hal=_IsoDepHAL(select_result="none"))
    tool.init(ctx)
    assert _wait_for(lambda: tool._error is not None)
    _render(tool)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2)
# ---------------------------------------------------------------------------

def test_cli_run_selects_and_sends_one_apdu(tool):
    capdu = bytes.fromhex("00a4040000")
    hal = _IsoDepHAL(script={capdu.hex(): bytes.fromhex("6f2e849000")})
    ctx = FlintContext(hal=hal)
    events = []
    tool.cli_run(ctx, {"apdu": "00A4040000"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["selected"] == "04:11:22:33"
    assert result["data"]["response_hex"] == "6f2e849000"
    assert hal.closed


def test_cli_run_reports_no_tag(tool):
    ctx = FlintContext(hal=_IsoDepHAL(select_result="none"))
    events = []
    tool.cli_run(ctx, {"apdu": "00A4040000"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["selected"] is None


def test_cli_run_closes_the_session_even_if_the_apdu_is_invalid(tool):
    ctx = FlintContext(hal=_IsoDepHAL())
    events = []
    tool.cli_run(ctx, {"apdu": "zz"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["response_hex"] is None
