import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time
import pytest
from PIL import Image
from flint.display.config import ScaledDraw
from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.hal.factory import get_hal
from tools.nfc.nfc_scan import _ndef_summary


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


def test_nfc_scan_tab_clears_and_a_present_tag_is_read_again(tool):
    hal = _ScriptedHAL([[_tag("04:AA")]])
    tool.init(FlintContext(hal=hal))
    assert _wait_for(lambda: len(tool._tags) == 1)
    tool.on_key(tool._ctx, "TAB")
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


# ---------------------------------------------------------------------------
# Row selection and the tag detail view
# ---------------------------------------------------------------------------

def _idle_tool_with(tool, tags):
    """A tool showing `tags` with no listener running (deterministic state)."""
    tool.init(FlintContext(hal=_ScriptedHAL([[]])))
    tool.deinit(tool._ctx)
    tool._state = "scanning"
    tool._tags = list(tags)
    tool._last_seen = {t["uid"]: 0.0 for t in tags}
    return tool


def _ndef_tag(message, uid="04:81:B9:52:D6:2A:81", sak=0):
    return {"uid": uid, "type": "NFC-A", "atqa": "00:44", "sak": sak,
            "ndef": {"supported": True, "readable": True, "capacity": 144, "message": message}}


_URI_MSG = b"\xd1\x01\x0cU\x02m5stack.com"


def test_selection_follows_the_newest_tag_until_the_user_moves(tool):
    _idle_tool_with(tool, [_tag("A"), _tag("B")])
    assert tool._selected_index() == 1
    tool._add_tag(_tag("C"))
    assert tool._selected_index() == 2, "untouched selection follows the newest tag"


def test_up_down_move_the_selection_and_it_sticks_when_tags_arrive(tool):
    _idle_tool_with(tool, [_tag("A"), _tag("B"), _tag("C")])
    tool.on_key(tool._ctx, "UP")
    assert tool._selected_index() == 1
    tool._add_tag(_tag("D"))
    assert tool._selected_index() == 1, "a row the user selected must not jump away"
    tool.on_key(tool._ctx, "UP")
    tool.on_key(tool._ctx, "UP")
    assert tool._selected_index() == 0, "selection is clamped at the first row"
    for _ in range(10):
        tool.on_key(tool._ctx, "DOWN")
    assert tool._selected_index() == 3, "selection is clamped at the last row"
    tool._add_tag(_tag("E"))
    assert tool._selected_index() == 4, "reaching the last row resumes following the newest"


def test_ok_opens_details_of_the_selected_tag(tool):
    _idle_tool_with(tool, [_tag("04:AA"), _ndef_tag(_URI_MSG, uid="04:BB")])
    tool.on_key(tool._ctx, "UP")
    assert tool.on_key(tool._ctx, "OK") is None
    assert tool._detail is not None
    assert tool._detail_uid == "04:AA"


def test_ok_with_no_tags_does_not_open_details(tool):
    _idle_tool_with(tool, [])
    tool.on_key(tool._ctx, "OK")
    assert tool._detail is None


def test_back_in_details_returns_to_the_list_instead_of_exiting(tool):
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    assert tool.on_key(tool._ctx, "BACK") is None, "BACK in details must not exit the tool"
    assert tool._detail is None
    assert tool.on_key(tool._ctx, "BACK") == "BACK", "BACK on the list still exits"


def test_details_screen_renders_differently_from_the_list(tool):
    _idle_tool_with(tool, [_ndef_tag(_URI_MSG)])
    listing = _render_pixels(tool)
    tool.on_key(tool._ctx, "OK")
    assert _render_pixels(tool) != listing


def test_listening_continues_while_details_are_open(tool):
    hal = _ScriptedHAL([[_tag("04:AA")], [_tag("04:AA")], [_tag("04:AA"), _tag("04:BB")]])
    tool.init(FlintContext(hal=hal))
    assert _wait_for(lambda: len(tool._tags) >= 1)
    tool.on_key(tool._ctx, "OK")
    assert tool._detail is not None
    assert _wait_for(lambda: len(tool._tags) == 2), "new tags must keep arriving behind the detail view"
    tool.on_key(tool._ctx, "BACK")
    assert [t["uid"] for t in tool._tags] == ["04:AA", "04:BB"]
    tool.deinit(tool._ctx)


def test_tab_clears_the_selection_state_too(tool):
    _idle_tool_with(tool, [_tag("A"), _tag("B")])
    tool.on_key(tool._ctx, "UP")
    tool.on_key(tool._ctx, "TAB")
    tool._add_tag(_tag("C"))
    assert tool._selected_index() == 0, "after Clear the single new row is selected and following"


# --- detail content -------------------------------------------------------

def _fields(tag):
    from tools.nfc.nfc_scan import _detail_fields
    return [(f.label, f.value) for f in _detail_fields(tag)]


def test_detail_fields_show_identity_and_ndef_content():
    fields = dict(_fields(_ndef_tag(_URI_MSG)))
    assert fields["UID"] == "04:81:B9:52:D6:2A:81"
    assert fields["TYPE"] == "NFC-A"
    assert fields["ATQA"] == "00:44"
    assert fields["SAK"] == "0x00"
    assert fields["FAMILY"] == "Type 2 (Ultralight/NTAG)"
    assert fields["CAPACITY"] == "144 B"
    assert fields["URI"] == "https://www.m5stack.com"


def test_detail_fields_include_raw_ndef_bytes_in_hex():
    rows = _fields(_ndef_tag(_URI_MSG))
    start = [label for label, _v in rows].index("RAW")
    assert [v for _label, v in rows[start:]] == ["D1 01 0C 55 02 6D 35 73", "74 61 63 6B 2E 63 6F 6D"]


def test_detail_fields_wrap_long_values_instead_of_overflowing():
    long_uri = b"https://example.com/" + b"a" * 100
    payload = bytes([0x00]) + long_uri
    message = bytes([0xD1, 0x01, len(payload), ord("U")]) + payload
    rows = _fields(_ndef_tag(message))
    uri_rows = [v for label, v in rows if label in ("URI", "")]
    assert len(uri_rows) > 1
    assert all(len(v) <= 32 for v in uri_rows)


def test_detail_fields_bound_raw_output_for_huge_messages():
    message = bytes(range(256)) * 4
    tag = {"uid": "04:AA", "type": "NFC-A", "atqa": "00:44", "sak": 0,
           "ndef": {"supported": True, "readable": True, "capacity": 2040, "message": message}}
    rows = _fields(tag)
    assert len(rows) < 30, "a 1 KB message must not create hundreds of rows"
    assert any("more" in v for _label, v in rows)


def test_detail_fields_for_tags_without_ndef_or_sak():
    rows = dict(_fields({"uid": "E0:04:01:23", "type": "NFC-V", "atqa": None, "sak": None}))
    assert rows["SAK"] == "-" and rows["ATQA"] == "-"
    assert "FAMILY" not in rows and "NDEF" in rows and rows["NDEF"] == "-"


def test_detail_fields_report_locked_and_empty_ndef():
    locked = dict(_fields({"uid": "04:AA", "type": "NFC-A", "atqa": "00:44", "sak": 0,
                           "ndef": {"supported": True, "readable": False, "capacity": 48, "message": None}}))
    assert locked["NDEF"] == "locked"
    empty = dict(_fields({"uid": "04:AA", "type": "NFC-A", "atqa": "00:44", "sak": 0,
                          "ndef": {"supported": True, "readable": True, "capacity": 48, "message": None}}))
    assert empty["NDEF"] == "empty"


def test_detail_fields_show_text_records_and_unknown_records_by_type_and_size():
    payload = bytes([0x02]) + b"en" + b"Hello"
    text_msg = bytes([0xD1, 0x01, len(payload), ord("T")]) + payload
    assert dict(_fields(_ndef_tag(text_msg)))["TEXT"] == "Hello"
    unknown = bytes([0xD1, 0x03, 3]) + b"abc" + b"\x01\x02\x03"
    rows = dict(_fields(_ndef_tag(unknown)))
    assert rows["NDEF"] == "1 record" and rows["RECORD"] == "abc" and rows["SIZE"] == "3 B"


# --- multi-record messages, Wi-Fi, parse errors -----------------------------

def _rec(tnf, rtype, payload, *, mb=False, me=False):
    return bytes([tnf | (0x80 if mb else 0) | (0x40 if me else 0) | 0x10, len(rtype), len(payload)]) + rtype + payload


def _multi():
    return (_rec(0x01, b"U", b"\x04a.com", mb=True)
            + _rec(0x01, b"T", bytes([2]) + b"enHi")
            + _rec(0x01, b"U", b"\x04b.com", me=True))


def test_table_cell_shows_the_first_readable_record_and_how_many_more():
    assert _ndef_summary(_ndef_tag(_multi())) == "https://a.com +2"


def test_table_cell_keeps_the_suffix_when_the_text_is_truncated():
    payload = b"\x04" + b"x" * 100
    msg = _rec(0x01, b"U", payload, mb=True) + _rec(0x01, b"U", b"\x04b.com", me=True)
    cell = _ndef_summary(_ndef_tag(msg))
    assert cell.endswith(" +1") and len(cell) <= 40


def test_table_cell_shows_wifi_ssid():
    attrs = b"\x10\x45\x00\x07HomeNet"
    msg = _rec(0x02, b"application/vnd.wfa.wsc", attrs, mb=True, me=True)
    assert _ndef_summary(_ndef_tag(msg)) == "WiFi HomeNet"


def test_table_cell_falls_back_to_the_byte_count_on_a_parse_error():
    assert _ndef_summary(_ndef_tag(b"https://not-ndef")) == "16B"


def test_detail_numbers_the_records_of_a_multi_record_message():
    rows = _fields(_ndef_tag(_multi()))
    labels = [label for label, _v in rows]
    assert dict(rows)["NDEF"] == "3 records"
    assert "1 URI" in labels and "2 TEXT" in labels and "3 URI" in labels


def test_detail_caps_the_number_of_records_shown():
    msg = b"".join(_rec(0x01, b"U", b"\x04a.com", mb=(i == 0), me=(i == 9)) for i in range(10))
    rows = _fields(_ndef_tag(msg))
    assert any(v == "+4 more records" for _l, v in rows)
    assert len(rows) < 40


def test_detail_shows_wifi_credentials():
    cred = b"\x10\x45\x00\x07HomeNet" + b"\x10\x03\x00\x02\x00\x20" + b"\x10\x27\x00\x06secret"
    attrs = b"\x10\x0e" + len(cred).to_bytes(2, "big") + cred
    rows = dict(_fields(_ndef_tag(_rec(0x02, b"application/vnd.wfa.wsc", attrs, mb=True, me=True))))
    assert rows["SSID"] == "HomeNet" and rows["AUTH"] == "WPA2-Personal" and rows["KEY"] == "secret"


def test_detail_reports_why_an_ndef_message_could_not_be_parsed():
    rows = _fields(_ndef_tag(b"https://not-ndef"))
    d = dict(rows)
    assert d["NDEF"] == "16 B"
    assert "PARSE" in d and "MB" in d["PARSE"]


def test_mock_hal_ndef_message_is_valid_ndef():
    from flint.hal.mock.nfc import MockNfcHAL
    (tag,) = [t for t in MockNfcHAL().scan() if t.get("ndef")]
    assert _ndef_summary(tag) == "https://flintdevices.io"


# ---------------------------------------------------------------------------
# Live details: a re-read refreshes the tag, "SEEN" ticks, OK saves to loot
# ---------------------------------------------------------------------------

@pytest.fixture
def clock(monkeypatch):
    import tools.nfc.nfc_scan as mod
    state = {"t": 100.0}
    monkeypatch.setattr(mod, "_monotonic", lambda: state["t"])
    return state


@pytest.fixture
def loot(monkeypatch, tmp_path):
    import tools.nfc.nfc_scan as mod
    monkeypatch.setattr(mod, "_LOOT_DIR", tmp_path / "NFC")
    return tmp_path / "NFC"


def _detail_rows(tool):
    """Render (which refreshes a live detail view) and return its rows."""
    _render_pixels(tool)
    return [(f.label, f.value) for f in tool._detail._fields]


def test_rereading_a_listed_tag_replaces_its_data_without_a_new_row(tool):
    _idle_tool_with(tool, [_tag("04:AA", sak=0)])
    tool._add_tag(_ndef_tag(_URI_MSG, uid="04:AA"))
    assert len(tool._tags) == 1
    assert tool._tags[0]["ndef"]["message"] == _URI_MSG


def test_open_details_refresh_when_the_tag_is_read_again(tool, clock):
    _idle_tool_with(tool, [_tag("04:AA", sak=0)])
    tool.on_key(tool._ctx, "OK")
    assert "URI" not in dict(_detail_rows(tool))
    tool._add_tag(_ndef_tag(_URI_MSG, uid="04:AA"))
    assert dict(_detail_rows(tool))["URI"] == "https://www.m5stack.com"


def test_details_show_how_long_ago_the_tag_was_last_seen(tool, clock):
    _idle_tool_with(tool, [])
    tool._add_tag(_tag("04:AA"))
    tool.on_key(tool._ctx, "OK")
    assert dict(_detail_rows(tool))["SEEN"] == "now"
    clock["t"] += 5
    assert dict(_detail_rows(tool))["SEEN"] == "5s ago"
    clock["t"] += 120
    assert dict(_detail_rows(tool))["SEEN"] == "2m ago"
    tool._add_tag(_tag("04:AA"))
    assert dict(_detail_rows(tool))["SEEN"] == "now"


def test_detail_footer_offers_save(tool, monkeypatch):
    import pixie.screens.detail_screen as mod
    seen = []
    monkeypatch.setattr(mod, "render_key_hints", lambda draw, img, hints, **kw: seen.append(list(hints)))
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    _render_pixels(tool)
    assert seen[-1][0] == ("OK", "Save")
    assert ("BACK", "Back") in seen[-1]


def _saved_files(loot):
    return sorted(loot.glob("*.json")) if loot.exists() else []


def test_ok_in_details_saves_the_tag_as_json(tool, loot):
    import json
    _idle_tool_with(tool, [_ndef_tag(_URI_MSG, uid="04:81:B9:52")])
    tool.on_key(tool._ctx, "OK")   # open details
    tool.on_key(tool._ctx, "OK")   # save
    (path,) = _saved_files(loot)
    assert path.name.startswith("nfc_0481B952_")
    data = json.loads(path.read_text())
    assert data["uid"] == "04:81:B9:52" and data["sak"] == 0 and data["atqa"] == "00:44"
    assert data["family"] == "Type 2 (Ultralight/NTAG)"
    assert data["ndef"]["message_hex"] == _URI_MSG.hex()
    assert data["ndef"]["capacity"] == 144 and data["ndef"]["readable"] is True
    assert data["ndef"]["records"] == [{"kind": "URI", "type": "U", "fields": [["URI", "https://www.m5stack.com"]]}]
    assert data["ndef"]["parse_error"] is None
    assert data["saved_at"]


def test_saved_file_is_private(tool, loot):
    _idle_tool_with(tool, [_ndef_tag(_URI_MSG)])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    (path,) = _saved_files(loot)
    assert (path.stat().st_mode & 0o777) == 0o600, "tags can carry Wi-Fi keys: not world-readable"


def test_save_confirms_on_screen_with_the_file_name(tool, loot):
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    (path,) = _saved_files(loot)
    rows = _detail_rows(tool)
    i = [label for label, _v in rows].index("SAVED")
    shown = rows[i][1] + (rows[i + 1][1] if rows[i + 1][0] == "" else "")
    assert shown == path.name, "the file name may wrap over two rows"


def test_saving_twice_never_overwrites(tool, loot):
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    assert len(_saved_files(loot)) == 2


def test_save_records_a_tag_without_ndef(tool, loot):
    import json
    _idle_tool_with(tool, [{"uid": "E0:04", "type": "NFC-V", "atqa": None, "sak": None}])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    data = json.loads(_saved_files(loot)[0].read_text())
    assert data["ndef"] is None and data["family"] is None and data["sak"] is None


def test_save_records_why_ndef_could_not_be_parsed(tool, loot):
    import json
    _idle_tool_with(tool, [_ndef_tag(b"https://not-ndef")])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    data = json.loads(_saved_files(loot)[0].read_text())
    assert data["ndef"]["records"] is None
    assert "MB" in data["ndef"]["parse_error"]
    assert data["ndef"]["message_hex"] == b"https://not-ndef".hex()


def test_save_failure_is_shown_not_raised(tool, monkeypatch, tmp_path):
    import tools.nfc.nfc_scan as mod
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setattr(mod, "_LOOT_DIR", blocker / "NFC")   # mkdir under a file must fail
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    assert dict(_detail_rows(tool))["SAVE"].startswith("ERR")


def test_save_message_does_not_leak_into_the_next_details(tool, loot):
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "BACK")
    tool.on_key(tool._ctx, "OK")
    assert "SAVED" not in dict(_detail_rows(tool))


# ---------------------------------------------------------------------------
# Chip identification from GET_VERSION
# ---------------------------------------------------------------------------

def _chip(version_hex):
    from tools.nfc.nfc_scan import _chip_name
    return _chip_name(bytes.fromhex(version_hex))


@pytest.mark.parametrize("version,name", [
    ("0004040201000F03", "NTAG213"),
    ("00040402010011" + "03", "NTAG215"),
    ("00040402010013" + "03", "NTAG216"),
    ("000404010100" + "0B03", "NTAG210"),
    ("000404010100" + "0E03", "NTAG212"),
    ("000403010100" + "0B03", "Ultralight EV1 (MF0UL11)"),
    ("000403010100" + "0E03", "Ultralight EV1 (MF0UL21)"),
])
def test_chip_name_for_known_nxp_versions(version, name):
    assert _chip(version) == name


def test_chip_name_shows_the_raw_bytes_for_an_unknown_nxp_chip():
    assert _chip("0004990101009903") == "NXP 00 04 99 01 01 00 99 03"


def test_chip_name_does_not_claim_nxp_for_another_vendor():
    assert _chip("0007040201000F03") == "00 07 04 02 01 00 0F 03"


def test_chip_name_rejects_a_frame_of_the_wrong_length():
    from tools.nfc.nfc_scan import _chip_name
    assert _chip_name(b"\x00\x04") is None


def test_detail_shows_the_chip_when_the_version_is_known():
    tag = _ndef_tag(_URI_MSG)
    tag["version"] = bytes.fromhex("0004040201000F03")
    assert dict(_fields(tag))["CHIP"] == "NTAG213"


def test_detail_has_no_chip_row_without_a_version():
    assert "CHIP" not in dict(_fields(_ndef_tag(_URI_MSG)))


def test_saved_json_carries_the_chip_and_raw_version(tool, loot):
    import json
    tag = _ndef_tag(_URI_MSG)
    tag["version"] = bytes.fromhex("0004040201000F03")
    _idle_tool_with(tool, [tag])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    data = json.loads(_saved_files(loot)[0].read_text())
    assert data["chip"] == "NTAG213" and data["version_hex"] == "0004040201000f03"


def test_saved_json_without_a_version_has_null_chip(tool, loot):
    import json
    _idle_tool_with(tool, [_ndef_tag(_URI_MSG)])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    data = json.loads(_saved_files(loot)[0].read_text())
    assert data["chip"] is None and data["version_hex"] is None


def test_mock_hal_tag_reports_an_ntag213():
    from flint.hal.mock.nfc import MockNfcHAL
    (tag,) = [t for t in MockNfcHAL().scan() if t.get("ndef")]
    assert dict(_fields(tag))["CHIP"] == "NTAG213"


def test_cli_result_is_json_serialisable_for_tags_with_ndef_and_version(tool, ctx):
    """Tags carry raw bytes (NDEF message, GET_VERSION reply); the CLI sends its
    result with json.dumps, which used to raise TypeError for any NDEF tag."""
    import json
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    decoded = json.loads(json.dumps(result))
    ndef_tags = [t for t in decoded["data"]["tags"] if t.get("ndef")]
    assert ndef_tags, "the mock's NDEF tag must be in the result"
    tag = ndef_tags[0]
    assert tag["uid"] == "04:81:B9:52:D6:2A:81"
    assert tag["chip"] == "NTAG213"
    assert tag["ndef"]["records"][0]["fields"] == [["URI", "https://flintdevices.io"]]
    assert "saved_at" not in tag


def test_cli_result_keeps_plain_tags_readable(tool, ctx):
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    plain = [t for t in result["data"]["tags"] if t["uid"] == "04:AB:CD:EF"][0]
    assert plain["sak"] == 8 and plain["type"] == "NFC-A" and plain["ndef"] is None


# ---------------------------------------------------------------------------
# SAK -> family hint (issue #65, Level 1: one complete table)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("sak,family", [
    (0x00, "Type 2 (Ultralight/NTAG)"),
    (0x08, "MIFARE Classic 1K"),
    (0x09, "MIFARE Classic Mini"),
    (0x18, "MIFARE Classic 4K"),
    (0x20, "ISO-DEP (14443-4)"),
    (0x28, "MIFARE Classic 1K"),
    (0x38, "MIFARE Classic 4K"),
])
def test_family_for_sak_known_values(sak, family):
    from tools.nfc.nfc_scan import _family_for_sak
    assert _family_for_sak(sak) == family


def test_family_for_sak_treats_any_unlisted_sak_with_bit_0x20_as_iso_dep():
    from tools.nfc.nfc_scan import _family_for_sak
    assert _family_for_sak(0x60) == "ISO-DEP (14443-4)"


def test_family_for_sak_is_none_for_unknown_sak_without_iso_dep_bit():
    from tools.nfc.nfc_scan import _family_for_sak
    assert _family_for_sak(0x01) is None


def test_family_for_sak_is_none_without_a_sak():
    from tools.nfc.nfc_scan import _family_for_sak
    assert _family_for_sak(None) is None


def test_detail_and_export_agree_on_an_iso_dep_family():
    from tools.nfc.nfc_scan import _tag_export
    tag = {"uid": "04:AA", "type": "NFC-A", "atqa": "03:44", "sak": 0x60}
    assert dict(_fields(tag))["FAMILY"] == "ISO-DEP (14443-4)"
    assert _tag_export(tag)["family"] == "ISO-DEP (14443-4)"


# ---------------------------------------------------------------------------
# ATS display for ISO-DEP tags (Level 2: opportunistic RATS in a plain scan)
# ---------------------------------------------------------------------------

def _iso_dep_tag(ats, uid="04:11:22:33"):
    return {"uid": uid, "type": "NFC-A", "atqa": "03:44", "sak": 0x20, "ats": ats}


def test_detail_fields_show_ats_for_an_iso_dep_tag():
    rows = _fields(_iso_dep_tag(bytes([0x06, 0x75, 0x77, 0x81, 0x02, 0x80])))
    d = dict(rows)
    assert d["FAMILY"] == "ISO-DEP (14443-4)"
    assert d["ATS"] == "06 75 77 81 02 80"


def test_detail_fields_have_no_ats_row_without_one():
    assert "ATS" not in dict(_fields(_tag("04:AA")))


def test_saved_json_carries_the_ats_hex(tool, loot):
    import json
    _idle_tool_with(tool, [_iso_dep_tag(bytes([0x06, 0x75, 0x77, 0x81, 0x02, 0x80]))])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    data = json.loads(_saved_files(loot)[0].read_text())
    assert data["ats_hex"] == "067577810280"


def test_saved_json_without_ats_has_null_ats_hex(tool, loot):
    import json
    _idle_tool_with(tool, [_tag("04:AA")])
    tool.on_key(tool._ctx, "OK")
    tool.on_key(tool._ctx, "OK")
    data = json.loads(_saved_files(loot)[0].read_text())
    assert data["ats_hex"] is None


def test_mock_hal_includes_an_iso_dep_tag_with_ats():
    from flint.hal.mock.nfc import MockNfcHAL
    tags = MockNfcHAL().scan()
    iso_dep = next(t for t in tags if t["sak"] == 0x20)
    assert iso_dep.get("ats")
    assert dict(_fields(iso_dep))["FAMILY"] == "ISO-DEP (14443-4)"
