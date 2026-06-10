"""Tests for RealStorageHAL — file-backed SQLite, no hardware required."""
from pathlib import Path


def test_set_and_get_persists_across_instances(tmp_path):
    from flint.hal.real.storage import RealStorageHAL

    db = str(tmp_path / "storage.db")
    hal1 = RealStorageHAL(db_path=db)
    hal1.set(None, "web_server", "password_hash", "abc123")

    hal2 = RealStorageHAL(db_path=db)
    assert hal2.get(None, "web_server", "password_hash") == "abc123"


def test_get_missing_key_returns_none(tmp_path):
    from flint.hal.real.storage import RealStorageHAL

    hal = RealStorageHAL(db_path=str(tmp_path / "storage.db"))
    assert hal.get(None, "web_server", "nonexistent") is None


def test_delete_removes_key(tmp_path):
    from flint.hal.real.storage import RealStorageHAL

    db = str(tmp_path / "storage.db")
    hal = RealStorageHAL(db_path=db)
    hal.set(None, "web_server", "username", "admin")
    hal.delete(None, "web_server", "username")
    assert hal.get(None, "web_server", "username") is None


def test_set_overwrites_existing_key(tmp_path):
    from flint.hal.real.storage import RealStorageHAL

    db = str(tmp_path / "storage.db")
    hal = RealStorageHAL(db_path=db)
    hal.set(None, "web_server", "password_hash", "old")
    hal.set(None, "web_server", "password_hash", "new")
    assert hal.get(None, "web_server", "password_hash") == "new"


def test_different_tool_ids_are_isolated(tmp_path):
    from flint.hal.real.storage import RealStorageHAL

    hal = RealStorageHAL(db_path=str(tmp_path / "storage.db"))
    hal.set(None, "tool_a", "key", "value_a")
    hal.set(None, "tool_b", "key", "value_b")
    assert hal.get(None, "tool_a", "key") == "value_a"
    assert hal.get(None, "tool_b", "key") == "value_b"


def test_creates_parent_directory_if_missing(tmp_path):
    from flint.hal.real.storage import RealStorageHAL

    db = str(tmp_path / "nested" / "dir" / "storage.db")
    hal = RealStorageHAL(db_path=db)
    hal.set(None, "web_server", "k", "v")
    assert Path(db).exists()


def test_flint_storage_path_env_var_overrides_default(tmp_path, monkeypatch):
    from flint.hal.real.storage import RealStorageHAL

    db = str(tmp_path / "env_storage.db")
    monkeypatch.setenv("FLINT_STORAGE_PATH", db)
    hal = RealStorageHAL()
    hal.set(None, "tool", "k", "v")
    assert hal.get(None, "tool", "k") == "v"
    assert Path(db).exists()
