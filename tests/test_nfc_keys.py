from tools.nfc._keys import add_user_key, all_keys, system_keys, user_keys


def test_system_keys_includes_the_factory_default():
    keys = system_keys()
    assert bytes.fromhex("FFFFFFFFFFFF") in keys
    assert len(keys) > 1000  # the bundled proxmark3 dictionary is large


def test_system_keys_are_all_6_bytes():
    for key in system_keys():
        assert len(key) == 6


def test_user_keys_missing_file_returns_empty(tmp_path):
    assert user_keys(tmp_path / "does_not_exist.txt") == []


def test_add_user_key_then_read_it_back(tmp_path):
    path = tmp_path / "user.txt"
    add_user_key(bytes.fromhex("112233445566"), path)
    assert user_keys(path) == [bytes.fromhex("112233445566")]


def test_add_user_key_rejects_bad_length(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        add_user_key(b"\x00" * 5, tmp_path / "user.txt")


def test_add_user_key_does_not_duplicate(tmp_path):
    path = tmp_path / "user.txt"
    add_user_key(bytes.fromhex("112233445566"), path)
    add_user_key(bytes.fromhex("112233445566"), path)
    assert user_keys(path) == [bytes.fromhex("112233445566")]


def test_all_keys_puts_user_keys_first_and_dedupes(tmp_path):
    path = tmp_path / "user.txt"
    add_user_key(bytes.fromhex("112233445566"), path)
    add_user_key(bytes.fromhex("FFFFFFFFFFFF"), path)  # also a system default
    combined = all_keys(path)
    assert combined[0] == bytes.fromhex("112233445566")
    assert combined.count(bytes.fromhex("FFFFFFFFFFFF")) == 1


def test_parse_keys_ignores_comments_and_blank_lines(tmp_path):
    path = tmp_path / "user.txt"
    path.write_text("# a comment\n\n112233445566\n")
    assert user_keys(path) == [bytes.fromhex("112233445566")]
