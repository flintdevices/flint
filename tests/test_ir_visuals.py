"""Visual layer of the IR tools: each state renders, differs from the others, and
the IR Remote flow (learn -> save -> send) works against the mock HAL."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import threading
import time

import pytest
from PIL import Image, ImageChops

from flint.core.context import FlintContext
from flint.display.config import ScaledDraw
from flint.hal.factory import get_hal
from tools.ir._library import DB_DIRNAME, Library
from tools.ir import _universal as universal
from tools.ir._visuals import durations_of, signal_detail
from tools.ir.ir_remote import IrRemoteTool
from tools.ir.tvbgone import TvBGoneTool


@pytest.fixture
def ctx():
    return FlintContext(hal=get_hal())


def _shot(tool):
    img = Image.new("RGB", (320, 170))
    tool.render(ScaledDraw(img, 1), img)
    return img


def _differs(a, b):
    return ImageChops.difference(a, b).getbbox() is not None


def _wait(cond, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


# ------------------------------ helpers ------------------------------------

def test_durations_alternate_signs_and_skip_zero():
    assert durations_of(b"\x00\x10\x00\x20\x00\x30") == [16, -32, 48]


def test_signal_detail_mentions_pulses_and_carrier():
    text = signal_detail(b"\x03\xe8\x03\xe8", 38000)
    assert "38 kHz" in text and "2 pulses" in text and "2 ms" in text


# ------------------------------ tv-b-gone ----------------------------------

def test_tvbgone_states_all_render_and_differ(ctx):
    t = TvBGoneTool()
    t.init(ctx)
    shots = {"idle": _shot(t)}
    t._cur_data = b"\x01\x00\x01\x00\x01\x00"
    t._total, t._index, t._cur_name = 10, 3, "Sony_001"
    t._state = "running"
    shots["running"] = _shot(t)
    t._state = "paused"
    shots["paused"] = _shot(t)
    t._state, t._sent, t._failed = "done", 10, 0
    shots["done"] = _shot(t)
    t._failed, t._error = 2, "ENODEV: no such device"
    shots["done_errors"] = _shot(t)
    t._state = "error"
    shots["error"] = _shot(t)
    names = list(shots)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert _differs(shots[a], shots[b]), f"{a} and {b} look identical"


def test_tvbgone_running_animates_with_clock(ctx, monkeypatch):
    t = TvBGoneTool()
    t.init(ctx)
    t._state, t._total, t._cur_data = "running", 5, b"\x01\x00\x01\x00"
    monkeypatch.setattr("tools.ir._visuals.time.monotonic", lambda: 0.0)
    a = _shot(t)
    monkeypatch.setattr("tools.ir._visuals.time.monotonic", lambda: 0.4)
    b = _shot(t)
    assert _differs(a, b)


# ------------------------------ ir remote ----------------------------------

@pytest.fixture
def lib(tmp_path):
    return Library(user_root=tmp_path / "user")


def _tool(ctx, lib):
    t = IrRemoteTool(library=lib)
    t.init(ctx)
    return t


def _type(t, ctx, text):
    for ch in text:
        t.on_key(ctx, ch)


def test_remote_registered_and_init_fast(ctx, lib):
    from flint.core.registry import Registry
    reg = Registry()
    reg.discover("tools")
    assert reg.get("ir_remote") is not None
    t = IrRemoteTool(library=lib)
    start = time.perf_counter()
    t.init(ctx)
    assert time.perf_counter() - start < 0.016
    t.deinit(ctx)
    t.deinit(ctx)


def test_universal_categories_have_codes_for_every_button():
    for cat in universal.CATEGORIES:
        for b in cat.buttons:
            assert universal.codes_for(cat, b.key), f"{cat.id}/{b.key} has no codes"


def test_button_pad_navigation_skips_missing_cells():
    pad = universal.CATEGORIES[0]
    from pixie.widgets import ButtonPad
    p = ButtonPad(list(pad.buttons))
    assert p.focus == "Power"
    p.move("RIGHT")
    assert p.focus == "Mute"
    p.move("DOWN")
    assert p.focus == "Vol_up"
    p.move("LEFT")
    assert p.focus == "Ch_next"
    p.move("UP")
    assert p.focus == "Power"
    p.move("UP")
    assert p.focus == "Power"      # edge: stays


def test_universal_blast_sends_every_code_then_finishes(ctx, lib, monkeypatch):
    sent = []
    monkeypatch.setattr(ctx.hal, "ir_send", lambda d, f=38000, duty=None: sent.append(d),
                        raising=False)
    monkeypatch.setattr("tools.ir.ir_remote._GAP_S", 0.0)
    t = _tool(ctx, lib)
    t.on_key(ctx, "OK")                       # Universal remotes
    cat_ix = [c.id for c in universal.CATEGORIES].index("digital_sign")
    t._sel = cat_ix
    t.on_key(ctx, "OK")
    assert t._screen == "uni_pad"
    t.on_key(ctx, "OK")                       # POWER: 5 codes
    assert _wait(lambda: t._blast["state"] == "done")
    codes = universal.codes_for(t._cat, "POWER")
    assert len(sent) == sum(len(c.get("parts") or [None]) for c in codes)   # long gaps go in parts


def test_universal_blast_can_be_stopped(ctx, lib, monkeypatch):
    monkeypatch.setattr(ctx.hal, "ir_send", lambda *a, **k: None, raising=False)
    t = _tool(ctx, lib)
    t._cat = universal.get("tv")
    from pixie.widgets import ButtonPad
    t._pad = ButtonPad(list(t._cat.buttons))
    t._screen = "uni_pad"
    t.on_key(ctx, "OK")
    assert t._blast["state"] == "running"
    t.on_key(ctx, "BACK")
    assert t._blast["state"] == "stopped" and t._screen == "uni_pad"
    t.on_key(ctx, "BACK")
    assert t._screen == "uni_list"


def test_remote_learn_save_send_flow(ctx, lib, monkeypatch):
    sent = []
    monkeypatch.setattr(ctx.hal, "ir_send", lambda d, f=38000, duty=None: sent.append((d, f)),
                        raising=False)
    monkeypatch.setattr(ctx.hal, "ir_receive",
                        lambda timeout: {"freq": 38000, "data": b"\x00\x23\x00\xff\x00\x23"},
                        raising=False)
    t = _tool(ctx, lib)
    t._sel = 2
    t.on_key(ctx, "OK")                       # Learn new remote
    assert t._screen == "name_remote"
    _type(t, ctx, "TV")
    t.on_key(ctx, "OK")
    assert t._screen == "learn"
    assert _wait(lambda: not t._listening)
    t.on_key(ctx, "OK")                       # name the button
    assert t._screen == "name_button"
    t.on_key(ctx, "OK")                       # keep default name
    assert t._screen == "remote"
    assert [e["name"] for e in t._entries] == ["Button 1"]
    assert (lib.user_root / "TV.ir").read_text().startswith("Filetype: IR signals file")
    t.on_key(ctx, "OK")                       # send
    assert _wait(lambda: bool(sent))
    assert sent[0] == (b"\x00\x23\x00\xff\x00\x23", 38000)
    t.on_key(ctx, "BACK")                     # back to the library, file listed
    assert t._screen == "browse" and "TV.ir" in t._browse_screen.entry_names


def test_saved_remote_from_database_sends_parsed_code(ctx, lib, monkeypatch):
    sent = []
    monkeypatch.setattr(ctx.hal, "ir_send", lambda d, f=38000, duty=None: sent.append((d, f)),
                        raising=False)
    sysdir = lib.db_dir / "TVs" / "Sony"
    sysdir.mkdir(parents=True)
    (sysdir / "KD.ir").write_text(
        "Filetype: IR signals file\nVersion: 1\n#\nname: Power\ntype: parsed\n"
        "protocol: SIRC\naddress: 01 00 00 00\ncommand: 15 00 00 00\n")
    t = _tool(ctx, lib)
    t._sel = 1
    t.on_key(ctx, "OK")
    assert t._screen == "browse" and t._browse_screen.entry_names == [f"{DB_DIRNAME}/"]
    t.on_key(ctx, "OK")                         # root has no ".." -> straight into "Community Database"
    for _ in range(3):                          # nested levels show ".." first: TVs, Sony, KD.ir
        t.on_key(ctx, "DOWN")
        t.on_key(ctx, "OK")
    assert t._screen == "remote" and t._entries[0]["name"] == "Power"
    t.on_key(ctx, "OK")
    assert _wait(lambda: bool(sent)) and sent[0][1] == 40000
    t.on_key(ctx, "KEY2")                      # built-in remotes are read-only:
    assert t._modal is None                     # no Learn/Delete slots (ADR-0022)


def test_each_screen_renders_and_differs(ctx, lib, monkeypatch):
    gate = threading.Event()

    def slow_receive(timeout):
        gate.wait(2)
        return None

    monkeypatch.setattr(ctx.hal, "ir_receive", slow_receive, raising=False)
    t = _tool(ctx, lib)
    shots = {"home": _shot(t)}
    t.on_key(ctx, "OK")
    shots["uni_list"] = _shot(t)
    t.on_key(ctx, "OK")
    shots["uni_pad"] = _shot(t)
    t.on_key(ctx, "BACK")
    t.on_key(ctx, "BACK")
    t._sel = 1
    t.on_key(ctx, "OK")
    shots["browse_empty"] = _shot(t)
    t.on_key(ctx, "BACK")
    t._sel = 2
    t.on_key(ctx, "OK")
    shots["name_remote"] = _shot(t)
    _type(t, ctx, "TV")
    t.on_key(ctx, "OK")
    shots["listening"] = _shot(t)
    gate.set()
    assert _wait(lambda: not t._listening)
    shots["nothing_heard"] = _shot(t)
    t._captured = {"freq": 38000, "data": b"\x01\x00\x01\x00\x01\x00"}
    t._error = None
    shots["captured"] = _shot(t)
    names = list(shots)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert _differs(shots[a], shots[b]), f"{a} and {b} look identical"


def test_library_save_replace_delete_roundtrip(lib):
    p = lib.save_button("Fan Room", "Power", 38000, b"\x00\x10\x00\x20\x00\x30")
    lib.save_button("Fan Room", "Speed", 36000, b"\x00\x40\x00\x50")
    lib.save_button("Fan Room", "power", 37000, b"\x00\x60\x00\x70")      # replaces by name
    names = [e["name"] for e in lib.entries(p)]
    assert names == ["power", "Speed"]
    assert lib.entries(p)[0]["frequency"] == "37000"
    lib.delete_button(p, "Speed")
    lib.delete_button(p, "power")
    assert not p.exists()


def test_library_names_cannot_escape_user_root(lib):
    p = lib.save_button("../../etc/evil", "x", 38000, b"\x00\x10\x00\x20")
    assert lib.user_root.resolve() in p.resolve().parents


def test_library_listing_ignores_junk_and_marks_database_read_only(lib):
    (lib.db_dir / "TVs").mkdir(parents=True)
    (lib.db_dir / "TVs" / "x.ir").write_text("x")
    (lib.user_root / "Mine.ir").write_text("Filetype: IR signals file\n")
    (lib.user_root / "notes.txt").write_text("x")
    (lib.user_root / ".hidden.ir").write_text("x")
    folders, files = lib.listing()
    assert folders == [DB_DIRNAME] and files == ["Mine.ir"]
    assert lib.has_database()
    assert lib.is_user_file(lib.user_root / "Mine.ir")
    assert not lib.is_user_file(lib.db_dir / "TVs" / "x.ir")


def test_parser_roundtrip_keeps_parsed_entries(tmp_path):
    from tools.ir._parser import read_entries, write_entries
    src = universal._DIR / "monitor.ir"
    entries = read_entries(src)
    dst = tmp_path / "m.ir"
    write_entries(dst, entries)
    assert read_entries(dst) == entries


# ------------------------------ database download --------------------------

def _make_archive(path, members):
    import io
    import tarfile
    with tarfile.open(path, "w:gz") as tar:
        for name, data in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))


def test_download_extracts_only_safe_ir_files(tmp_path):
    from tools.ir import _irdb
    arc = tmp_path / "a.tar.gz"
    _make_archive(arc, {
        "Repo-abc/TVs/Sony/KD.ir": b"Filetype: IR signals file\n",
        "Repo-abc/README.md": b"x",
        "Repo-abc/../evil.ir": b"x",
        "Repo-abc/.git/hooks.ir": b"x",
        "../../escape.ir": b"x",
    })
    dest = tmp_path / "ir" / "IRDB"
    steps = []
    n = _irdb.download_database(dest, lambda *a: steps.append(a[0]), url=arc.as_uri())
    assert n == 1
    assert (dest / "TVs" / "Sony" / "KD.ir").is_file()
    assert not (tmp_path / "evil.ir").exists() and not (tmp_path / "ir" / "evil.ir").exists()
    assert "download" in steps and "unpack" in steps


def test_download_replaces_old_database_atomically(tmp_path):
    from tools.ir import _irdb
    dest = tmp_path / "IRDB"
    dest.mkdir()
    (dest / "old.ir").write_text("old")
    arc = tmp_path / "a.tar.gz"
    _make_archive(arc, {"R/new.ir": b"new"})
    _irdb.download_database(dest, lambda *a: None, url=arc.as_uri())
    assert [p.name for p in dest.iterdir()] == ["new.ir"]


def test_download_failure_keeps_old_database_and_says_why(tmp_path):
    from tools.ir import _irdb
    dest = tmp_path / "IRDB"
    dest.mkdir()
    (dest / "old.ir").write_text("old")
    with pytest.raises(_irdb.DownloadError, match="Could not download"):
        _irdb.download_database(dest, lambda *a: None, url=(tmp_path / "missing.tar.gz").as_uri())
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not a tarball")
    with pytest.raises(_irdb.DownloadError, match="damaged"):
        _irdb.download_database(dest, lambda *a: None, url=bad.as_uri())
    empty = tmp_path / "empty.tar.gz"
    _make_archive(empty, {"R/readme.md": b"x"})
    with pytest.raises(_irdb.DownloadError, match="no .ir"):
        _irdb.download_database(dest, lambda *a: None, url=empty.as_uri())
    assert (dest / "old.ir").read_text() == "old"


def test_download_can_be_cancelled(tmp_path):
    from tools.ir import _irdb
    arc = tmp_path / "a.tar.gz"
    _make_archive(arc, {"R/a.ir": b"x"})
    with pytest.raises(_irdb.Cancelled):
        _irdb.download_database(tmp_path / "IRDB", lambda *a: None,
                                should_stop=lambda: True, url=arc.as_uri())
    assert not (tmp_path / "IRDB").exists()


def test_download_screen_flow_and_states_differ(ctx, lib, tmp_path, monkeypatch):
    from tools.ir import _irdb
    arc = tmp_path / "a.tar.gz"
    _make_archive(arc, {"R/TVs/a.ir": b"x"})
    real = _irdb.download_database
    gate = threading.Event()

    def slow(dest, prog, should_stop=lambda: False):
        gate.wait(2)
        return real(dest, prog, should_stop, url=arc.as_uri())

    monkeypatch.setattr(_irdb, "download_database", slow)
    t = _tool(ctx, lib)
    t._sel = 1
    t.on_key(ctx, "OK")                         # Saved remotes (empty)
    shots = {"browse_empty": _shot(t)}
    t.on_key(ctx, "KEY1")                       # "Download database"
    assert t._screen == "download"
    shots["confirm"] = _shot(t)
    t.on_key(ctx, "OK")
    shots["running"] = _shot(t)
    gate.set()
    assert _wait(lambda: t._dl["state"] == "done")
    shots["done"] = _shot(t)
    assert t._dl["files"] == 1 and lib.has_database()
    t.on_key(ctx, "OK")
    assert t._screen == "browse" and t._browse_screen.cwd == lib.user_root
    assert f"{DB_DIRNAME}/" in t._browse_screen.entry_names
    assert t._browse_actions()[0][0] == "Update"
    t._screen, t._dl = "download", {"state": "error", "stage": "", "done": 0, "total": None,
                                    "files": 0, "error": "Could not download: offline"}
    shots["error"] = _shot(t)
    names = list(shots)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            assert _differs(shots[a], shots[b]), f"{a} and {b} look identical"


def test_user_remote_slots_learn_and_delete(ctx, lib):
    """ADR-0022: inside the user's own remote, slot 1 learns, slot 2 deletes."""
    p = lib.save_button("Fan", "Power", 38000, b"\x00\x10\x00\x20")
    t = _tool(ctx, lib)
    t._open_remote(p)
    t.on_key(ctx, "KEY2")                       # Delete -> asks first
    assert t._modal is not None
    t._modal = None
    t.on_key(ctx, "KEY1")                       # Learn another button
    assert t._screen == "learn"
    t.on_key(ctx, "BACK")
