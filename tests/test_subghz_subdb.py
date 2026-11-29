"""Download the UberGuidoZ/Flipper community Sub-GHz collection: listing, per-file
fetch, safety limits, atomic replace, cancellation. Network-free: `tree_url` and
`raw_base` point at local `file://` fixtures standing in for the GitHub Trees API
and raw.githubusercontent.com.
"""
import json

import pytest


def _tree(tmp_path, entries):
    """Write a GitHub Trees API response (list of (path, type, size)) and return its URL."""
    path = tmp_path / "tree.json"
    mode = {"blob": "100644", "tree": "040000"}
    path.write_text(json.dumps({
        "sha": "deadbeef",
        "truncated": False,
        "tree": [{"path": p, "type": t, "size": s, "sha": "x", "mode": mode[t]}
                 for p, t, s in entries],
    }))
    return path.as_uri()


def _raw_tree(tmp_path, files):
    """Lay out {relative_path_under_Sub-GHz: content} on disk; return the raw base URL."""
    root = tmp_path / "raw"
    for rel, content in files.items():
        target = root / "Sub-GHz" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return root.as_uri()


def test_download_extracts_only_safe_sub_files_under_the_prefix(tmp_path):
    from tools.rf import _subdb
    tree_url = _tree(tmp_path, [
        ("Sub-GHz/Garages/Honda/code.sub", "blob", 7),
        ("Sub-GHz/ReadMe.md", "blob", 3),
        ("Sub-GHz/Garages", "tree", 0),
        ("Sub-GHz/.git/x.sub", "blob", 3),
        ("Sub-GHz/../evil.sub", "blob", 3),
        ("NFC/dump.sub", "blob", 3),
    ])
    raw_base = _raw_tree(tmp_path, {"Garages/Honda/code.sub": b"content"})
    dest = tmp_path / "subghz" / "UberGuidoZ"
    steps = []
    n = _subdb.download_database(
        dest, lambda *a: steps.append(a[0]), tree_url=tree_url, raw_base=raw_base)
    assert n == 1
    assert (dest / "Garages" / "Honda" / "code.sub").read_bytes() == b"content"
    assert "list" in steps and "download" in steps


def test_listing_rejects_symlink_blobs(tmp_path):
    from tools.rf import _subdb
    path = tmp_path / "tree.json"
    path.write_text(json.dumps({"truncated": False, "tree": [
        {"path": "Sub-GHz/real.sub", "type": "blob", "size": 3, "mode": "100644"},
        {"path": "Sub-GHz/link.sub", "type": "blob", "size": 3, "mode": "120000"},
    ]}))
    raw_base = _raw_tree(tmp_path, {"real.sub": b"abc", "link.sub": b"../../etc/passwd"})
    dest = tmp_path / "UberGuidoZ"
    n = _subdb.download_database(dest, lambda *a: None, tree_url=path.as_uri(), raw_base=raw_base)
    assert n == 1
    assert (dest / "real.sub").exists() and not (dest / "link.sub").exists()


def test_download_replaces_old_database_atomically(tmp_path):
    from tools.rf import _subdb
    tree_url = _tree(tmp_path, [("Sub-GHz/new.sub", "blob", 3)])
    raw_base = _raw_tree(tmp_path, {"new.sub": b"new"})
    dest = tmp_path / "UberGuidoZ"
    dest.mkdir()
    (dest / "old.sub").write_text("old")
    _subdb.download_database(dest, lambda *a: None, tree_url=tree_url, raw_base=raw_base)
    assert [p.name for p in dest.iterdir()] == ["new.sub"]


def test_download_failure_keeps_old_database_and_says_why(tmp_path):
    from tools.rf import _subdb
    dest = tmp_path / "UberGuidoZ"
    dest.mkdir()
    (dest / "old.sub").write_text("old")
    missing = (tmp_path / "missing.json").as_uri()
    with pytest.raises(_subdb.DownloadError, match="Could not list"):
        _subdb.download_database(dest, lambda *a: None, tree_url=missing, raw_base=missing)
    truncated = tmp_path / "truncated.json"
    truncated.write_text(json.dumps({"truncated": True, "tree": []}))
    with pytest.raises(_subdb.DownloadError, match="truncated"):
        _subdb.download_database(dest, lambda *a: None, tree_url=truncated.as_uri(),
                                 raw_base=missing)
    empty_tree = _tree(tmp_path, [("Sub-GHz/ReadMe.md", "blob", 3)])
    with pytest.raises(_subdb.DownloadError, match="no .sub files"):
        _subdb.download_database(dest, lambda *a: None, tree_url=empty_tree, raw_base=missing)
    assert (dest / "old.sub").read_text() == "old"


def test_download_can_be_cancelled(tmp_path):
    from tools.rf import _subdb
    tree_url = _tree(tmp_path, [("Sub-GHz/a.sub", "blob", 1)])
    raw_base = _raw_tree(tmp_path, {"a.sub": b"x"})
    dest = tmp_path / "UberGuidoZ"
    with pytest.raises(_subdb.Cancelled):
        _subdb.download_database(dest, lambda *a: None, should_stop=lambda: True,
                                 tree_url=tree_url, raw_base=raw_base)
    assert not dest.exists()


def test_download_skips_individual_file_failures_but_keeps_the_rest(tmp_path):
    from tools.rf import _subdb
    tree_url = _tree(tmp_path, [
        ("Sub-GHz/ok.sub", "blob", 2),
        ("Sub-GHz/missing.sub", "blob", 2),
    ])
    raw_base = _raw_tree(tmp_path, {"ok.sub": b"ok"})       # "missing.sub" absent on disk
    dest = tmp_path / "UberGuidoZ"
    n = _subdb.download_database(dest, lambda *a: None, tree_url=tree_url, raw_base=raw_base)
    assert n == 1
    assert (dest / "ok.sub").read_bytes() == b"ok"
    assert not (dest / "missing.sub").exists()


def test_listing_filters_out_files_over_the_per_file_cap(tmp_path, monkeypatch):
    from tools.rf import _subdb
    monkeypatch.setattr(_subdb, "MAX_FILE_BYTES", 10)
    tree_url = _tree(tmp_path, [
        ("Sub-GHz/small.sub", "blob", 5),
        ("Sub-GHz/huge.sub", "blob", 999),
    ])
    raw_base = _raw_tree(tmp_path, {"small.sub": b"x" * 5, "huge.sub": b"y" * 999})
    dest = tmp_path / "UberGuidoZ"
    n = _subdb.download_database(dest, lambda *a: None, tree_url=tree_url, raw_base=raw_base)
    assert n == 1
    assert (dest / "small.sub").exists() and not (dest / "huge.sub").exists()


def test_download_aborts_when_total_size_exceeds_the_cap(tmp_path, monkeypatch):
    from tools.rf import _subdb
    monkeypatch.setattr(_subdb, "MAX_UNPACKED_BYTES", 10)
    tree_url = _tree(tmp_path, [
        ("Sub-GHz/a.sub", "blob", 8),
        ("Sub-GHz/b.sub", "blob", 8),
    ])
    raw_base = _raw_tree(tmp_path, {"a.sub": b"a" * 8, "b.sub": b"b" * 8})
    dest = tmp_path / "UberGuidoZ"
    with pytest.raises(_subdb.DownloadError, match="larger than expected"):
        _subdb.download_database(dest, lambda *a: None, tree_url=tree_url, raw_base=raw_base)
