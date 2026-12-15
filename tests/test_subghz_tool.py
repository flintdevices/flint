"""Sub-GHz tool: contract, Home, and the screens added in later tasks."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import time

import pytest
from PIL import Image

from flint.core.context import FlintContext
from flint.core.registry import Registry
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from tools.rf._subfile import SubFile
from tools.rf._sublibrary import SubLibrary


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


@pytest.fixture
def lib(tmp_path):
    return SubLibrary(tmp_path)


@pytest.fixture
def tool(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    t.init(ctx)
    yield t
    t.deinit(ctx)


def _render(t):
    img = Image.new("RGB", (320, 170))
    t.render(ScaledDraw(img), img)
    return img


def _wait(pred, timeout=2.0):
    end = time.time() + timeout
    while not pred() and time.time() < end:
        time.sleep(0.01)
    return pred()


def test_tool_registered():
    reg = Registry()
    reg.discover("tools")
    t = reg.get("subghz")
    assert t is not None and t.category == "RF" and t.name == "Sub-GHz"


def test_init_returns_under_16ms(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    start = time.perf_counter()
    t.init(ctx)
    elapsed = time.perf_counter() - start
    t.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms"


def test_deinit_idempotent(tool, ctx):
    tool.deinit(ctx)
    tool.deinit(ctx)


def test_home_renders_and_back_exits(tool, ctx):
    _render(tool)
    assert tool.on_key(ctx, "BACK") == "BACK"


def test_home_navigation_opens_each_screen(tool, ctx):
    from tools.rf import subghz
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._READ
    tool.on_key(ctx, "BACK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._RAW
    tool.on_key(ctx, "BACK")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._BROWSE


def test_home_shows_a_no_radio_alert(tool, ctx):
    assert _wait(lambda: tool._has_radio is not None)   # let the probe worker finish first
    before = _render(tool).tobytes()
    tool._has_radio = False
    assert _render(tool).tobytes() != before
    tool.on_key(ctx, "OK")                       # Read is disabled
    from tools.rf import subghz
    assert tool._screen == subghz._HOME


def test_send_marks_sent_and_blocks_unsupported(tool, ctx):
    tool._start_send(SubFile(frequency=433_920_000, raw=[350, -1050]))
    assert tool._sending
    assert _wait(lambda: not tool._sending)
    assert tool._sent_at is not None
    tool._start_send(SubFile(frequency=433_920_000, protocol="KeeLoq", bits=66, key=1))
    assert not tool._sending and "KeeLoq" in tool._notice


def test_save_name_flow_writes_a_file_and_asks_before_replacing(tool, ctx, lib, tmp_path):
    from tools.rf import subghz
    sub = SubFile(frequency=433_920_000, raw=[350, -1050])
    saved = []
    tool._ask_name(sub, "Gate", subghz._HOME, on_saved=saved.append)
    assert tool._screen == subghz._NAME
    _render(tool)
    tool.on_key(ctx, "OK")
    assert (tmp_path / "Gate.sub").exists() and saved and tool._screen == subghz._HOME
    tool._ask_name(sub, "Gate", subghz._HOME)
    tool.on_key(ctx, "OK")
    assert tool._modal is not None                  # replace?
    tool.on_key(ctx, "OK")                          # YES is focused first
    assert tool._screen == subghz._HOME


def _open_saved(tool, ctx):
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")


def test_saved_empty_state_renders(tool, ctx):
    _open_saved(tool, ctx)
    _render(tool)
    tool.on_key(ctx, "BACK")
    from tools.rf import subghz
    assert tool._screen == subghz._HOME


def test_saved_open_send_and_back(tool, ctx, lib):
    from tools.rf import subghz
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    before = _render(tool).tobytes()
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._FILE
    assert tool._action_labels[0] == "Send"         # OK = first slot = Send
    assert _render(tool).tobytes() != before
    tool.on_key(ctx, "OK")
    assert _wait(lambda: tool._sent_at is not None)
    tool.on_key(ctx, "BACK")
    assert tool._screen == subghz._BROWSE


def test_saved_unsupported_file_has_no_send_and_explains_why(tool, ctx, lib):
    lib.save(SubFile(frequency=433_920_000, protocol="KeeLoq", bits=66, key=5), "Keeloq")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    assert tool._action_labels == ["Rename", "Delete"]   # no Send slot
    _render(tool)


def test_saved_decode_raw_offers_to_save_the_protocol_key(tool, ctx, lib, tmp_path):
    """Momentum's "Decode" on a saved RAW file, absorbed into #216: Saved
    shows a Decode action for a RAW recording the registry recognizes, and
    it saves the result as a separate Key file without touching the RAW one."""
    from tools.rf import subghz
    from tools.rf.protocols import encode_came
    raw = [int(p) for p in encode_came(0x6AB234, bits=24, te=320).split()]
    lib.save(SubFile(frequency=433_920_000, raw=raw), "Gate RAW")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._FILE
    assert tool._action_labels[:2] == ["Send", "Decode"]
    tool.on_key(ctx, "KEY2")                        # Decode is slot 2 (key 5)
    assert tool._screen == subghz._NAME
    tool.on_key(ctx, "OK")                          # accept the suggested name
    assert tool._screen == subghz._FILE
    assert (tmp_path / "Gate RAW.sub").exists()      # original RAW untouched
    saved = [p for p in tmp_path.glob("CAME_*.sub")]
    assert len(saved) == 1
    from tools.rf._subfile import load
    decoded = load(saved[0])
    assert (decoded.protocol, decoded.key, decoded.bits) == ("CAME", 0x6AB234, 24)


def test_saved_decode_recognizes_a_rolling_code_without_destroying_the_raw_file(tool, ctx, lib, tmp_path):
    """Issue #278: Saved -> Decode now also tries the rolling-code registry
    (tools/rf/protocols.py's _ROLLING_REGISTRY). A rolling-code match has no
    flat "key" field (serial/counter instead) -- it must not be saved as an
    all-zero-key Key file (unsendable, and it would destroy the only copy of
    the capture): the RAW file stays untouched and the match is only
    surfaced via a notice."""
    from tools.rf import subghz
    from tools.rf.subghz_protocols.fiat_v0 import encode_with_key_fiat_v0

    key = bytes([0x11, 0x22, 0x33, 0x44, 0x08])  # serial + Unlock endbyte
    raw = [int(p) for p in encode_with_key_fiat_v0(key, 0xAABBCCDD, 71, 0).split()]
    lib.save(SubFile(frequency=433_920_000, raw=raw), "Fiat RAW")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._FILE
    assert tool._action_labels[:2] == ["Send", "Decode"]
    tool.on_key(ctx, "KEY2")                        # Decode is slot 2 (key 5)
    assert tool._screen == subghz._FILE             # no rename prompt
    assert tool._notice is not None and "Fiat V0" in tool._notice
    assert "11223344" in tool._notice.upper()
    assert (tmp_path / "Fiat RAW.sub").exists()
    assert list(tmp_path.glob("*.sub")) == [tmp_path / "Fiat RAW.sub"]  # nothing else saved


def test_saved_decode_is_absent_for_an_undecodable_raw_file(tool, ctx, lib):
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Noise")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    assert "Decode" not in tool._action_labels


def test_saved_unreadable_file_opens_with_the_reason(tool, ctx, tmp_path):
    (tmp_path / "Broken.sub").write_text("Filetype: nope\n")
    _open_saved(tool, ctx)
    _render(tool)
    tool.on_key(ctx, "OK")
    assert tool._file is None and "Not a Sub-GHz file" in tool._file_error
    _render(tool)


def test_saved_delete_slot_asks_first(tool, ctx, lib, tmp_path):
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    # Saved root: slot 1 = Download, slot 2 = Delete (ADR-0022)
    assert [label for label, _ in tool._browse_actions()] == ["Get DB", "Delete"]
    tool.on_key(ctx, "KEY2")
    assert tool._modal is not None
    tool.on_key(ctx, "BACK")                        # NO
    assert (tmp_path / "Gate.sub").exists()
    tool.on_key(ctx, "KEY2")
    tool.on_key(ctx, "OK")                          # YES
    assert not (tmp_path / "Gate.sub").exists()


def test_saved_rename_from_the_file_view(tool, ctx, lib, tmp_path):
    from pixie.widgets.string_editor import StringEditor
    from tools.rf import subghz
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "KEY2")                        # Rename is slot 2 (key 5)
    assert tool._screen == subghz._NAME
    tool._editor = StringEditor("Front gate")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._FILE
    assert (tmp_path / "Front gate.sub").exists() and not (tmp_path / "Gate.sub").exists()


def test_saved_folders_navigate(tool, ctx, lib, tmp_path):
    (tmp_path / "Flipper").mkdir()
    lib.save(SubFile(frequency=433_920_000, raw=[1, -1]), "Top")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")                          # "Flipper/" (dirs sort before files)
    assert tool._browse_screen.cwd == tmp_path / "Flipper"
    tool.on_key(ctx, "BACK")
    assert tool._browse_screen.cwd == tmp_path


def test_saved_root_download_row_opens_confirm_screen(tool, ctx):
    from tools.rf import subghz
    _open_saved(tool, ctx)
    assert tool._browse_actions()[0][0] == "Get DB"
    tool.on_key(ctx, "KEY1")
    assert tool._screen == subghz._DOWNLOAD
    assert tool._dl["state"] == "confirm"


def test_saved_download_row_says_update_once_database_exists(tool, ctx, lib):
    from tools.rf._subfile import save as save_sub
    db_file = lib.db_dir / "Garages" / "Honda.sub"
    db_file.parent.mkdir(parents=True)
    save_sub(db_file, SubFile(frequency=433_920_000, raw=[1, -1]))
    _open_saved(tool, ctx)
    assert tool._browse_actions()[0][0] == "Update"


def test_download_flow_confirm_running_done(tool, ctx, lib, monkeypatch, tmp_path):
    from tools.rf import _subdb, subghz

    def fake_download(dest, on_progress, should_stop=lambda: False):
        on_progress("list", 1, 1)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "Honda.sub").write_text("x")
        on_progress("download", 1, 1)
        return 1

    monkeypatch.setattr(_subdb, "download_database", fake_download)
    _open_saved(tool, ctx)
    tool.on_key(ctx, "KEY1")                        # "Download database"
    assert tool._screen == subghz._DOWNLOAD and tool._dl["state"] == "confirm"
    _render(tool)
    tool.on_key(ctx, "OK")                          # start
    assert _wait(lambda: tool._dl["state"] == "done")
    _render(tool)
    assert tool._dl["files"] == 1
    tool.on_key(ctx, "OK")                          # Browse
    assert tool._screen == subghz._BROWSE
    assert tool._lib.has_database()


def test_download_error_lets_the_user_retry(tool, ctx, monkeypatch):
    from tools.rf import _subdb, subghz

    def failing(dest, on_progress, should_stop=lambda: False):
        raise _subdb.DownloadError("Could not list files: no network")

    monkeypatch.setattr(_subdb, "download_database", failing)
    _open_saved(tool, ctx)
    tool.on_key(ctx, "KEY1")
    tool.on_key(ctx, "OK")
    assert _wait(lambda: tool._dl["state"] == "error")
    _render(tool)
    assert "no network" in tool._dl["error"]
    tool.on_key(ctx, "BACK")
    assert tool._screen == subghz._BROWSE


def test_downloaded_file_has_no_rename_or_delete(tool, ctx, lib):
    from tools.rf._subfile import save as save_sub
    db_file = lib.db_dir / "Honda.sub"
    db_file.parent.mkdir(parents=True)
    save_sub(db_file, SubFile(frequency=433_920_000, raw=[1, -1]))
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")                          # open "Community Database/" (only entry)
    tool.on_key(ctx, "DOWN")                        # ".." -> "Honda.sub"
    assert tool._browse_actions() == []            # no Delete slot for read-only files
    tool.on_key(ctx, "KEY1")
    assert tool._modal is None
    assert db_file.exists()


def test_downloaded_file_opened_hides_rename_and_delete_actions(tool, ctx, lib):
    from tools.rf import subghz
    from tools.rf._subfile import save as save_sub
    db_file = lib.db_dir / "Honda.sub"
    db_file.parent.mkdir(parents=True)
    save_sub(db_file, SubFile(frequency=433_920_000, raw=[1, -1]))
    tool._open_file(db_file)
    assert tool._screen == subghz._FILE
    labels = list(tool._action_labels)
    assert "Rename" not in labels and "Delete" not in labels
    tool.on_key(ctx, "KEY1")                        # no slot actions on the file view
    assert tool._modal is None and db_file.exists()


def _open_raw(tool, ctx):
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")


def test_raw_tune_record_stop_and_save(tool, ctx, tmp_path):
    from tools.rf import subghz
    _open_raw(tool, ctx)
    idle = _render(tool).tobytes()
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz == pytest.approx(433.97)
    tool.on_key(ctx, "OK")
    assert tool._recording
    assert _wait(lambda: tool._live_count > 0)
    rec = _render(tool).tobytes()
    tool.on_key(ctx, "OK")                           # STOP
    assert _wait(lambda: not tool._recording)
    assert tool._recorded is not None and tool._recorded.is_raw
    assert tool._action_labels == ["Send", "Save", "New"]
    done = _render(tool).tobytes()
    assert len({idle, rec, done}) == 3
    tool.on_key(ctx, "KEY2")                         # Save is slot 2 (key 5)
    assert tool._screen == subghz._NAME
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._RAW and tool._rec_saved
    assert list(tmp_path.glob("RAW_433.97_*.sub"))


def test_raw_record_beeps_once_captured(tool, ctx, monkeypatch):
    beeps = []
    monkeypatch.setattr(ctx.hal, "sound_notify", lambda **kw: beeps.append(kw))
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")                           # start recording
    assert _wait(lambda: tool._live_count > 0)
    tool.on_key(ctx, "OK")                           # STOP
    assert _wait(lambda: not tool._recording)
    assert tool._recorded is not None
    assert len(beeps) == 1


def test_raw_back_while_recording_discards(tool, ctx):
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")
    tool.on_key(ctx, "BACK")
    assert not tool._recording and tool._recorded is None


def test_raw_back_with_unsaved_recording_asks(tool, ctx):
    from tools.rf import subghz
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")
    _wait(lambda: tool._live_count > 0)
    tool.on_key(ctx, "OK")
    _wait(lambda: not tool._recording)
    tool.on_key(ctx, "BACK")
    assert tool._modal is not None
    tool.on_key(ctx, "OK")                           # YES, discard
    assert tool._screen == subghz._HOME


def test_raw_send_recording(tool, ctx):
    _open_raw(tool, ctx)
    tool.on_key(ctx, "OK")
    _wait(lambda: tool._live_count > 0)
    tool.on_key(ctx, "OK")
    _wait(lambda: not tool._recording)
    tool.on_key(ctx, "OK")                           # Send is focused
    assert _wait(lambda: tool._sent_at is not None)


def _start_read(tool, ctx):
    tool.on_key(ctx, "OK")          # Home -> Read (tune)
    tool.on_key(ctx, "OK")          # start listening


def test_read_collects_a_deduplicated_history(tool, ctx):
    from tools.rf import subghz
    tune = _render(tool).tobytes()
    _start_read(tool, ctx)
    assert tool._listening
    assert _wait(lambda: len(tool._history) >= 2)    # mock returns two distinct shapes
    assert len(tool._history) <= 3
    assert any(e.count > 1 for e in tool._history.entries)
    assert _render(tool).tobytes() != tune
    tool.on_key(ctx, "BACK")
    assert tool._modal is not None                    # unsaved signals
    tool.on_key(ctx, "OK")
    assert not tool._listening and len(tool._history) == 0
    assert tool._screen == subghz._READ


def test_read_beeps_on_every_new_signal(tool, ctx, monkeypatch):
    beeps = []
    monkeypatch.setattr(ctx.hal, "sound_notify", lambda **kw: beeps.append(kw))
    _start_read(tool, ctx)
    assert _wait(lambda: len(beeps) >= 2)


def test_read_detail_send_pauses_and_resumes_listening(tool, ctx):
    from tools.rf import subghz
    _start_read(tool, ctx)
    _wait(lambda: len(tool._history) >= 1)
    tool.on_key(ctx, "OK")                            # open newest
    assert tool._screen == subghz._DETAIL
    _render(tool)
    tool.on_key(ctx, "OK")                            # Send
    assert _wait(lambda: tool._sent_at is not None)
    assert _wait(lambda: tool._listening)
    tool.on_key(ctx, "BACK")
    assert tool._screen == subghz._READ


def test_read_detail_save_marks_entry_saved(tool, ctx, tmp_path):
    from tools.rf import subghz
    _start_read(tool, ctx)
    _wait(lambda: len(tool._history) >= 1)
    tool.on_key(ctx, "OK")
    entry = tool._detail
    tool.on_key(ctx, "KEY2")                        # Save is slot 2 (key 5)
    assert tool._screen == subghz._NAME
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._DETAIL and entry.saved
    assert list(tmp_path.glob("*.sub"))


def test_read_ignores_tuning_while_listening(tool, ctx):
    _start_read(tool, ctx)
    before = tool._freq_mhz
    tool.on_key(ctx, "RIGHT")
    assert tool._freq_mhz == before


def test_saved_file_slot_delete_asks_first(tool, ctx, lib, tmp_path):
    """ADR-0022: the file view's actions sit on keys 4–7; Delete confirms."""
    lib.save(SubFile(frequency=433_920_000, raw=[350, -1050]), "Gate")
    _open_saved(tool, ctx)
    tool.on_key(ctx, "OK")
    assert tool._action_labels == ["Send", "Rename", "Delete"]
    tool.on_key(ctx, "KEY3")
    assert tool._modal is not None and (tmp_path / "Gate.sub").exists()


# --- read: frequency hopping (issue #277) -----------------------------------

def test_toggle_hop_sets_state_and_resets_frequency(tool, ctx):
    from tools.rf.ism_frequencies import ISM_FREQUENCIES_MHZ
    _start_read(tool, ctx)
    tool._freq_mhz = 500.0   # arbitrary, not the hop table's first entry
    tool.on_key(ctx, "KEY2")
    assert tool._hopping is True
    assert tool._freq_mhz == ISM_FREQUENCIES_MHZ[0]
    assert tool._action_labels == ["Pause", "No Hop"]
    tool.on_key(ctx, "KEY2")
    assert tool._hopping is False
    assert tool._action_labels == ["Pause", "Hop"]


def test_advance_hop_frequency_cycles_the_table(tool, ctx):
    from tools.rf.ism_frequencies import ISM_FREQUENCIES_MHZ
    tool._freq_mhz = ISM_FREQUENCIES_MHZ[0]
    tool._advance_hop_frequency()
    assert tool._freq_mhz == ISM_FREQUENCIES_MHZ[1]
    tool._freq_mhz = ISM_FREQUENCIES_MHZ[-1]
    tool._advance_hop_frequency()
    assert tool._freq_mhz == ISM_FREQUENCIES_MHZ[0]   # wraps


def test_listen_loop_hops_when_no_signal(tool, ctx, monkeypatch):
    from tools.rf.ism_frequencies import ISM_FREQUENCIES_MHZ
    monkeypatch.setattr(ctx.hal, "rf_receive", lambda *a, **k: None)
    _start_read(tool, ctx)
    tool.on_key(ctx, "KEY2")   # enable hop
    start = tool._freq_mhz
    assert _wait(lambda: tool._freq_mhz != start)
    assert tool._freq_mhz in ISM_FREQUENCIES_MHZ


def test_listen_loop_pauses_hop_after_a_catch(tool, ctx, monkeypatch):
    from flint.hal.mock.rf import _MOCK_SIGNAL
    calls = {"n": 0}

    def fake_receive(freq_mhz, timeout_s=10.0, preset="ook"):
        # Only start "transmitting" once hopping is enabled, to avoid a race
        # against the listen thread's first iteration landing before the
        # KEY2 press below reaches it.
        if not tool._hopping:
            return None
        calls["n"] += 1
        return dict(_MOCK_SIGNAL) if calls["n"] == 1 else None

    monkeypatch.setattr(ctx.hal, "rf_receive", fake_receive)
    _start_read(tool, ctx)
    tool.on_key(ctx, "KEY2")   # enable hop
    assert _wait(lambda: len(tool._history) >= 1)
    assert tool._hop_pause_until > time.monotonic()
    freq_after_catch = tool._freq_mhz
    time.sleep(0.05)
    assert tool._freq_mhz == freq_after_catch   # still in the post-catch grace window


# --- freq analyzer (issue #141) --------------------------------------------

def _enter_spectrum(tool, ctx):
    from tools.rf import subghz
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._SPECTRUM


def test_home_navigation_opens_freq_analyzer(tool, ctx):
    _enter_spectrum(tool, ctx)


def test_spectrum_renders_on_an_empty_initial_snapshot(tool, ctx):
    _enter_spectrum(tool, ctx)
    assert tool._spec_peak_idx is None
    assert all(v is None for v in tool._spec_values)
    _render(tool)   # must not raise with an all-None snapshot


def test_spectrum_init_returns_under_16ms(ctx, lib):
    from tools.rf.subghz import SubGhzTool
    t = SubGhzTool(library=lib)
    start = time.perf_counter()
    t.init(ctx)
    elapsed = time.perf_counter() - start
    t._home_select(3)   # enter the Freq Analyzer page without a worker started yet
    t.deinit(ctx)
    assert elapsed < 0.016, f"init took {elapsed * 1000:.1f}ms"


def test_spectrum_ok_toggles_sweep_start_and_stop(tool, ctx):
    _enter_spectrum(tool, ctx)
    assert tool._spec_running is False
    tool.on_key(ctx, "OK")
    assert tool._spec_running is True
    assert _wait(lambda: tool._spec_peak_idx is not None, timeout=5.0)   # worker published a snapshot
    tool.on_key(ctx, "OK")
    assert tool._spec_running is False


def test_spectrum_zoom_in_and_out_change_displayed_range(tool, ctx):
    from tools.rf import subghz
    _enter_spectrum(tool, ctx)
    span0 = tool._spec_hi - tool._spec_lo

    tool.on_key(ctx, "KEY1")   # zoom in -> narrower span
    span_in = tool._spec_hi - tool._spec_lo
    assert span_in < span0

    tool.on_key(ctx, "KEY2")
    tool.on_key(ctx, "KEY2")   # zoom out twice -> wider than the original
    span_out = tool._spec_hi - tool._spec_lo
    assert span_out > span0

    # clamped at both ends of the configured zoom levels
    for _ in range(len(subghz._SPEC_ZOOM_SPANS_MHZ)):
        tool.on_key(ctx, "KEY1")
    assert tool._spec_zoom_idx == len(subghz._SPEC_ZOOM_SPANS_MHZ) - 1
    for _ in range(len(subghz._SPEC_ZOOM_SPANS_MHZ)):
        tool.on_key(ctx, "KEY2")
    assert tool._spec_zoom_idx == 0


def test_spectrum_back_stops_sweep_and_returns_home(tool, ctx):
    from tools.rf import subghz
    _enter_spectrum(tool, ctx)
    tool.on_key(ctx, "OK")
    assert tool._spec_running is True
    tool.on_key(ctx, "BACK")
    assert tool._screen == subghz._HOME
    assert tool._spec_running is False


def test_spectrum_no_radio_disables_entry(tool, ctx):
    from tools.rf import subghz
    assert _wait(lambda: tool._has_radio is not None)
    tool._has_radio = False
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "DOWN")
    tool.on_key(ctx, "OK")
    assert tool._screen == subghz._HOME
