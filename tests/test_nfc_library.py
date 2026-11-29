import pytest
from tools.nfc._library import Library, clean_name
from tools.nfc._nfcfile import NfcFileError, build_iso14443_3a


@pytest.fixture
def lib(tmp_path):
    return Library(user_root=tmp_path / "nfc")


def test_clean_name_strips_unsafe_characters_and_truncates():
    assert clean_name("My Card! #1") == "My Card 1"
    assert len(clean_name("x" * 40)) == 24


def test_save_list_open_round_trip(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("My Classic Card", f)
    assert path.name == "My Classic Card.nfc"
    assert lib.listing() == ["My Classic Card.nfc"]
    reopened = lib.open("My Classic Card.nfc")
    assert reopened.uid == f.uid


def test_saved_file_is_private(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("My Classic Card", f)
    assert (path.stat().st_mode & 0o777) == 0o600


def test_names_cannot_escape_user_root(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("../../etc/evil", f)
    assert lib.user_root.resolve() in path.resolve().parents


def test_resolve_rejects_a_path_outside_user_root(lib, tmp_path):
    outside = tmp_path / "outside.nfc"
    outside.write_text("Filetype: Flipper NFC device\nVersion: 4\nDevice type: ISO14443-3A\nUID: 00\n")
    assert lib.resolve("../outside.nfc") is None


def test_rename_and_delete(lib):
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    path = lib.save("Old Name", f)
    renamed = lib.rename(path, "New Name")
    assert renamed.name == "New Name.nfc"
    assert lib.listing() == ["New Name.nfc"]
    lib.delete(renamed)
    assert lib.listing() == []


def test_open_unreadable_file_raises_nfcfileerror(lib):
    lib.user_root.mkdir(parents=True)
    (lib.user_root / "Broken.nfc").write_text("not a real file\n")
    with pytest.raises(NfcFileError):
        lib.open("Broken.nfc")


def test_listing_ignores_non_nfc_files_and_hidden_files(lib):
    lib.user_root.mkdir(parents=True)
    (lib.user_root / "notes.txt").write_text("x")
    (lib.user_root / ".hidden.nfc").write_text("x")
    f = build_iso14443_3a(uid=bytes.fromhex("04ABCDEF"), atqa=bytes.fromhex("0004"), sak=0x08)
    lib.save("Real Card", f)
    assert lib.listing() == ["Real Card.nfc"]
