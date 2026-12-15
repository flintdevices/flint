import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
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


def test_classic_sector_header_keeps_zero_padding(tool, monkeypatch, use_language):
    from types import SimpleNamespace

    import tools.nfc.nfc as nfc

    use_language("en", {})
    titles = []
    monkeypatch.setattr(
        nfc, "draw_tool_header",
        lambda _draw, _img, title, **_kwargs: titles.append(title),
    )
    monkeypatch.setattr(nfc, "render_key_hints", lambda *_args, **_kwargs: None)

    class _Table:
        def render(self, *_args, **_kwargs):
            pass

    class _Draw:
        def rectangle(self, *_args, **_kwargs):
            pass

        def text(self, *_args, **_kwargs):
            pass

    tool._classic_attack_result = SimpleNamespace(
        block_count=64,
        sectors={1: SimpleNamespace(sector=1, key=None, key_type=None, blocks={})},
    )
    tool._classic_sector_detail = 1
    tool._classic_block_table = _Table()
    tool._render_read_classic_sector(
        _Draw(), SimpleNamespace(width=320, height=170), None,
    )

    assert titles == ["SECTOR 01"]


def test_saved_classic_blocked_reasons_use_translatable_composition(
    tool, monkeypatch, use_language, tmp_path,
):
    from types import SimpleNamespace

    import tools.nfc.nfc as nfc

    use_language("pt_BR", {
        "Can't write Classic cards yet (no keys)": "Não pode gravar",
        "Mimic: not supported on this hardware": "Mimic indisponível",
        "{write_reason} / {emulate_reason}": "{emulate_reason} -- {write_reason}",
    })
    from tools.nfc._nfcfile import build_mifare_classic

    tool._lib.user_root = tmp_path / "nfc"
    tool._lib.save(
        "Classic",
        build_mifare_classic(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08, "1K", 64),
    )
    tool._saved_open = "Classic.nfc"
    tool._enter_saved_file(tool._saved_open)
    tool._saved_file_table = SimpleNamespace(
        rows=None,
        render=lambda *_args, **_kwargs: None,
    )
    tool._ctx = SimpleNamespace(capabilities=SimpleNamespace(
        action_slot_centers=None, action_slot_key_labels=None,
    ))
    alerts = []
    monkeypatch.setattr(nfc, "draw_tool_header", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(nfc, "render_action_bar", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        "flint.ui.primitives.draw_alert",
        lambda _img, _rect, text, **_kwargs: alerts.append(text),
    )

    class _Draw:
        def rectangle(self, *_args, **_kwargs):
            pass

    tool._render_saved_file(
        _Draw(), SimpleNamespace(width=320, height=170), None,
    )

    assert alerts == ["Mimic indisponível -- Não pode gravar"]


def test_nfc_tool_home_navigation_enters_read(tool, ctx, monkeypatch):
    # The mock HAL always has a tag ready, so _read_worker's background
    # thread can find one and leave "read" before this test's own next
    # line runs -- irrelevant to what this test actually checks (menu
    # navigation), so scanning finds nothing here instead of racing it.
    monkeypatch.setattr(ctx.hal, "nfc_scan", lambda timeout_s=3.0, on_detected=None: [])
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

def test_read_screen_shows_waiting_state(tool, ctx, monkeypatch):
    monkeypatch.setattr(ctx.hal, "nfc_scan", lambda timeout_s=3.0, on_detected=None: [])
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    assert tool._screen == "read"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # waiting state must not crash before any tag is found
    tool.deinit(ctx)


def test_on_read_detected_sets_the_flag_start_read_resets_it(tool, ctx, monkeypatch):
    """`_read_worker` passes `_on_read_detected` as `nfc_scan`'s on_detected
    -- a direct unit test, same spirit as the HAL-level
    test_scan_fires_on_detected_before_the_slower_type2_reads, that this
    tool wires it up and that a fresh _start_read() doesn't carry a stale
    True from a previous read into the next one's initial render. nfc_scan
    is stubbed to never find anything, so the real worker thread
    _start_read() spawns can never race these assertions by calling
    _on_read_detected itself."""
    monkeypatch.setattr(ctx.hal, "nfc_scan", lambda timeout_s=3.0, on_detected=None: [])
    tool.init(ctx)
    tool._on_read_detected({"uid": "04:AA", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert tool._read_detected is True
    tool._start_read()
    assert tool._read_detected is False
    tool._stop_read()
    tool.deinit(ctx)


def test_read_screen_shows_an_error(tool, ctx):
    _enter_read_and_stop_scanning(tool, ctx)
    tool._read_error = "No NFC hardware detected"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def _enter_read_and_stop_scanning(tool, ctx) -> None:
    """Home -> Read starts the real `_read_worker` background thread, which
    (in the mock HAL) finds a tag immediately and calls `_handle_found_tag`
    itself. Tests that simulate discovery manually must stop that worker
    first, or the real one races the manual call and re-triggers
    `_start_classic_attack` (clearing the very stop/error state the test is
    about to set up) -- caught as real, 100%-reproducible test flakiness
    while writing these, not a product bug (the real `_read_worker` only
    ever calls `_handle_found_tag` once per `_start_read()` in production)."""
    tool.init(ctx)
    tool.on_key(ctx, "OK")  # Home -> Read
    tool._stop_read()


def test_handle_found_tag_routes_non_classic_straight_to_detail(tool, ctx):
    """Read acts on the first tag it sees instead of building a browsable
    list (issue #224 follow-up, 2026-12-01)."""
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert tool._screen == "read_detail"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_handle_found_tag_routes_mifare_classic_straight_to_attack(tool, ctx):
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8})
    assert tool._screen == "read_classic_attack"
    assert tool._classic_attack_running is True
    tool.deinit(ctx)


def test_handle_found_tag_beeps_for_any_tag_type(tool, ctx, monkeypatch):
    _enter_read_and_stop_scanning(tool, ctx)
    beeps = []
    monkeypatch.setattr(ctx.hal, "sound_notify", lambda **kw: beeps.append(kw))
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert len(beeps) == 1
    tool.deinit(ctx)


def test_saved_browser_scrolls_to_follow_the_selection(tool, ctx, tmp_path):
    # Scrolling itself is FileBrowserScreen's own responsibility (pixie) --
    # this just checks the selection still reaches the last entry past the
    # first screenful, i.e. the tool isn't clamping or losing focus itself.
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
    assert tool._browse_screen.focused_entry is not None
    assert tool._browse_screen.focused_entry.name == "Card 19.nfc"
    assert tool._browse_screen._scroll > 0
    tool.deinit(ctx)


def test_read_detail_save_writes_an_nfc_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert tool._screen == "read_detail"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.on_key(ctx, "OK")  # Save
    assert tool._lib.listing() != []
    tool.deinit(ctx)


def test_read_detail_back_restarts_scanning(tool, ctx):
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert tool._screen == "read_detail"
    tool.on_key(ctx, "BACK")
    assert tool._screen == "read"
    assert tool._read_found_tag is None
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
    # Plain ISO14443-3A: Write is blocked, so the slots are
    # [Rename, Delete, Emule] on keys 4, 5, 6 (ADR-0022). Delete asks first.
    assert [label for label, _ in tool._saved_actions] == ["Rename", "Delete", "Emule"]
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
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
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
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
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
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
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
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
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
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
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


def test_write_back_while_writing_sets_stop_without_leaving_the_screen(tool):
    """Exercises _on_key_write()'s branches directly, with no real worker
    thread -- mirrors test_emulate_back_while_running_sets_stop_without_
    leaving_the_screen. Bug found 2026-12-02: BACK used to be silently
    dropped here (`and not self._writing` gated it out) until the HAL's own
    15s wait timed out on its own."""
    tool._screen = "write"
    tool._write_step = 1
    tool._writing = True
    tool._on_key_write("BACK")
    assert tool._write_stop.is_set()


def test_write_back_while_writing_cancels_the_hal_call_promptly(tool, ctx):
    """End-to-end: a HAL whose nfc_write_ndef() actually blocks until told to
    stop, same shape as the real implementation's reader-polling loop."""
    stop_seen = threading.Event()

    class _StoppableSlowHAL:
        def nfc_write_ndef(self, message, timeout_s=15.0, on_progress=None, stop=None):
            deadline = time.monotonic() + timeout_s
            while time.monotonic() < deadline:
                if stop is not None and stop():
                    stop_seen.set()
                    return None
                time.sleep(0.01)
            return None

    tool.init(FlintContext(hal=_StoppableSlowHAL()))
    tool._home_sel = 2
    tool.on_key(ctx, "OK")
    tool._write_values["url"] = "https://example.com"
    tool.on_key(ctx, "KEY1")   # Write -- starts the worker, blocks for up to 15s
    assert tool._writing is True
    t0 = time.monotonic()
    tool.on_key(ctx, "BACK")
    elapsed = time.monotonic() - t0
    assert tool._screen == "home"          # navigated away immediately
    assert elapsed < 1.0, f"on_key(BACK) itself took {elapsed:.3f}s -- _stop_write() should join quickly"
    assert stop_seen.wait(timeout=1.0), "the HAL call never saw stop() fire"
    assert tool._write_step == 0           # the worker's finally must not have clobbered this back to 2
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
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
            raise AssertionError("must not call the HAL for an invalid message")

    events = []
    tool.cli_run(FlintContext(hal=_ExplodingHAL()), {"action": "write", "kind": "URL", "url": ""},
                 events.append, lambda: False)
    result = next(e for e in events if e["type"] == "result")
    assert result["data"]["written"] is False


def test_cli_run_write_reports_no_tag_presented(tool):
    class _NoTagHAL:
        def nfc_write_ndef(self, message, timeout_s=5.0, on_progress=None, stop=None):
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
    # Its slots are [Write, Rename, Delete, Emule] (NTAG/Ultralight is
    # writable); OK runs Write.
    assert [a for _, a in tool._saved_actions] == ["write", "rename", "delete", "emulate"]
    tool.on_key(ctx, "OK")
    assert tool._screen == "write"
    assert tool._write_step == 1   # Place, not Build -- the message came from the file


# --------------------------------------------------------------------------- #
# Emulate (Listener, #225)
# --------------------------------------------------------------------------- #

def _wait_until_not_running(tool, timeout_s: float = 2.0) -> None:
    deadline = time.monotonic() + timeout_s
    while tool._emulate_running and time.monotonic() < deadline:
        time.sleep(0.005)


def test_read_detail_emulate_starts_from_a_scanned_tag(tool, ctx):
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert tool._screen == "read_detail"
    tool.on_key(ctx, "KEY2")  # Emulate
    assert tool._screen == "emulate"
    assert tool._emulate_tag["uid"] == "04:AB:CD:EF"
    _wait_until_not_running(tool)
    assert tool._emulate_error is None
    tool.on_key(ctx, "OK")   # back to read_detail once stopped
    assert tool._screen == "read_detail"
    tool.deinit(ctx)


def test_saved_file_emulate_serves_type2_read_and_write(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_ntag_ultralight
    pages = [bytes(4)] * 8
    f = build_ntag_ultralight(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x00,
                               None, pages, True)
    tool._lib.save("Blank Tag", f)
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")   # Home -> Saved
    tool.on_key(ctx, "OK")   # open the only file
    assert [a for _, a in tool._saved_actions] == ["write", "rename", "delete", "emulate"]
    tool.on_key(ctx, "KEY4")  # Emulate is the 4th slot
    assert tool._screen == "emulate"
    _wait_until_not_running(tool)
    assert tool._emulate_error is None
    assert tool._emulate_selected is True
    tool.on_key(ctx, "BACK")  # back to saved_file once stopped
    assert tool._screen == "saved_file"
    tool.deinit(ctx)


def test_saved_file_never_offers_mimic_for_a_classic_file(tool, ctx, tmp_path):
    """ADR-0029: the ST25R3916 has no custom-parity support in listener
    mode, so MIFARE Classic emulation is blocked on real hardware with no
    workaround. A saved MIFARE Classic (.nfc, SAK=0x08) file must never
    offer "Emule"/Mimic -- not even the no-key-cracked '??' blocks case --
    and pressing any slot key must never call nfc_emulate for it."""
    tool._lib.user_root = tmp_path / "nfc"
    from tools.nfc._nfcfile import build_mifare_classic
    f = build_mifare_classic(bytes.fromhex("04ABCDEF"), bytes.fromhex("0004"), 0x08,
                              "MIFARE Classic 1K", 64)
    tool._lib.save("Classic Card", f)
    tool.init(ctx)
    tool._home_sel = 1
    tool.on_key(ctx, "OK")   # Home -> Saved
    tool.on_key(ctx, "OK")   # open the only file
    # Write is also blocked for Classic (no keys), so the slots are only
    # [Rename, Delete] -- "emulate" must not appear anywhere.
    assert "emulate" not in [a for _, a in tool._saved_actions]
    assert tool._saved_emulate_blocked is True
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # the not-supported alert must draw without crashing
    for key in ("OK", "KEY1", "KEY2", "KEY3", "KEY4", "KEY5"):
        tool.on_key(ctx, key)
        assert tool._screen != "emulate"
    tool.deinit(ctx)


def test_emulate_calls_nfc_emulate_with_the_read_tags_uid(tool, ctx, monkeypatch):
    """Mimic must call the HAL's nfc_emulate() with the exact UID (and
    SAK/ATQA) of the tag that was just read, not a re-derived or default
    one."""
    calls = []
    real_nfc_emulate = ctx.hal.nfc_emulate

    def spy_emulate(tag, stop, on_event=None):
        calls.append(tag)
        return real_nfc_emulate(tag, stop, on_event=on_event)

    monkeypatch.setattr(ctx.hal, "nfc_emulate", spy_emulate)
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag({"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 0x00})
    assert tool._screen == "read_detail"
    tool.on_key(ctx, "KEY2")  # Emulate
    assert tool._screen == "emulate"
    _wait_until_not_running(tool)
    assert len(calls) == 1
    assert calls[0]["uid"] == "04:AB:CD:EF"
    assert calls[0]["sak"] == 0x00
    assert calls[0]["atqa"] == "00:04"
    tool.deinit(ctx)


def test_deinit_stops_emulation_and_is_idempotent(tool, ctx, monkeypatch):
    """BACK/deinit must stop a running emulation worker (joined, not just
    signalled) and deinit() must stay safe to call twice -- it is called
    even when init() failed partially, and ToolScreen calls it on every
    exit regardless of screen state."""
    started = threading.Event()
    release = threading.Event()

    def blocking_emulate(tag, stop, on_event=None):
        started.set()
        while not stop():
            if release.wait(timeout=0.01):
                return

    monkeypatch.setattr(ctx.hal, "nfc_emulate", blocking_emulate)
    tool.init(ctx)
    tool._start_emulate({"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0x00}, "home")
    assert started.wait(timeout=2.0)
    assert tool._emulate_thread is not None and tool._emulate_thread.is_alive()

    tool.deinit(ctx)   # must join the worker, not just flag it
    assert tool._emulate_stop.is_set()
    assert not tool._emulate_thread.is_alive()

    tool.deinit(ctx)   # idempotent -- no exception, no hang on a dead thread
    release.set()


def test_emulate_back_while_running_stops_and_navigates_in_one_step(tool):
    """Exercises _on_key_emulate()'s branches directly, with no real worker
    thread. Changed 2026-12-02 (user feedback): BACK used to only stop and
    stay on an "Emulation stopped -- Selected Nx..." screen, needing a
    second BACK/OK to actually leave -- that summary screen isn't needed at
    all; BACK now goes straight back to the tag details, from Read or from
    Saved either way."""
    tool._screen = "emulate"
    tool._emulate_running = True
    tool._emulate_return_screen = "read_detail"
    tool._on_key_emulate("BACK")
    assert tool._emulate_stop.is_set()
    assert tool._screen == "read_detail"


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

_CLASSIC_TAG = {"uid": "04:AB:CD:EF", "type": "NFC-A", "atqa": "00:04", "sak": 8}


def _wait_for_attack(tool, attempts=200):
    for _ in range(attempts):
        if not tool._classic_attack_running:
            return
        time.sleep(0.02)


def _find_classic_tag(tool, ctx):
    """Mirrors what `_read_worker` does on a real scan: Read auto-starts
    the attack the instant a MIFARE Classic tag is found, no manual step
    (issue #224 follow-up, 2026-12-01)."""
    _enter_read_and_stop_scanning(tool, ctx)
    tool._handle_found_tag(dict(_CLASSIC_TAG))
    assert tool._screen == "read_classic_attack"


def test_classic_attack_auto_starts_and_cracks_the_default_key_sectors(tool, ctx):
    _find_classic_tag(tool, ctx)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # running state (with the "don't move it" message) must not crash
    _wait_for_attack(tool)
    result = tool._classic_attack_result
    assert result is not None
    assert result.sectors_found >= 1   # the bundled system dictionary knows FFFFFFFFFFFF
    tool.render(draw, img)   # result state must not crash
    tool.deinit(ctx)


def test_attack_result_save_writes_an_nfc_file(tool, ctx, tmp_path):
    tool._lib.user_root = tmp_path / "nfc"
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    assert tool._classic_attack_result.sectors_found >= 1
    tool.on_key(ctx, "KEY1")   # Save
    assert tool._lib.listing() != []
    tool.deinit(ctx)


def test_attack_result_never_offers_mimic_for_classic_with_sectors_found(tool, ctx):
    """ADR-0029: the ST25R3916 has no custom-parity support in listener
    mode, so MIFARE Classic emulation is blocked on real hardware with no
    workaround. "Emule"/Mimic must never be reachable for a SAK=0x08 tag --
    Save is the only slot, even once sectors are cracked, and pressing the
    key that used to fire Mimic (KEY2) must not start emulation."""
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    assert tool._classic_attack_result.sectors_found >= 1
    tool.on_key(ctx, "KEY2")
    assert tool._screen == "read_classic_attack"
    assert tool._emulate_tag is None
    tool.deinit(ctx)


def test_attack_result_never_offers_mimic_for_classic_with_no_sectors_cracked(tool, ctx, monkeypatch):
    """Same guarantee as above when no sector was cracked at all -- no
    slot is bound (the action bar would otherwise be empty), and the old
    "first slot" key (KEY1) must not start emulation either."""
    monkeypatch.setattr("tools.nfc.nfc.all_keys", lambda: [bytes.fromhex("000000000000")])
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    assert tool._classic_attack_result.sectors_found == 0
    tool.on_key(ctx, "KEY1")
    assert tool._screen == "read_classic_attack"
    assert tool._emulate_tag is None
    tool.deinit(ctx)


def test_back_while_attack_running_cancels_it(tool, ctx, monkeypatch):
    # The mock HAL is fast enough that the real dictionary (which cracks
    # sector 0 on its very first key) can finish before this test's own BACK
    # keypress lands -- a huge list of keys that never match keeps the
    # worker thread demonstrably still running when BACK arrives, so this
    # actually exercises cancellation instead of racing it. Sequential
    # values starting at 1 (not e.g. repeated-byte patterns) so this can
    # never accidentally include a real default key like FFFFFFFFFFFF.
    dummy_keys = [i.to_bytes(6, "big") for i in range(1, 5001)]
    monkeypatch.setattr("tools.nfc.nfc.all_keys", lambda: dummy_keys)
    _find_classic_tag(tool, ctx)
    assert tool._classic_attack_running is True
    tool.on_key(ctx, "BACK")
    _wait_for_attack(tool)
    assert tool._classic_attack_result.truncated is True
    assert tool._screen == "read_classic_attack"
    tool.deinit(ctx)


def test_back_after_attack_result_restarts_scanning(tool, ctx):
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    tool.on_key(ctx, "BACK")
    assert tool._screen == "read"
    tool.deinit(ctx)


def test_render_attack_screen_before_any_run_does_not_crash(tool, ctx):
    tool.init(ctx)
    tool._screen = "read_classic_attack"
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    tool.deinit(ctx)


def test_classic_attack_worker_exception_shows_an_error_not_a_blank_screen(tool, ctx):
    """The real bug this guards against (issue #224 follow-up, 2026-12-01,
    found on a real device): an uncaught HAL exception mid-attack used to
    leave `_classic_attack_result` permanently None with `_classic_attack_
    running` already False, which rendered as nothing but the header and an
    "ESC Back" footer -- indistinguishable from a frozen tool."""
    _enter_read_and_stop_scanning(tool, ctx)

    def _boom(*a, **k):
        raise RuntimeError("simulated transient SPI/field hiccup")

    import tools.nfc.nfc as nfc_module
    original = nfc_module.run_dictionary_attack
    nfc_module.run_dictionary_attack = _boom
    try:
        tool._handle_found_tag(dict(_CLASSIC_TAG))
        _wait_for_attack(tool)
    finally:
        nfc_module.run_dictionary_attack = original

    assert tool._classic_attack_result is None
    assert tool._classic_attack_error is not None
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # error state must not crash
    tool.deinit(ctx)


def test_classic_attack_retry_after_error_starts_a_fresh_attempt(tool, ctx):
    _enter_read_and_stop_scanning(tool, ctx)
    tool._classic_attack_tag = dict(_CLASSIC_TAG)
    tool._classic_attack_error = "simulated transient SPI/field hiccup"
    tool._classic_attack_running = False
    tool._screen = "read_classic_attack"

    tool.on_key(ctx, "KEY1")   # Retry
    assert tool._classic_attack_running is True
    assert tool._classic_attack_error is None
    _wait_for_attack(tool)
    assert tool._classic_attack_result is not None
    tool.deinit(ctx)


def test_classic_attack_error_back_restarts_scanning(tool, ctx):
    _enter_read_and_stop_scanning(tool, ctx)
    tool._classic_attack_tag = dict(_CLASSIC_TAG)
    tool._classic_attack_error = "simulated transient SPI/field hiccup"
    tool._classic_attack_running = False
    tool._screen = "read_classic_attack"

    tool.on_key(ctx, "BACK")
    assert tool._screen == "read"
    tool.deinit(ctx)


# --------------------------------------------------------------------------- #
# Key Attack result -> per-sector detail (richer than a 4-number summary,     #
# issue #224 follow-up, 2026-12-01: real-hardware user feedback was that the  #
# result screen showed far less than Flipper's own successful-read screen)   #
# --------------------------------------------------------------------------- #


def test_result_screen_lists_every_sector_with_its_discovered_key(tool, ctx):
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    result = tool._classic_attack_result
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    assert len(tool._classic_sector_table.rows) == result.sectors_total
    cracked_row = next(r for r in tool._classic_sector_table.rows if r[0] == "00")
    # exactly one of Key A / Key B is ever known (the attack stops at the
    # first match, mirroring real Flipper behaviour -- see _classic.py)
    assert {cracked_row[1], cracked_row[2]} != {"-"}
    tool.deinit(ctx)


def test_up_down_move_the_sector_selection_and_clamp_at_the_edges(tool, ctx):
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    total = tool._classic_attack_result.sectors_total
    tool.on_key(ctx, "UP")
    assert tool._classic_sector_sel == 0   # clamped, cannot go below 0
    for _ in range(total + 5):
        tool.on_key(ctx, "DOWN")
    assert tool._classic_sector_sel == total - 1   # clamped at the last sector
    tool.deinit(ctx)


def test_ok_on_a_cracked_sector_opens_its_block_detail(tool, ctx):
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    tool._classic_sector_sel = 0   # sector 0 is always cracked (FFFFFFFFFFFF)
    tool.on_key(ctx, "OK")
    assert tool._screen == "read_classic_sector"
    assert tool._classic_sector_detail == 0
    sector0 = tool._classic_attack_result.sectors[0]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)   # sector detail render must not crash
    assert len(tool._classic_block_table.rows) == len(sector0.blocks)
    tool.deinit(ctx)


def test_ok_on_an_uncracked_sector_does_nothing(tool, ctx):
    from tools.nfc._classic import SectorResult
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    result = tool._classic_attack_result
    # The mock HAL's bundled keys are all crackable (issue #224 follow-up,
    # 2026-12-01: the real system dictionary happens to include every demo
    # key the mock uses), so force a sector to its real "key not found"
    # shape instead of relying on one of the mock's sectors staying uncracked.
    result.sectors[2] = SectorResult(sector=2)
    tool._classic_sector_sel = 2
    tool.on_key(ctx, "OK")
    assert tool._screen == "read_classic_attack"   # stayed put, nothing to show
    tool.deinit(ctx)


def test_back_from_sector_detail_returns_to_the_result_list(tool, ctx):
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    tool._classic_sector_sel = 0
    tool.on_key(ctx, "OK")
    assert tool._screen == "read_classic_sector"
    tool.on_key(ctx, "BACK")
    assert tool._screen == "read_classic_attack"
    tool.deinit(ctx)


def test_sector_detail_blocks_show_the_real_bytes_and_trailer_key(tool, ctx):
    _find_classic_tag(tool, ctx)
    _wait_for_attack(tool)
    tool._classic_sector_sel = 0
    tool.on_key(ctx, "OK")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img)
    sector0 = tool._classic_attack_result.sectors[0]
    trailer_block = max(sector0.blocks)
    rows_by_block = {r[0]: r for r in tool._classic_block_table.rows}
    trailer_row = rows_by_block[f"{trailer_block:02d}"]
    assert trailer_row[1] == sector0.blocks[trailer_block].hex().upper()
    assert trailer_row[2] == "Trail"
    assert rows_by_block["00"][2] == "Mfg"
    tool.deinit(ctx)


def test_emulating_caps_the_ui_frame_rate_and_releases_it_afterwards(tool, ctx, monkeypatch):
    """Round 31: replies to a reader have a ~5 ms deadline, and the 30 FPS UI
    loop starves the emulation thread of the GIL -- so while emulating, the
    tool asks the main loop to render at a low rate (only animations suffer),
    and gives the frame rate back as soon as emulation ends."""
    import threading
    running = threading.Event()

    def blocking_emulate(tag, stop, on_event=None):
        running.set()
        while not stop():
            time.sleep(0.002)

    monkeypatch.setattr(ctx.hal, "nfc_emulate", blocking_emulate)
    tool.init(ctx)
    assert ctx.ui_fps_cap is None
    tool._start_emulate({"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0}, "home")
    assert running.wait(2.0)
    from tools.nfc.nfc import _EMULATE_UI_FPS
    assert ctx.ui_fps_cap == pytest.approx(_EMULATE_UI_FPS)
    assert 0 < _EMULATE_UI_FPS <= 0.5     # a reader session must rarely meet a frame
    tool._stop_emulate()
    _wait_until_not_running(tool)
    assert ctx.ui_fps_cap is None
    tool.deinit(ctx)


def test_the_frame_cap_is_released_even_if_emulation_fails(tool, ctx, monkeypatch):
    def failing_emulate(tag, stop, on_event=None):
        raise RuntimeError("chip not responding")

    monkeypatch.setattr(ctx.hal, "nfc_emulate", failing_emulate)
    tool.init(ctx)
    tool._start_emulate({"uid": "04:AB:CD:EF", "atqa": "00:04", "sak": 0}, "home")
    _wait_until_not_running(tool)
    assert tool._emulate_error == "chip not responding"
    assert ctx.ui_fps_cap is None
    tool.deinit(ctx)


def test_default_saved_tag_name_is_tag_underscore_uid():
    from tools.nfc.nfc import _tag_file_name
    assert _tag_file_name({"uid": "04:81:B9:52:D6:2A:81"}) == "tag_0481B952D62A81"
    assert _tag_file_name({"uid": "47:19:44:3E"}) == "tag_4719443E"


def test_default_saved_tag_name_survives_the_library_name_cleaning():
    from tools.nfc._library import clean_name
    from tools.nfc.nfc import _tag_file_name
    name = _tag_file_name({"uid": "04:81:B9:52:D6:2A:81"})
    assert clean_name(name) == name   # '_' must not be stripped, or the file would not be tag_*.nfc


# --------------------------------------------------------------------------- #
# GET_VERSION for Saved -> Mimic (round 31 follow-up)
# --------------------------------------------------------------------------- #
# A saved NTAG `.nfc` records `NTAG/Ultralight type` but not the raw
# GET_VERSION reply, so the emulation never answered 0x60. Readers then guessed:
# Proxmark printed "Unknown"/the wrong NTAG size, Flipper flipped between
# "NTAG203" and "MIFARE Classic" (0x60 is also the Classic AUTH-A command).

def _ntag_file(ntag_type):
    from tools.nfc._nfcfile import build_ntag_ultralight
    return build_ntag_ultralight(
        bytes.fromhex("0481B952D62A81"), bytes.fromhex("4400"), 0x00,
        ntag_type, [bytes(4)] * 8, True)


@pytest.mark.parametrize("chip,expected", [
    ("NTAG213", "00 04 04 02 01 00 0F 03"),
    ("NTAG215", "00 04 04 02 01 00 11 03"),   # byte-for-byte what the real card answered (round 11)
    ("NTAG216", "00 04 04 02 01 00 13 03"),
])
def test_saved_ntag_file_yields_the_get_version_bytes_of_its_type(chip, expected):
    from tools.nfc.nfc import _tag_from_nfc_file
    tag = _tag_from_nfc_file(_ntag_file(chip))
    assert tag["version"] == bytes.fromhex(expected.replace(" ", ""))


def test_every_known_chip_round_trips_through_its_reconstructed_version():
    from tools.nfc.nfc import _CHIP_NAMES, _chip_name, _tag_from_nfc_file
    for name in _CHIP_NAMES.values():
        tag = _tag_from_nfc_file(_ntag_file(name))
        assert _chip_name(tag["version"]) == name


def test_saved_file_without_a_known_ntag_type_gets_no_made_up_version():
    from tools.nfc.nfc import _tag_from_nfc_file
    assert "version" not in _tag_from_nfc_file(_ntag_file(None))
    assert "version" not in _tag_from_nfc_file(_ntag_file("SomeChipWeNeverHeardOf"))
