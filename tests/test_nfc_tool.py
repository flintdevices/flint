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
    from tools.nfc.nfc import NfcTool
    return NfcTool()


def test_nfc_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("nfc")
    assert t is not None
    assert t.name == "Tags"
    assert t.category == "NFC"


def test_nfc_tool_init_under_16ms(tool, ctx):
    start = time.perf_counter()
    tool.init(ctx)
    elapsed = time.perf_counter() - start
    tool.deinit(ctx)
    assert elapsed < 0.016


def test_nfc_tool_deinit_idempotent(tool, ctx):
    tool.init(ctx)
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_nfc_tool_renders_home(tool, ctx):
    tool.init(ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_nfc_tool_home_navigation_enters_read(tool, ctx):
    tool.init(ctx)
    assert tool._screen == "home"
    tool.on_key(ctx, "OK")   # Home's first row is Read
    assert tool._screen == "read"
    tool.on_key(ctx, "BACK")
    assert tool._screen == "home"
    tool.deinit(ctx)


# --------------------------------------------------------------------------- #
# Read
# --------------------------------------------------------------------------- #

def test_read_screen_waiting_then_lists_tags(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    assert tool._screen == "read"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # waiting state must not crash before any tag is found
    tool._read_tags = [{"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8}]
    tool.render(draw, img)   # tag-list state
    tool.deinit(ctx)


def test_read_table_scrolls_to_follow_the_selection(tool, ctx):
    """A ui-review finding: selected_index alone does not scroll the table
    -- without scroll_offset following it, DOWN past the first screenful
    used to leave the highlighted row off-screen."""
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    tool._read_tags = [
        {"uid": f"04:00:00:{i:02X}", "type": "NFC-A", "atqa": "00:04", "sak": 8} for i in range(20)
    ]
    for _ in range(19):
        tool.on_key(ctx, "DOWN")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    assert tool._read_table.scroll_offset > 0
    visible_rows = tool._read_table.scroll_offset + len(tool._read_table.rows[tool._read_table.scroll_offset:])
    assert tool._read_sel < tool._read_table.scroll_offset + max(1, visible_rows)  # on-screen
    assert tool._read_sel >= tool._read_table.scroll_offset
    tool.deinit(ctx)


def test_saved_browser_scrolls_to_follow_the_selection(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    for i in range(20):
        tool._lib.save(f"Card {i:02d}", build_iso14443_3a(bytes([4, 0, 0, i]), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")  # Home -> Saved
    for _ in range(19):
        tool.on_key(ctx, "DOWN")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    assert tool._table.scroll_offset > 0
    assert tool._table.scroll_offset <= tool._saved_sel
    tool.deinit(ctx)


def test_read_detail_save_writes_an_nfc_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    tool._read_tags = [{"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8}]
    tool.on_key(ctx, "OK")  # open detail for the (only) selected tag
    assert tool._screen == "read_detail"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.on_key(ctx, "OK")  # Save
    assert tool._lib.listing() != []
    tool.deinit(ctx)


# --------------------------------------------------------------------------- #
# Saved
# --------------------------------------------------------------------------- #

def test_saved_browser_lists_and_opens_a_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")  # Home -> Saved
    assert tool._screen == "saved"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.on_key(ctx, "OK")  # open the only file
    assert tool._screen == "saved_file"
    tool.render(draw, img)
    tool.deinit(ctx)


def test_saved_empty_state_does_not_crash(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # empty-folder draw_alert path
    tool.deinit(ctx)


def test_saved_browser_delete_slot_asks_then_deletes(tool, ctx, tmp_path):
    """ADR-0022: Delete is slot 1 (physical key 4) and, being a single bare
    key, asks for confirmation first."""
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")  # Home -> Saved
    tool.on_key(ctx, "KEY1")
    assert tool._modal is not None and tool._lib.listing() != []
    tool.on_key(ctx, "BACK")  # NO
    assert tool._lib.listing() != []
    tool.on_key(ctx, "KEY1")
    tool.on_key(ctx, "OK")    # YES
    assert tool._lib.listing() == []


def test_saved_file_delete(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # open the file
    # Plain ISO14443-3A: Write is blocked, so the slots are [Rename, Delete]
    # on keys 4, 5 (ADR-0022). Delete asks first.
    assert [label for label, _ in tool._saved_actions] == ["Rename", "Delete"]
    tool.on_key(ctx, "KEY2")
    assert tool._modal is not None and tool._lib.listing() != []
    tool.on_key(ctx, "OK")  # YES
    assert tool._lib.listing() == []
    assert tool._screen == "saved"


def test_saved_file_rename(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_iso14443_3a
    tool._lib.save("Office Badge", build_iso14443_3a(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # open the file
    # Plain ISO14443-3A: Write is blocked, so OK runs the first slot (Rename).
    assert tool._saved_actions[0][1] == "rename"
    tool.on_key(ctx, "OK")
    assert tool._screen == "saved_rename"
    assert tool._saved_rename_editor.value == "Office Badge"
    tool._saved_rename_editor._chars = list("New Name")
    tool._saved_rename_editor._cursor = len(tool._saved_rename_editor._chars)
    tool.on_key(ctx, "OK")  # confirm StringEditor
    assert tool._screen == "saved_file"
    assert tool._saved_open == "New Name.nfc"
    assert tool._lib.listing() == ["New Name.nfc"]


def test_saved_write_button_hidden_for_mifare_classic(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_mifare_classic
    tool._lib.save("Classic Card", build_mifare_classic(
        bytes.fromhex("BAE27C9D"), bytes.fromhex("0002"), 0x18, "4K", 256))
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "OK")  # open the file
    keys = [action for _, action in tool._saved_actions]
    assert "write" not in keys
    assert "rename" in keys and "delete" in keys
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)  # must show the blocked reason, not crash


# --------------------------------------------------------------------------- #
# Write
# --------------------------------------------------------------------------- #

def test_write_build_url_field_is_editable_via_the_ui(tool, ctx):
    """Regression: the Build screen used to show KIND/URL text with no way
    to actually type into it -- LEFT/RIGHT only cycled kind, and OK went
    straight to writing whatever default was already in _write_values."""
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")  # Home -> Write
    assert tool._write_form.at_row("kind")
    tool.on_key(ctx, "DOWN")
    assert tool._write_form.at_row("url")
    tool.on_key(ctx, "OK")   # open the editor
    assert tool.is_text_editing(ctx)
    for ch in "flint.dev":
        tool.on_key(ctx, ch)
    tool.on_key(ctx, "OK")   # confirm
    assert not tool.is_text_editing(ctx)
    assert tool._write_values["url"] == "https://flint.dev"
    tool.deinit(ctx)


def test_write_build_editing_url_cancel_keeps_the_original_value(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    for ch in "garbage":
        tool.on_key(ctx, ch)
    tool.on_key(ctx, "BACK")   # cancel the edit, not the whole screen
    assert not tool.is_text_editing(ctx)
    assert tool._write_values["url"] == "https://"
    assert tool._screen == "write"
    tool.deinit(ctx)


def test_write_build_wifi_has_two_editable_fields(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "RIGHT")   # URL -> TEXT
    tool.on_key(ctx, "RIGHT")   # TEXT -> WIFI
    assert tool._write_values["kind"] == "WIFI"
    tool.on_key(ctx, "DOWN")    # kind -> ssid
    tool.on_key(ctx, "OK")
    for ch in "HomeNet":
        tool.on_key(ctx, ch)
    tool.on_key(ctx, "OK")
    assert tool._write_values["ssid"] == "HomeNet"
    tool.on_key(ctx, "DOWN")    # ssid -> password
    assert tool._write_form.at_row("password")
    tool.on_key(ctx, "OK")
    for ch in "s3cret!!":
        tool.on_key(ctx, ch)
    tool.on_key(ctx, "OK")
    assert tool._write_values["password"] == "s3cret!!"
    tool.on_key(ctx, "KEY1")    # Write
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_outcome[0] == "ok"
    tool.deinit(ctx)


def test_write_flow_build_place_result_url(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")  # Home -> Write
    assert tool._screen == "write"
    assert tool._write_step == 0   # Build
    tool._write_values["url"] = "https://flint.dev"
    tool.on_key(ctx, "KEY1")   # Build -> Place, starts the write worker
    assert tool._write_step == 1
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_step == 2   # Result
    assert tool._write_outcome is not None and tool._write_outcome[0] == "ok"
    assert tool._write_progress == (tool._write_progress[1], tool._write_progress[1])  # 100%
    tool.deinit(ctx)


def test_write_flow_kind_cycle_and_text_record(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    assert tool._write_values["kind"] == "URL"
    tool.on_key(ctx, "RIGHT")   # cycle kind: URL -> TEXT
    assert tool._write_values["kind"] == "TEXT"
    tool._write_values["text"] = "hello"
    tool.on_key(ctx, "KEY1")   # Write
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_outcome[0] == "ok"


def test_write_success_from_home_offers_save_as_nfc(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://flint.dev"
    tool.on_key(ctx, "KEY1")   # Write
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_offer_save is True
    tool.on_key(ctx, "KEY1")  # Save as .nfc
    assert tool._lib.listing() != []


def test_write_rejects_empty_url_without_touching_the_hal(tool, ctx):
    """Ported from the former nfc_ndef_writer.py: an invalid message must
    never reach the HAL."""
    class _ExplodingHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            raise AssertionError("must not call the HAL for an invalid message")

    tool.init(FlintContext(hal=_ExplodingHAL()))
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = ""
    tool.on_key(ctx, "KEY1")   # Write
    assert tool._write_outcome is not None and tool._write_outcome[0] == "error"
    assert not tool._writing
    tool.deinit(ctx)


def test_write_shows_no_tag_presented(tool, ctx):
    class _NoTagHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            return None

    tool.init(FlintContext(hal=_NoTagHAL()))
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://example.com"
    tool.on_key(ctx, "KEY1")   # Write
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_outcome == ("error", "no tag found")
    tool.deinit(ctx)


def test_write_shows_the_hal_refusal_reason(tool, ctx):
    class _RefusingHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            return {"uid": "04:AA", "written": False, "reason": "tag is read-only"}

    tool.init(FlintContext(hal=_RefusingHAL()))
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://example.com"
    tool.on_key(ctx, "KEY1")   # Write
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_outcome == ("error", "tag is read-only")
    tool.deinit(ctx)


def test_write_shows_an_unexpected_exception(tool, ctx):
    class _BrokenHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            raise OSError("SPI xfer failed")

    tool.init(FlintContext(hal=_BrokenHAL()))
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://example.com"
    tool.on_key(ctx, "KEY1")   # Write
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert tool._write_outcome is not None
    assert "SPI xfer failed" in tool._write_outcome[1]
    tool.deinit(ctx)


def test_double_write_does_not_start_a_second_worker(tool, ctx):
    calls = []

    class _SlowHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            calls.append(1)
            time.sleep(0.1)
            return {"uid": "04:AA", "written": True, "reason": None}

    tool.init(FlintContext(hal=_SlowHAL()))
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://example.com"
    tool.on_key(ctx, "KEY1")   # Write   # starts the worker, _write_step becomes 1 (Place)
    tool.on_key(ctx, "OK")   # ignored while step == 1 / _writing
    for _ in range(50):
        if not tool._writing:
            break
        time.sleep(0.02)
    assert len(calls) == 1
    tool.deinit(ctx)


# --------------------------------------------------------------------------- #
# CLI support (Track 2)
# --------------------------------------------------------------------------- #

def test_cli_run_default_action_reads_the_mock_tags(tool, ctx):
    events = []
    tool.cli_run(ctx, {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    uids = [t["uid"] for t in result["data"]["tags"]]
    assert "04:AB:CD:EF" in uids


def test_cli_run_read_no_tag_found(tool):
    class _EmptyHAL:
        def nfc_capabilities(self):
            return {"has_nfc": True, "protocols": ["NFC-A"]}

        def nfc_scan(self, timeout_s=5.0):
            return []

    events = []
    tool.cli_run(FlintContext(hal=_EmptyHAL()), {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["tags"] == []
    assert any("no tag found" in e.get("text", "") for e in events if e["type"] == "line")


def test_cli_run_read_reports_no_hardware(tool):
    class _NoHwHAL:
        def nfc_capabilities(self):
            return {"has_nfc": False, "protocols": [], "error": "SPI open failed"}

    events = []
    tool.cli_run(FlintContext(hal=_NoHwHAL()), {}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["tags"] == []
    assert "SPI open failed" in result["data"]["error"]


def test_cli_run_read_with_save_writes_to_the_library(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    events = []
    tool.cli_run(ctx, {"save": True}, events.append, lambda: False)
    assert tool._lib.listing() != []
    assert any("saved:" in e.get("text", "") for e in events if e["type"] == "line")


def test_cli_run_write_action_writes_a_url_record(tool, ctx):
    events = []
    tool.cli_run(ctx, {"action": "write", "kind": "URL", "url": "https://flint.dev"}, events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["written"] is True


def test_cli_run_write_rejects_empty_url_without_touching_the_hal(tool):
    class _ExplodingHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            raise AssertionError("must not call the HAL for an invalid message")

    events = []
    tool.cli_run(FlintContext(hal=_ExplodingHAL()), {"action": "write", "kind": "URL", "url": ""},
                 events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["written"] is False


def test_cli_run_write_reports_no_tag_presented(tool):
    class _NoTagHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None):
            return None

    events = []
    tool.cli_run(FlintContext(hal=_NoTagHAL()), {"action": "write", "kind": "URL", "url": "https://x"},
                 events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"] == {"written": False, "reason": "no tag presented"}


def test_write_from_saved_file_skips_build_step(tool, ctx, tmp_path):
    """Opening Write from a Saved NTAG/Ultralight file (its NDEF message
    already known) starts straight at Place -- there is nothing to Build."""
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_ntag_ultralight
    tlv = bytes([0x03, 5, 0xD1, 0x01, 0x01, ord("T"), ord("x")]) + bytes([0xFE])
    data_pages = [tlv[i:i + 4].ljust(4, b"\x00") for i in range(0, len(tlv), 4)]
    pages = [bytes(4)] * 4 + data_pages
    f = build_ntag_ultralight(bytes.fromhex("0485905412"), bytes.fromhex("0044"), 0x00,
                               "NTAG213", pages, True)
    tool._lib.save("From Saved", f)
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")       # Home -> Saved
    tool.on_key(ctx, "OK")       # open the only file
    # Its slots are [Write, Rename, Delete] (NTAG/Ultralight is writable); OK runs Write.
    assert [a for _, a in tool._saved_actions] == ["write", "rename", "delete"]
    tool.on_key(ctx, "OK")
    assert tool._screen == "write"
    assert tool._write_step == 1   # Place, not Build -- the message came from the file


def test_write_form_kind_switch_rebuilds_rows_and_keeps_values(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")   # Home -> Write
    keys = lambda: [r.key for r in tool._write_form._rows]  # noqa: E731
    assert keys() == ["kind", "url"]
    tool.on_key(ctx, "RIGHT")
    tool.on_key(ctx, "RIGHT")   # URL -> TEXT -> WIFI
    assert keys() == ["kind", "ssid", "password"]
    tool.on_key(ctx, "LEFT")
    tool.on_key(ctx, "LEFT")    # back to URL
    assert keys() == ["kind", "url"]
    assert tool._write_values["url"] == "https://"
    tool.deinit(ctx)


def test_write_form_esc_returns_home(tool, ctx):
    tool.init(ctx)
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "BACK")
    assert tool._screen == "home"
    tool.deinit(ctx)


# --------------------------------------------------------------------------- #
# Read detail -> Key Attack (MIFARE Classic dictionary attack, issue #224)    #
# --------------------------------------------------------------------------- #

def _wait_for_attack(tool, attempts=200):
    for _ in range(attempts):
        if not tool._classic_attack_running:
            return
        time.sleep(0.02)


def _open_classic_tag_detail(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    tool._read_tags = [{"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8}]
    tool.on_key(ctx, "OK")  # open detail
    assert tool._screen == "read_detail"


def test_read_detail_shows_key_attack_action_bar_for_classic_tags(tool, ctx):
    _open_classic_tag_detail(tool, ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # must not crash with the action bar path
    tool.deinit(ctx)


def test_key1_on_a_non_classic_tag_detail_does_nothing(tool, ctx):
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    tool._read_tags = [{"uid": "04:11:22:33", "type": "NFC-A", "atqa": "00:44", "sak": 0x00}]
    tool.on_key(ctx, "OK")  # open detail
    tool.on_key(ctx, "KEY1")
    assert tool._screen == "read_detail"
    tool.deinit(ctx)


def test_key1_starts_the_attack_and_cracks_the_default_key_sectors(tool, ctx):
    _open_classic_tag_detail(tool, ctx)
    tool.on_key(ctx, "KEY1")
    assert tool._screen == "read_classic_attack"
    _wait_for_attack(tool)
    result = tool._classic_attack_result
    assert result is not None
    assert result.sectors_found >= 1   # the bundled system dictionary knows FFFFFFFFFFFF
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # result state must not crash
    tool.deinit(ctx)


def test_attack_result_save_writes_an_nfc_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    _open_classic_tag_detail(tool, ctx)
    tool.on_key(ctx, "KEY1")
    _wait_for_attack(tool)
    assert tool._classic_attack_result.sectors_found >= 1
    tool.on_key(ctx, "KEY1")   # Save
    assert tool._lib.listing() != []
    tool.deinit(ctx)


def test_back_while_attack_running_cancels_it(tool, ctx):
    _open_classic_tag_detail(tool, ctx)
    tool.on_key(ctx, "KEY1")
    tool.on_key(ctx, "BACK")
    _wait_for_attack(tool)
    assert tool._classic_attack_result.truncated is True
    assert tool._screen == "read_classic_attack"
    tool.deinit(ctx)


def test_back_after_attack_result_returns_to_read_detail(tool, ctx):
    _open_classic_tag_detail(tool, ctx)
    tool.on_key(ctx, "KEY1")
    _wait_for_attack(tool)
    tool.on_key(ctx, "BACK")
    assert tool._screen == "read_detail"
    tool.deinit(ctx)


def test_render_attack_screen_before_any_run_does_not_crash(tool, ctx):
    tool.init(ctx)
    tool._screen = "read_classic_attack"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)
