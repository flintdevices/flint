"""Generic download engine: chunked fetch, tarball extraction, atomic replace.
No GitHub knowledge here — see test_core_community_db.py for that layer."""
import io
import tarfile
from pathlib import Path, PurePosixPath

import pytest


def _make_tarball(path: Path, members: dict[str, bytes]) -> None:
    with tarfile.open(path, "w:gz") as tar:
        for name, content in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tar.addfile(info, io.BytesIO(content))


def test_fetch_to_file_writes_content_and_reports_progress(tmp_path):
    from flint.core._downloader import fetch_to_file

    src = tmp_path / "src.bin"
    src.write_bytes(b"hello world")
    out = tmp_path / "out.bin"
    stages = []
    fetch_to_file(src.as_uri(), out, max_bytes=1024,
                  on_progress=lambda *a: stages.append(a), should_stop=lambda: False)
    assert out.read_bytes() == b"hello world"
    assert stages[0][0] == "download"


def test_fetch_to_file_aborts_over_max_bytes(tmp_path):
    from flint.core._downloader import DownloadError, fetch_to_file

    src = tmp_path / "src.bin"
    src.write_bytes(b"x" * 100)
    out = tmp_path / "out.bin"
    with pytest.raises(DownloadError):
        fetch_to_file(src.as_uri(), out, max_bytes=10,
                      on_progress=lambda *a: None, should_stop=lambda: False)


def test_fetch_to_file_raises_cancelled_when_should_stop(tmp_path):
    from flint.core._downloader import Cancelled, fetch_to_file

    src = tmp_path / "src.bin"
    src.write_bytes(b"x" * 1000)
    out = tmp_path / "out.bin"
    with pytest.raises(Cancelled):
        fetch_to_file(src.as_uri(), out, max_bytes=10_000,
                      on_progress=lambda *a: None, should_stop=lambda: True)


def test_fetch_bytes_returns_content(tmp_path):
    from flint.core._downloader import fetch_bytes

    src = tmp_path / "src.json"
    src.write_bytes(b'{"a": 1}')
    assert fetch_bytes(src.as_uri(), max_bytes=1024) == b'{"a": 1}'


def test_fetch_bytes_aborts_over_max_bytes(tmp_path):
    from flint.core._downloader import DownloadError, fetch_bytes

    src = tmp_path / "src.json"
    src.write_bytes(b"x" * 100)
    with pytest.raises(DownloadError):
        fetch_bytes(src.as_uri(), max_bytes=10)


def test_extract_tarball_applies_accept_and_skips_rejected(tmp_path):
    from flint.core._downloader import extract_tarball

    archive = tmp_path / "a.tar.gz"
    _make_tarball(archive, {
        "repo-abc/keep/file.txt": b"content",
        "repo-abc/skip/other.txt": b"nope",
    })
    staging = tmp_path / "staging"

    def accept(member: PurePosixPath) -> PurePosixPath | None:
        parts = member.parts[1:]  # drop the top-level "repo-abc" folder
        if parts and parts[0] == "keep":
            return PurePosixPath(*parts)
        return None

    count = extract_tarball(archive, staging, accept, max_file_bytes=1024,
                            max_unpacked_bytes=1024 * 1024,
                            on_progress=lambda *a: None, should_stop=lambda: False)
    assert count == 1
    assert (staging / "keep" / "file.txt").read_bytes() == b"content"
    assert not (staging / "skip").exists()


def test_extract_tarball_enforces_unpacked_size_limit(tmp_path):
    from flint.core._downloader import DownloadError, extract_tarball

    archive = tmp_path / "a.tar.gz"
    _make_tarball(archive, {"repo/file.txt": b"x" * 1000})
    staging = tmp_path / "staging"
    with pytest.raises(DownloadError):
        extract_tarball(archive, staging, lambda m: PurePosixPath(*m.parts[1:]),
                        max_file_bytes=10_000, max_unpacked_bytes=100,
                        on_progress=lambda *a: None, should_stop=lambda: False)


def test_replace_dir_atomically_swaps_in_new_tree(tmp_path):
    from flint.core._downloader import replace_dir_atomically

    dest = tmp_path / "db"
    dest.mkdir()
    (dest / "old.txt").write_text("old")

    def populate(staging: Path) -> int:
        staging.mkdir(parents=True)
        (staging / "new.txt").write_text("new")
        return 1

    count = replace_dir_atomically(dest, populate)
    assert count == 1
    assert [p.name for p in dest.iterdir()] == ["new.txt"]


def test_replace_dir_atomically_restores_old_tree_on_failure(tmp_path):
    from flint.core._downloader import replace_dir_atomically

    dest = tmp_path / "db"
    dest.mkdir()
    (dest / "old.txt").write_text("old")

    def populate(staging: Path) -> int:
        staging.mkdir(parents=True)
        (staging / "new.txt").write_text("new")
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        replace_dir_atomically(dest, populate)
    assert [p.name for p in dest.iterdir()] == ["old.txt"]


def test_fetch_many_to_dir_fetches_all_entries(tmp_path):
    from flint.core._downloader import fetch_many_to_dir

    raw_root = tmp_path / "raw"
    (raw_root / "a").mkdir(parents=True)
    (raw_root / "a" / "one.txt").write_bytes(b"1")
    (raw_root / "a" / "two.txt").write_bytes(b"2")
    staging = tmp_path / "staging"
    entries = [PurePosixPath("one.txt"), PurePosixPath("two.txt")]
    count = fetch_many_to_dir(
        entries, staging,
        url_for=lambda rel: (raw_root / "a" / rel).as_uri(),
        max_file_bytes=1024, max_unpacked_bytes=1024 * 1024, workers=2,
        on_progress=lambda *a: None, should_stop=lambda: False)
    assert count == 2
    assert (staging / "one.txt").read_bytes() == b"1"
    assert (staging / "two.txt").read_bytes() == b"2"


def test_fetch_many_to_dir_skips_files_that_fail_best_effort(tmp_path):
    from flint.core._downloader import fetch_many_to_dir

    raw_root = tmp_path / "raw"
    raw_root.mkdir()
    (raw_root / "ok.txt").write_bytes(b"ok")
    staging = tmp_path / "staging"
    entries = [PurePosixPath("ok.txt"), PurePosixPath("missing.txt")]
    count = fetch_many_to_dir(
        entries, staging,
        url_for=lambda rel: (raw_root / rel).as_uri(),
        max_file_bytes=1024, max_unpacked_bytes=1024 * 1024, workers=2,
        on_progress=lambda *a: None, should_stop=lambda: False)
    assert count == 1
    assert (staging / "ok.txt").exists()
    assert not (staging / "missing.txt").exists()
