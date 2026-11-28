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
    from tools.nfc.nfc_ndef_writer import NfcNdefWriterTool
    return NfcNdefWriterTool()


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

def test_nfc_ndef_writer_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("nfc_ndef_writer")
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


def test_on_key_ok_does_not_raise(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")
    tool.deinit(ctx)


def test_on_key_back_returns_back(tool, ctx):
    tool.init(ctx)
    assert tool.on_key(ctx, "BACK") == "BACK"
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Kind switching rebuilds the form
# ---------------------------------------------------------------------------

def test_default_kind_is_url_with_a_url_field(tool, ctx):
    tool.init(ctx)
    assert tool.values["kind"] == "URL"
    assert any(r.key == "url" for r in tool._rows)
    tool.deinit(ctx)


def test_switching_kind_to_wifi_shows_wifi_fields(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "RIGHT")  # URL -> TEXT (kind row is focused by default)
    tool.on_key(ctx, "RIGHT")  # TEXT -> WIFI
    assert tool.values["kind"] == "WIFI"
    keys = [r.key for r in tool._rows]
    assert "ssid" in keys and "password" in keys and "auth" in keys
    assert "url" not in keys
    tool.deinit(ctx)


def test_switching_kind_preserves_the_status_row(tool, ctx):
    tool.init(ctx)
    tool.set_value("status", "custom")
    tool.on_key(ctx, "RIGHT")
    assert any(r.key == "status" for r in tool._rows)
    tool.deinit(ctx)


# ---------------------------------------------------------------------------
# Write flow (mock HAL: NDEF-capable tag at capacity 144)
# ---------------------------------------------------------------------------

def _submit(tool, ctx):
    """Navigate to the WRITE button and press OK."""
    while not tool.at_button:
        tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")


def test_write_url_succeeds_against_the_mock_ndef_tag(tool, ctx):
    tool.init(ctx)
    tool.set_value("url", "https://flintdevices.io")
    _submit(tool, ctx)
    assert _wait_for(lambda: tool.values["status"].startswith("written:"))
    tool.deinit(ctx)


def test_write_updates_status_to_placeholder_immediately(tool, ctx):
    tool.init(ctx)
    tool.set_value("url", "https://example.com")
    _submit(tool, ctx)
    assert tool.values["status"] == "place tag on reader..."
    _wait_for(lambda: tool.values["status"] != "place tag on reader...")
    tool.deinit(ctx)


def test_write_rejects_empty_url_without_touching_the_hal(tool, ctx):
    class _ExplodingHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0):
            raise AssertionError("must not call the HAL for an invalid message")

    tool.init(FlintContext(hal=_ExplodingHAL()))
    tool.set_value("url", "")
    _submit(tool, ctx)
    assert tool.values["status"].startswith("ERR:")
    tool.deinit(tool._ctx)


def test_write_wifi_credential_succeeds(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "RIGHT")
    tool.on_key(ctx, "RIGHT")  # -> WIFI
    tool.set_value("ssid", "HomeNet")
    tool.set_value("password", "s3cret!!")
    _submit(tool, ctx)
    assert _wait_for(lambda: tool.values["status"].startswith("written:"))
    tool.deinit(ctx)


class _NoTagHAL:
    def nfc_write_ndef(self, message, timeout_s=5.0):
        return None


def test_write_shows_no_tag_presented(tool, ctx):
    tool.init(FlintContext(hal=_NoTagHAL()))
    tool.set_value("url", "https://example.com")
    _submit(tool, ctx)
    assert _wait_for(lambda: tool.values["status"] == "no tag presented")
    tool.deinit(tool._ctx)


class _RefusingHAL:
    def nfc_write_ndef(self, message, timeout_s=5.0):
        return {"uid": "04:AA", "written": False, "reason": "tag is read-only"}


def test_write_shows_the_hal_refusal_reason(tool, ctx):
    tool.init(FlintContext(hal=_RefusingHAL()))
    tool.set_value("url", "https://example.com")
    _submit(tool, ctx)
    assert _wait_for(lambda: "read-only" in tool.values["status"])
    tool.deinit(tool._ctx)


class _BrokenHAL:
    def nfc_write_ndef(self, message, timeout_s=5.0):
        raise OSError("SPI xfer failed")


def test_write_shows_an_unexpected_exception(tool, ctx):
    tool.init(FlintContext(hal=_BrokenHAL()))
    tool.set_value("url", "https://example.com")
    _submit(tool, ctx)
    assert _wait_for(lambda: "SPI xfer failed" in tool.values["status"])
    tool.deinit(tool._ctx)


def test_double_submit_does_not_start_a_second_write(tool, ctx):
    calls = []

    class _SlowHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0):
            calls.append(1)
            time.sleep(0.2)
            return {"uid": "04:AA", "written": True, "reason": None}

    tool.init(FlintContext(hal=_SlowHAL()))
    tool.set_value("url", "https://example.com")
    _submit(tool, ctx)
    tool.on_key(ctx, "OK")  # still on the button; a second submit while writing must be a no-op
    _wait_for(lambda: not tool._writing)
    assert len(calls) == 1
    tool.deinit(tool._ctx)


# ---------------------------------------------------------------------------
# CLI support (Track 2)
# ---------------------------------------------------------------------------

def test_cli_run_writes_a_text_record(tool, ctx):
    events = []
    tool.cli_run(ctx, {"kind": "TEXT", "text": "Hello"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["written"] is True


def test_cli_run_reports_a_build_error_without_touching_the_hal(tool):
    class _ExplodingHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0):
            raise AssertionError("must not call the HAL for an invalid message")

    events = []
    tool.cli_run(FlintContext(hal=_ExplodingHAL()), {"kind": "TEXT", "text": ""}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["written"] is False


def test_back_from_outcome_returns_to_form_not_exit(tool, ctx):
    tool.init(ctx)
    for outcome in (("ok", "UID 04AABB"), ("error", "no tag found")):
        tool._outcome = outcome
        assert tool.on_key(ctx, "BACK") is None
        assert tool._outcome is None
    assert tool.on_key(ctx, "BACK") == "BACK"        # the form itself still exits
    tool.deinit(ctx)
