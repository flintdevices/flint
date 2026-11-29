"""~/.flint/subghz storage: listing, names, save/rename/delete, traversal guard."""
import time

import pytest

from tools.rf._subfile import SubFile, load
from tools.rf._sublibrary import MAX_NAME, SubLibrary, clean_name, suggest_name


def _sub():
    return SubFile(frequency=433_920_000, raw=[350, -1050])


def test_clean_name_strips_unsafe_characters_and_caps_length():
    assert clean_name("  ../gate/../x  ") == "..gate..x"
    assert clean_name("a" * 50) == "a" * MAX_NAME
    assert MAX_NAME == 32


def test_suggest_name_uses_protocol_frequency_and_time():
    when = time.mktime((2026, 11, 29, 15, 30, 0, 0, 0, -1))
    assert suggest_name(_sub(), when) == "RAW_433.92_1129-1530"
    key = SubFile(frequency=315_000_000, protocol="Princeton", bits=24, key=1, te=350)
    assert suggest_name(key, when) == "Princeton_315.00_1129-1530"


def test_save_then_listing_and_resolve(tmp_path):
    lib = SubLibrary(tmp_path)
    path = lib.save(_sub(), "Gate")
    assert path == tmp_path / "Gate.sub"
    (tmp_path / "Flipper").mkdir()
    (tmp_path / "notes.txt").write_text("x")
    assert lib.listing() == (["Flipper"], ["Gate.sub"])
    assert lib.resolve((), "Gate.sub") == path
    assert load(path).raw == [350, -1050]


def test_save_refuses_to_overwrite_unless_asked(tmp_path):
    lib = SubLibrary(tmp_path)
    lib.save(_sub(), "Gate")
    with pytest.raises(FileExistsError):
        lib.save(_sub(), "Gate")
    lib.save(SubFile(frequency=315_000_000, raw=[1, -1]), "Gate", overwrite=True)
    assert load(tmp_path / "Gate.sub").frequency == 315_000_000


def test_save_rejects_an_empty_name(tmp_path):
    with pytest.raises(ValueError):
        SubLibrary(tmp_path).save(_sub(), "///")


def test_rename_keeps_content_and_refuses_collisions(tmp_path):
    lib = SubLibrary(tmp_path)
    a = lib.save(_sub(), "A")
    lib.save(_sub(), "B")
    with pytest.raises(FileExistsError):
        lib.rename(a, "B")
    new = lib.rename(a, "Front gate")
    assert new == tmp_path / "Front gate.sub" and not a.exists()
    assert load(new).raw == [350, -1050]


def test_resolve_blocks_path_traversal(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "secret.sub").write_text("x")
    lib = SubLibrary(root)
    assert lib.resolve((), "../secret.sub") is None
    assert lib.resolve(("..",), "secret.sub") is None


def test_delete_only_touches_files_inside_the_root(tmp_path):
    root = tmp_path / "root"
    lib = SubLibrary(root)
    inside = lib.save(_sub(), "A")
    outside = tmp_path / "keep.sub"
    outside.write_text("x")
    lib.delete(outside)
    lib.delete(inside)
    assert outside.exists() and not inside.exists()


def test_downloaded_database_is_detected_and_read_only(tmp_path):
    lib = SubLibrary(tmp_path)
    assert not lib.has_database()
    db_file = lib.db_dir / "Garages" / "Honda.sub"
    db_file.parent.mkdir(parents=True)
    db_file.write_text("x")
    user_file = lib.save(_sub(), "Mine")
    assert lib.has_database()
    assert lib.is_user_file(user_file)
    assert not lib.is_user_file(db_file)


def test_delete_and_rename_refuse_database_files(tmp_path):
    lib = SubLibrary(tmp_path)
    db_file = lib.db_dir / "Garages" / "Honda.sub"
    db_file.parent.mkdir(parents=True)
    db_file.write_text("x")
    lib.delete(db_file)
    assert db_file.exists()
    with pytest.raises(PermissionError):
        lib.rename(db_file, "Renamed")
