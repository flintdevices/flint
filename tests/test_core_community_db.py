"""GitHub-specific download strategies built on flint/core/_downloader.py:
whole-repo tarball, and tree-API subdirectory fetch."""
import io
import json
import tarfile
from pathlib import Path

import pytest


def _make_tarball(path: Path, members: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:gz") as tar:
        for name, content in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))


def test_fetch_tarball_extracts_filtered_files(tmp_path):
    from flint.core._community_db import fetch_tarball

    archive = tmp_path / "repo.tar.gz"
    _make_tarball(archive, {
        "repo-abc123/Garages/code.ir": b"ir-content",
        "repo-abc123/ReadMe.md": b"not an .ir file",
    })
    dest = tmp_path / "dest"
    count = fetch_tarball(
        url=archive.as_uri(), dest=dest,
        accept=lambda rel: rel if rel.suffix.lower() == ".ir" else None,
        on_progress=lambda *a: None, should_stop=lambda: False)
    assert count == 1
    assert (dest / "Garages" / "code.ir").read_bytes() == b"ir-content"


def test_fetch_tarball_raises_when_nothing_matched(tmp_path):
    from flint.core._community_db import fetch_tarball
    from flint.core._downloader import DownloadError

    archive = tmp_path / "repo.tar.gz"
    _make_tarball(archive, {"repo-abc123/ReadMe.md": b"nothing useful"})
    dest = tmp_path / "dest"
    with pytest.raises(DownloadError):
        fetch_tarball(
            url=archive.as_uri(), dest=dest,
            accept=lambda rel: rel if rel.suffix.lower() == ".ir" else None,
            on_progress=lambda *a: None, should_stop=lambda: False)


def _tree(tmp_path, entries):
    path = tmp_path / "tree.json"
    mode = {"blob": "100644", "tree": "040000"}
    path.write_text(json.dumps({
        "sha": "deadbeef", "truncated": False,
        "tree": [{"path": p, "type": t, "size": s, "sha": "x", "mode": mode[t]}
                 for p, t, s in entries],
    }))
    return path.as_uri()


def test_fetch_tree_subdir_extracts_filtered_files_under_prefix(tmp_path):
    from flint.core._community_db import fetch_tree_subdir

    tree_url = _tree(tmp_path, [
        ("BadUSB/Windows/payload.txt", "blob", 5),
        ("BadUSB/ReadMe.md", "blob", 3),
        ("BadUSB/Windows", "tree", 0),
        ("NFC/dump.nfc", "blob", 3),
    ])
    raw_root = tmp_path / "raw"
    (raw_root / "BadUSB" / "Windows").mkdir(parents=True)
    (raw_root / "BadUSB" / "Windows" / "payload.txt").write_bytes(b"ducky")
    dest = tmp_path / "dest"

    count = fetch_tree_subdir(
        subdir="BadUSB", tree_url=tree_url, raw_base=raw_root.as_uri(), dest=dest,
        accept=lambda rel: None if rel.name == "ReadMe.md" else rel,
        on_progress=lambda *a: None, should_stop=lambda: False)
    assert count == 1
    assert (dest / "Windows" / "payload.txt").read_bytes() == b"ducky"


def test_fetch_tree_subdir_rejects_truncated_listing(tmp_path):
    from flint.core._community_db import fetch_tree_subdir
    from flint.core._downloader import DownloadError

    path = tmp_path / "tree.json"
    path.write_text(json.dumps({"truncated": True, "tree": []}))
    dest = tmp_path / "dest"
    with pytest.raises(DownloadError):
        fetch_tree_subdir(
            subdir="BadUSB", tree_url=path.as_uri(), raw_base=tmp_path.as_uri(),
            dest=dest, accept=lambda rel: rel,
            on_progress=lambda *a: None, should_stop=lambda: False)


def test_fetch_tree_subdir_rejects_symlink_blobs(tmp_path):
    from flint.core._community_db import fetch_tree_subdir

    path = tmp_path / "tree2.json"
    path.write_text(json.dumps({"truncated": False, "tree": [
        {"path": "BadUSB/real.txt", "type": "blob", "size": 3, "mode": "100644"},
        {"path": "BadUSB/link.txt", "type": "blob", "size": 3, "mode": "120000"},
    ]}))
    raw_root = tmp_path / "raw"
    (raw_root / "BadUSB").mkdir(parents=True)
    (raw_root / "BadUSB" / "real.txt").write_bytes(b"abc")
    (raw_root / "BadUSB" / "link.txt").write_bytes(b"../../etc/passwd")
    dest = tmp_path / "dest"

    count = fetch_tree_subdir(
        subdir="BadUSB", tree_url=path.as_uri(), raw_base=raw_root.as_uri(), dest=dest,
        accept=lambda rel: rel, on_progress=lambda *a: None, should_stop=lambda: False)
    assert count == 1
    assert (dest / "real.txt").exists() and not (dest / "link.txt").exists()
