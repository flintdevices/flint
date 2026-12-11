import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from flint.ui.theme import Theme


def _make_ctx():
    return FlintContext(hal=get_hal())


def _make_ctx_with_keyboard():
    from flint.hal.capabilities import DeviceCapabilities
    ctx = FlintContext(hal=get_hal())
    _orig_caps = ctx.hal.capabilities
    kb_caps = DeviceCapabilities(
        has_keyboard=True,
        display_width=ctx.capabilities.display_width,
        display_height=ctx.capabilities.display_height,
    )
    ctx.hal.capabilities = lambda: kb_caps
    return ctx


def _render(tool, ctx=None):
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    tool.render(draw, img, Theme())
    return img


def test_tool_has_required_attributes():
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    assert t.id == "file_manager"
    assert t.name == "File Manager"
    assert t.category == "System"


def test_init_creates_browser(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path  # override root for test isolation
    t.init(ctx)
    assert t._state == _State.BROWSE
    assert t._browser is not None


def test_back_in_browse_returns_back(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    result = t.on_key(ctx, "BACK")
    assert result == "BACK"


def test_render_browse_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    _render(t, ctx)  # must not raise


def test_deinit_is_idempotent(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.deinit(ctx)
    t.deinit(ctx)  # must not raise


def test_ok_on_file_enters_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("hi")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    # navigate to file (it's after ".." in the list)
    t.on_key(ctx, "DOWN")   # move to hello.txt
    t.on_key(ctx, "OK")
    assert t._state == _State.ACTION_MENU


def test_key1_on_dotdot_entry_does_not_open_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "sub").mkdir()
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path / "sub"
    t.init(ctx)
    assert t._browser.focused_entry.name == ".."
    t.on_key(ctx, "KEY1")
    assert t._state == _State.BROWSE


def test_action_signal_enters_action_menu(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "file.txt").write_text("x")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")  # skip ".." to focus a real entry
    t.on_key(ctx, "KEY1")
    assert t._state == _State.ACTION_MENU


def test_back_in_action_menu_returns_to_browse(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "file.txt").write_text("x")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")  # skip ".." to focus a real entry
    t.on_key(ctx, "KEY1")
    assert t._state == _State.ACTION_MENU
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_action_menu_for_dir_excludes_open_edit(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "subdir").mkdir()
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus subdir
    t.on_key(ctx, "KEY1")
    assert t._context_menu is not None
    assert "Open/Edit" not in t._context_menu._items


def test_action_menu_for_file_includes_open_edit(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "hello.txt").write_text("hi")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus hello.txt
    t.on_key(ctx, "KEY1")
    assert t._context_menu is not None
    assert "Open/Edit" in t._context_menu._items


def test_render_action_menu_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "KEY1")
    _render(t, ctx)  # must not raise


def _enter_rename(tmp_path, filename="hello.txt"):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / filename).write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx_with_keyboard()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus file
    t.on_key(ctx, "KEY1")   # action menu
    # select Rename (index 2 — New Folder=0, Open/Edit=1)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.RENAME
    return t, ctx, tmp_path


def test_rename_enters_rename_state(tmp_path):
    _enter_rename(tmp_path)


def test_rename_ok_renames_file(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_rename(tmp_path)
    # editor pre-filled with "hello.txt"; commit as-is
    t.on_key(ctx, "OK")
    assert t._state == _State.BROWSE


def test_rename_actually_renames_on_disk(tmp_path):
    t, ctx, root = _enter_rename(tmp_path, "old.txt")
    # clear the editor and type new name
    editor = t._rename_editor
    for _ in range(len("old.txt")):
        editor.on_key("BACKSPACE")
    for ch in "new.txt":
        editor.on_key(ch)
    t.on_key(ctx, "OK")
    assert (root / "new.txt").exists()
    assert not (root / "old.txt").exists()


def test_rename_back_cancels(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_rename(tmp_path)
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE
    assert (root / "hello.txt").exists()


def test_rename_empty_name_shows_error(tmp_path):
    t, ctx, root = _enter_rename(tmp_path)
    editor = t._rename_editor
    for _ in range(len("hello.txt")):
        editor.on_key("BACKSPACE")
    t.on_key(ctx, "OK")
    assert t._error is not None
    assert "empty" in t._error.lower()


def test_rename_render_does_not_raise(tmp_path):
    t, ctx, _ = _enter_rename(tmp_path)
    _render(t, ctx)


def _enter_delete(tmp_path, is_dir=False):
    from tools.system.file_manager import FileManagerTool
    if is_dir:
        (tmp_path / "subdir").mkdir()
    else:
        (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")    # focus item
    t.on_key(ctx, "KEY1")    # action menu
    # Delete is last item; navigate to it
    assert t._context_menu is not None
    for _ in range(len(t._context_menu._items) - 1):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")      # select Delete
    return t, ctx, tmp_path


def test_delete_shows_modal(tmp_path):
    t, ctx, _ = _enter_delete(tmp_path)
    assert t._modal is not None and t._modal.active


def test_delete_confirmed_removes_file(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_delete(tmp_path)
    t.on_key(ctx, "OK")   # confirm YES
    assert not (root / "hello.txt").exists()
    assert t._state == _State.BROWSE


def test_delete_cancelled_keeps_file(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, root = _enter_delete(tmp_path)
    t.on_key(ctx, "BACK")   # cancel
    assert (root / "hello.txt").exists()
    assert t._state == _State.BROWSE


def test_delete_non_empty_dir_shows_error(tmp_path):
    from tools.system.file_manager import FileManagerTool
    outer = tmp_path / "outer"
    outer.mkdir()
    (outer / "file.txt").write_text("x")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")    # focus outer
    t.on_key(ctx, "KEY1")
    assert t._context_menu is not None
    for _ in range(len(t._context_menu._items) - 1):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")      # select Delete
    t.on_key(ctx, "OK")      # confirm
    assert t._error is not None
    assert "not empty" in t._error.lower()


def test_delete_render_with_modal_does_not_raise(tmp_path):
    t, ctx, _ = _enter_delete(tmp_path)
    _render(t, ctx)


def test_move_enters_move_state(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    # Move is index 3 for files (New Folder=0, Open/Edit=1, Rename=2, Move=3)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.MOVE


def test_move_key1_moves_file(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "hello.txt").write_text("content")
    dest = tmp_path / "dest"
    dest.mkdir()
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path / "src"
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus hello.txt
    t.on_key(ctx, "KEY1")   # open action menu
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")     # enter MOVE
    # _move_browser is now showing tmp_path/src root; navigate to dest
    # Simulate selecting dest by directly setting it:
    t._move_browser._cwd = dest
    t._move_browser._load_entries()
    t.on_key(ctx, "KEY1")   # "Move here"
    assert (dest / "hello.txt").exists()
    assert not (tmp_path / "src" / "hello.txt").exists()
    assert t._state == _State.BROWSE


def test_move_back_cancels(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE
    assert (tmp_path / "hello.txt").exists()


def test_move_render_does_not_raise(tmp_path):
    from tools.system.file_manager import FileManagerTool
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    _render(t, ctx)


def _enter_details(tmp_path):
    from tools.system.file_manager import FileManagerTool, _State
    (tmp_path / "hello.txt").write_text("content")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    # Details is index 4 for files (New Folder=0, Open/Edit=1, Rename=2, Move=3, Details=4)
    for _ in range(4):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.DETAILS
    return t, ctx, tmp_path


def test_details_enters_details_state(tmp_path):
    _enter_details(tmp_path)


def test_details_back_returns_to_browse(tmp_path):
    from tools.system.file_manager import _State
    t, ctx, _ = _enter_details(tmp_path)
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_details_md5_eventually_populated(tmp_path):
    import time
    t, ctx, root = _enter_details(tmp_path)
    # Wait for background thread (up to 2 seconds)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._details_ready:
        time.sleep(0.05)
    assert t._details_ready
    assert t._details_md5 is not None
    assert len(t._details_md5) == 32  # MD5 hex digest


def test_details_render_does_not_raise(tmp_path):
    t, ctx, _ = _enter_details(tmp_path)
    _render(t, ctx)


def _enter_editor(tmp_path, content="line one\nline two\nline three"):
    from tools.system.file_manager import FileManagerTool
    f = tmp_path / "edit_me.txt"
    f.write_text(content)
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")   # focus edit_me.txt
    t.on_key(ctx, "KEY1")   # action menu
    t.on_key(ctx, "DOWN")   # skip New Folder (index 0)
    t.on_key(ctx, "OK")     # Open/Edit (index 1)
    return t, ctx, tmp_path, f


def test_editor_enters_editor_state(tmp_path):
    import time
    from tools.system.file_manager import _State
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert t._state == _State.EDITOR
    assert t._lines_ready


def test_editor_loads_lines(tmp_path):
    import time
    t, ctx, _, _ = _enter_editor(tmp_path, "alpha\nbeta\ngamma")
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert t._lines == ["alpha", "beta", "gamma"]


def test_editor_binary_file_shows_error(tmp_path):
    from tools.system.file_manager import FileManagerTool
    import time
    f = tmp_path / "bin.dat"
    f.write_bytes(b"hello\x00world")
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")
    t.on_key(ctx, "KEY1")
    t.on_key(ctx, "DOWN")   # skip New Folder (index 0)
    t.on_key(ctx, "OK")     # Open/Edit (index 1)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert t._editor_error is not None
    assert "binary" in t._editor_error.lower()


def test_editor_truncates_at_500_lines(tmp_path):
    import time
    content = "\n".join(f"line {i}" for i in range(600))
    t, ctx, _, _ = _enter_editor(tmp_path, content)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    assert len(t._lines) == 500
    assert t._editor_truncated


def test_editor_key2_saves(tmp_path):
    import time
    t, ctx, _, f = _enter_editor(tmp_path, "original")
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    t._lines[0] = "changed"
    t._editor_dirty = True
    t.on_key(ctx, "KEY1")
    assert f.read_text() == "changed"
    from tools.system.file_manager import _State
    assert t._state == _State.BROWSE


def test_editor_back_with_dirty_shows_modal(tmp_path):
    import time
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    t._editor_dirty = True
    t.on_key(ctx, "BACK")
    assert t._modal is not None and t._modal.active


def test_editor_back_clean_returns_to_browse(tmp_path):
    import time
    from tools.system.file_manager import _State
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    t.on_key(ctx, "BACK")
    assert t._state == _State.BROWSE


def test_editor_render_does_not_raise(tmp_path):
    import time
    t, ctx, _, _ = _enter_editor(tmp_path)
    deadline = time.time() + 2.0
    while time.time() < deadline and not t._lines_ready:
        time.sleep(0.05)
    _render(t, ctx)


def test_browse_action_bar_uses_board_slot_geometry(tmp_path):
    from unittest.mock import patch
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    with patch.object(t._browser, "render", wraps=t._browser.render) as browser_render:
        _render(t, ctx)
    _, kwargs = browser_render.call_args
    assert kwargs.get("slot_centers") == ctx.capabilities.action_slot_centers
    assert kwargs.get("slot_key_labels") == ctx.capabilities.action_slot_key_labels


# --- Loot shortcut + loot-aware Details (folded in from the former
# standalone "Loot Browser" tool — ADR-0034, single-file-browser decision) ---

def test_key2_jumps_browser_to_loot_dir(tmp_path):
    from tools.system.file_manager import FileManagerTool
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    loot_dir = tmp_path / "loot"
    t._loot_dir = loot_dir
    t.init(ctx)
    t.on_key(ctx, "KEY2")
    assert t._browser.cwd == loot_dir
    assert loot_dir.is_dir()


def _make_pcap(tmp_path, link_type=1):
    import struct
    header = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, link_type)
    eth = b"\xff" * 6 + b"\x00" * 6 + b"\x08\x00" + b"\x00" * 20
    rec = struct.pack("<IIII", 0, 0, len(eth), len(eth)) + eth
    path = tmp_path / "capture.pcap"
    path.write_bytes(header + rec)
    return path


def _make_hccapx(tmp_path):
    essid = b"TestNet"
    data = b"HCPX" + b"\x00" * 4 + b"\x00" + bytes([len(essid)]) + essid.ljust(32, b"\x00")
    data += b"\x00" * 17  # keyver(1) + keymic(16) -> offset 59
    data += bytes(range(6))  # mac_ap (6 bytes) at offset 59..65
    path = tmp_path / "handshake.hccapx"
    path.write_bytes(data)
    return path


def _make_cap(tmp_path):
    # Same libpcap container as .pcap but with no parseable 802.11 beacon --
    # exercises the "Unknown" fallback path of _extract_beacon.
    import struct
    header = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 105)
    frame = b"\x08\x00" + b"\x00" * 22  # too short to be a valid beacon body
    rec = struct.pack("<IIII", 0, 0, len(frame), len(frame)) + frame
    path = tmp_path / "wifi.cap"
    path.write_bytes(header + rec)
    return path


def _make_sub(tmp_path):
    text = (
        "Filetype: Flipper SubGhz RAW File\n"
        "Version: 1\n"
        "Frequency: 433920000\n"
        "Preset: FuriHalSubGhzPresetOok650Async\n"
        "Protocol: RAW\n"
        "RAW_Data: 100 -100 200 -200\n"
    )
    path = tmp_path / "signal.sub"
    path.write_text(text)
    return path


def _make_nfc(tmp_path):
    text = (
        "Filetype: Flipper NFC device\n"
        "Version: 4\n"
        "Device type: NTAG/Ultralight\n"
        "UID: 04 11 22 33 44 55 66\n"
        "ATQA: 00 44\n"
        "SAK: 00\n"
    )
    path = tmp_path / "tag.nfc"
    path.write_text(text)
    return path


def _make_loot_json(tmp_path):
    import json
    path = tmp_path / "card.json"
    path.write_text(json.dumps({"uid": "AA:BB:CC", "type": "Mifare Classic"}))
    return path


def _enter_details_for(tmp_path, make_fixture):
    from tools.system.file_manager import FileManagerTool, _State
    make_fixture(tmp_path)
    t = FileManagerTool()
    ctx = _make_ctx()
    t._root = tmp_path
    t.init(ctx)
    t.on_key(ctx, "DOWN")  # skip ".." to focus the fixture file
    t.on_key(ctx, "KEY1")
    for _ in range(4):
        t.on_key(ctx, "DOWN")
    t.on_key(ctx, "OK")
    assert t._state == _State.DETAILS
    return t, ctx


def test_details_shows_loot_cards_for_every_recognized_extension(tmp_path):
    for make in (_make_pcap, _make_hccapx, _make_cap, _make_sub, _make_nfc, _make_loot_json):
        sub = tmp_path / make.__name__
        sub.mkdir()
        t, ctx = _enter_details_for(sub, make)
        assert t._details_loot_cards is not None
        _render(t, ctx)  # must not raise
        t.on_key(ctx, "BACK")
        assert t._state.name == "BROWSE"


def test_details_nfc_extracts_uid(tmp_path):
    t, ctx = _enter_details_for(tmp_path, _make_nfc)
    values = [c.value for c in t._details_loot_cards]
    assert any("04" in (v or "") for v in values)


def test_details_sub_extracts_frequency(tmp_path):
    t, ctx = _enter_details_for(tmp_path, _make_sub)
    values = [c.value for c in t._details_loot_cards]
    assert any("433.920" in (v or "") for v in values)


def test_details_unrecognized_extension_falls_back_to_generic_grid(tmp_path):
    t, ctx = _enter_details_for(tmp_path, lambda p: (p / "blob.bin").write_bytes(bytes(range(32))))
    assert t._details_loot_cards is None
