# BadUSB via USB gadget Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship a `BadUSB` tool category that executes DuckyScript payloads over the
CardputerZero's USB gadget (dwc2 → `/dev/hidg0`), with a shared community-database
downloader engine reused by IR, Sub-GHz, and the new BadUSB payload library.

**Architecture:** A generic `flint/core/_downloader.py` (chunked fetch, tarball
extraction, atomic directory replace — no GitHub knowledge) underpins a GitHub-specific
`flint/core/_community_db.py` (tarball-whole-repo and tree-API-subdirectory strategies,
pinned commit refs). `tools/ir/_irdb.py` and `tools/rf/_subdb.py` become thin wrappers
over the new extension layer with unchanged public signatures and unchanged tests. A new
`tools/badusb/` category adds a HAL-agnostic DuckyScript parser (`_ducky.py`) that calls
the existing `ctx.hal.hid_inject()` seam, a payload downloader (`_payloaddb.py`) built on
the same extension layer, and a tool (`badusb.py`) following the exact screen-state-machine
pattern already used by `tools/rf/subghz.py` (`ListMenuScreen` home, `FileBrowserScreen`
library, inline download screen with `StepTracker`/`ProgressBar`, `Modal` for confirms).
The HAL's `hid_inject()` gains a full US-layout keymap. Packaging gains a systemd unit that
creates the USB HID gadget via configfs at boot and a udev rule granting the `flint-hid`
group access to `/dev/hidg0`.

**Tech Stack:** Python 3, pytest, PIL/Pillow (pixie rendering), configfs/libcomposite
(Linux USB gadget), systemd, udev.

---

## Task 1: Base downloader engine

**Files:**
- Create: `flint/core/_downloader.py`
- Test: `tests/test_core_downloader.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_core_downloader.py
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_core_downloader.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'flint.core._downloader'`

- [ ] **Step 3: Write the implementation**

```python
# flint/core/_downloader.py
"""Generic, source-agnostic download engine: chunked HTTP fetch with a byte-size
ceiling, safe tarball extraction, a thread-pooled many-small-files fetcher, and
atomic destination-directory replace.

Knows nothing about GitHub, commit refs, or file extensions — those live in
flint/core/_community_db.py, built on top of this module.
"""
from __future__ import annotations

import shutil
import tarfile
import tempfile
import threading
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath


class DownloadError(Exception):
    """Failure with a message fit for the user."""


class Cancelled(Exception):
    pass


def check_stop(should_stop: Callable[[], bool]) -> None:
    if should_stop():
        raise Cancelled


def fetch_to_file(
    url: str, out: Path, max_bytes: int,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
    stage: str = "download",
    chunk_size: int = 64 * 1024,
) -> None:
    """Stream ``url`` into ``out``, calling ``on_progress(stage, done, total)``."""
    try:
        with urllib.request.urlopen(url, timeout=20) as resp, out.open("wb") as fh:  # noqa: S310
            length = resp.headers.get("Content-Length")
            total = int(length) if length and length.isdigit() else None
            if total is not None and total > max_bytes:
                raise DownloadError("The download is larger than expected; aborting.")
            done = 0
            on_progress(stage, 0, total)
            while chunk := resp.read(chunk_size):
                check_stop(should_stop)
                done += len(chunk)
                if done > max_bytes:
                    raise DownloadError("The download is larger than expected; aborting.")
                fh.write(chunk)
                on_progress(stage, done, total)
    except DownloadError:
        raise
    except OSError as exc:      # URLError, timeouts and disk errors are all OSError
        raise DownloadError(f"Could not download: {getattr(exc, 'reason', None) or exc}") from exc


def fetch_bytes(url: str, max_bytes: int) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:  # noqa: S310
            data = resp.read(max_bytes + 1)
    except OSError as exc:
        raise DownloadError(f"Could not download: {getattr(exc, 'reason', None) or exc}") from exc
    if len(data) > max_bytes:
        raise DownloadError("A file is larger than expected; aborting.")
    return data


def extract_tarball(
    archive: Path, staging: Path,
    accept: Callable[[PurePosixPath], "PurePosixPath | None"],
    max_file_bytes: int, max_unpacked_bytes: int,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
    stage: str = "unpack",
) -> int:
    """Extract only members ``accept`` maps to a destination-relative path.

    ``accept`` receives each member's full in-archive path (including its
    top-level folder) and returns the path to extract to under ``staging``,
    or None to skip the member.
    """
    count = unpacked = 0
    on_progress(stage, 0, None)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                check_stop(should_stop)
                rel = accept(PurePosixPath(member.name))
                if rel is None or not member.isreg() or member.size > max_file_bytes:
                    continue
                unpacked += member.size
                if unpacked > max_unpacked_bytes:
                    raise DownloadError("The archive is larger than expected; aborting.")
                src = tar.extractfile(member)
                if src is None:
                    continue
                target = staging.joinpath(*rel.parts)
                target.parent.mkdir(parents=True, exist_ok=True)
                with src, target.open("wb") as fh:
                    shutil.copyfileobj(src, fh)
                count += 1
                if count % 200 == 0:
                    on_progress(stage, count, None)
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise DownloadError(f"The archive is damaged: {exc}") from exc
    on_progress(stage, count, None)
    return count


class _FetchState:
    """Shared, lock-protected progress across a fetch thread pool."""

    def __init__(self) -> None:
        self.count = 0
        self.unpacked = 0
        self.aborted = False
        self.reason: str | None = None


def fetch_many_to_dir(
    entries: list[PurePosixPath], staging: Path,
    url_for: Callable[[PurePosixPath], str],
    max_file_bytes: int, max_unpacked_bytes: int, workers: int,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
    stage: str = "download",
) -> int:
    """Fetch every entry in parallel into ``staging``; a file that fails to
    fetch is skipped, not fatal (best-effort, matches the original Sub-GHz
    downloader's behavior)."""
    total = len(entries)
    lock = threading.Lock()
    state = _FetchState()

    def worker(rel: PurePosixPath) -> None:
        with lock:
            if state.aborted:
                return
        if should_stop():
            with lock:
                state.aborted, state.reason = True, "stop"
            return
        try:
            data = fetch_bytes(url_for(rel), max_file_bytes)
        except DownloadError:
            return                                    # best-effort: skip this one file
        with lock:
            if state.aborted:
                return
            state.unpacked += len(data)
            if state.unpacked > max_unpacked_bytes:
                state.aborted, state.reason = True, "size"
                return
        target = staging.joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        with lock:
            state.count += 1
            count = state.count
        if count % 50 == 0:
            on_progress(stage, count, total)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(worker, entries))

    if state.reason == "stop" or should_stop():
        raise Cancelled
    if state.reason == "size":
        raise DownloadError("The database is larger than expected; aborting.")
    on_progress(stage, state.count, total)
    return state.count


def replace_dir_atomically(dest: Path, populate: Callable[[Path], int]) -> int:
    """Call ``populate(staging_dir)`` to fill a fresh staging directory, then
    atomically swap it in for ``dest``; restores the previous ``dest`` if the
    swap itself fails. Exceptions from ``populate`` propagate unchanged, and
    leave ``dest`` untouched."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".dl-") as tmp:
        staging = Path(tmp) / "tree"
        count = populate(staging)
        old = Path(tmp) / "old"
        if dest.exists():
            dest.rename(old)
        try:
            staging.rename(dest)
        except OSError:
            if old.exists():
                old.rename(dest)            # keep the previous tree on failure
            raise
    return count
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_core_downloader.py -v`
Expected: PASS (13 tests)

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check flint/core/_downloader.py tests/test_core_downloader.py
.venv/bin/mypy flint/core/_downloader.py
git add flint/core/_downloader.py tests/test_core_downloader.py
git commit -m "feat(core): add generic download engine (fetch, extract, atomic replace)"
```

---

## Task 2: Community database extension layer

**Files:**
- Create: `flint/core/_community_db.py`
- Test: `tests/test_core_community_db.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_core_community_db.py
"""GitHub-specific download strategies built on flint/core/_downloader.py:
whole-repo tarball, and tree-API subdirectory fetch."""
import io
import json
import tarfile
from pathlib import Path, PurePosixPath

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

    tree_url = _tree(tmp_path, [
        ("BadUSB/real.txt", "blob", 3),
        ("BadUSB/link.txt", "blob", 3),
    ])
    # link.txt has a symlink mode (120000) — patch it in directly, _tree() above
    # only supports blob/tree, so build the json manually here instead.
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_core_community_db.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'flint.core._community_db'`

- [ ] **Step 3: Write the implementation**

```python
# flint/core/_community_db.py
"""GitHub-specific download strategies, built on flint/core/_downloader.py:

- fetch_tarball: whole-repo tarball via codeload.github.com (used by Flipper-IRDB)
- fetch_tree_subdir: one subdirectory via the Git Trees API + per-file raw fetch
  (used by UberGuidoZ/Flipper, whose full repo is too large to tarball)

Callers supply ``accept`` to decide which files to keep and where under the
destination they land — this module has no opinion on file extensions.
"""
from __future__ import annotations

import json
import urllib.parse
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core._downloader import (
    DownloadError,
    check_stop,
    extract_tarball,
    fetch_bytes,
    fetch_many_to_dir,
    fetch_to_file,
    replace_dir_atomically,
)

_DEFAULT_MAX_ARCHIVE_BYTES = 120 * 1024 * 1024
_DEFAULT_MAX_TREE_BYTES = 20 * 1024 * 1024
_DEFAULT_MAX_UNPACKED_BYTES = 400 * 1024 * 1024
_DEFAULT_MAX_FILE_BYTES = 8 * 1024 * 1024
_DEFAULT_WORKERS = 6


def fetch_tarball(
    *, url: str, dest: Path,
    accept: Callable[[PurePosixPath], "PurePosixPath | None"],
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
    max_archive_bytes: int = _DEFAULT_MAX_ARCHIVE_BYTES,
    max_unpacked_bytes: int = _DEFAULT_MAX_UNPACKED_BYTES,
    max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES,
) -> int:
    """Download the whole repo at ``url`` as a tarball and extract only the
    members ``accept`` keeps. ``accept`` receives each member's path with its
    top-level folder already stripped off."""

    def populate(staging: Path) -> int:
        archive = staging.parent / "archive.tar.gz"
        fetch_to_file(url, archive, max_archive_bytes, on_progress, should_stop,
                      stage="download")

        def accept_stripped(member: PurePosixPath) -> "PurePosixPath | None":
            parts = member.parts[1:]           # drop the archive's own top folder
            if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
                return None
            return accept(PurePosixPath(*parts))

        count = extract_tarball(archive, staging, accept_stripped, max_file_bytes,
                                max_unpacked_bytes, on_progress, should_stop, stage="unpack")
        if count == 0:
            raise DownloadError("The archive contained no matching files.")
        check_stop(should_stop)
        return count

    return replace_dir_atomically(dest, populate)


def fetch_tree_subdir(
    *, subdir: str, tree_url: str, raw_base: str, dest: Path,
    accept: Callable[[PurePosixPath], "PurePosixPath | None"],
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
    max_tree_bytes: int = _DEFAULT_MAX_TREE_BYTES,
    max_unpacked_bytes: int = _DEFAULT_MAX_UNPACKED_BYTES,
    max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES,
    workers: int = _DEFAULT_WORKERS,
) -> int:
    """List ``subdir`` via the Git Trees API (``tree_url``) and fetch each
    matching file from ``raw_base/subdir/<path>``. ``accept`` receives each
    entry's path relative to ``subdir`` and returns the path to extract to,
    or None to skip it."""
    prefix = f"{subdir}/"

    def safe_relative(path: str) -> "PurePosixPath | None":
        if not path.startswith(prefix):
            return None
        parts = PurePosixPath(path[len(prefix):]).parts
        if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
            return None
        return accept(PurePosixPath(*parts))

    def list_entries() -> list[PurePosixPath]:
        raw = fetch_bytes(tree_url, max_tree_bytes)
        check_stop(should_stop)
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise DownloadError(f"The file listing is damaged: {exc}") from exc
        if data.get("truncated"):
            raise DownloadError("The file listing was truncated by the server; aborting.")
        out = []
        for item in data.get("tree", []):
            if item.get("type") != "blob" or item.get("mode") not in ("100644", "100755"):
                continue                                    # skip symlinks (120000) etc.
            rel = safe_relative(item.get("path", ""))
            if rel is None:
                continue
            if (item.get("size") or 0) > max_file_bytes:
                continue
            out.append(rel)
        return out

    def populate(staging: Path) -> int:
        entries = list_entries()
        if not entries:
            raise DownloadError("The file listing contained no matching files.")

        def url_for(rel: PurePosixPath) -> str:
            rel_url = "/".join(urllib.parse.quote(p) for p in rel.parts)
            return f"{raw_base}/{subdir}/{rel_url}"

        count = fetch_many_to_dir(entries, staging, url_for, max_file_bytes,
                                  max_unpacked_bytes, workers, on_progress, should_stop)
        if count == 0:
            raise DownloadError("Could not download any matching files.")
        return count

    return replace_dir_atomically(dest, populate)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_core_community_db.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check flint/core/_community_db.py tests/test_core_community_db.py
.venv/bin/mypy flint/core/_community_db.py
git add flint/core/_community_db.py tests/test_core_community_db.py
git commit -m "feat(core): add GitHub community-db fetch strategies on the download engine"
```

---

## Task 3: Refactor `_irdb.py` onto the new engine

**Files:**
- Modify: `tools/ir/_irdb.py` (full rewrite, same public API)
- Test: `tests/test_irdb.py` (existing — must pass unmodified)

- [ ] **Step 1: Confirm the existing test file and its exact assertions**

Run: `grep -n "def test_" tests/test_irdb.py`
Read every test in that file before changing `_irdb.py` — the refactor must keep
`download_database(dest, on_progress, should_stop=lambda: False, url=IRDB_URL)`
returning the same `int` and raising the same `DownloadError`/`Cancelled` types in the
same situations (empty result, damaged archive, oversized archive, size, cancellation).

- [ ] **Step 2: Run the existing suite now, before touching the file, to get a clean baseline**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_irdb.py -v`
Expected: PASS (baseline — all green before the refactor)

- [ ] **Step 3: Rewrite `_irdb.py` as a thin wrapper**

```python
# tools/ir/_irdb.py
"""Download the Flipper-IRDB community database (CC0) into the user's IR folder.

Thin wrapper over flint.core._community_db.fetch_tarball: this module only
supplies what's specific to Flipper-IRDB (its pinned ref, URL, and the .ir
file filter). See flint/core/_community_db.py and flint/core/_downloader.py
for the actual fetch/extract/replace mechanics.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core._community_db import fetch_tarball
from flint.core._downloader import Cancelled, DownloadError  # re-exported for callers

__all__ = ["DownloadError", "Cancelled", "download_database", "IRDB_REF", "IRDB_URL"]

IRDB_REF = "d126fb1b6f1e114c52b4a8c19839ea65e3a9c24d"   # logickworkshop/Flipper-IRDB, 2026-04-11
IRDB_URL = f"https://codeload.github.com/logickworkshop/Flipper-IRDB/tar.gz/{IRDB_REF}"


def _accept(rel: PurePosixPath) -> "PurePosixPath | None":
    return rel if rel.suffix.lower() == ".ir" else None


def download_database(
    dest: Path,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool] = lambda: False,
    url: str = IRDB_URL,
) -> int:
    """Fetch and unpack the database into ``dest``; returns the number of files.

    ``on_progress(stage, done, total)`` is called with stage "download" (bytes,
    total None when the server doesn't say) then "unpack" (files, total None).
    """
    return fetch_tarball(url=url, dest=dest, accept=_accept,
                         on_progress=on_progress, should_stop=should_stop)
```

- [ ] **Step 4: Run the existing suite again to confirm nothing broke**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_irdb.py -v`
Expected: PASS, same test count as the Step 2 baseline

- [ ] **Step 5: Run the full suite once as a regression check (other modules import `_irdb`)**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -k "irdb or ir_remote" -v`
Expected: PASS

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff check tools/ir/_irdb.py
.venv/bin/mypy tools/ir/_irdb.py
git add tools/ir/_irdb.py
git commit -m "refactor(ir): rebuild _irdb.py on the shared community-db engine"
```

---

## Task 4: Refactor `_subdb.py` onto the new engine

**Files:**
- Modify: `tools/rf/_subdb.py` (full rewrite, same public API)
- Test: `tests/test_subghz_subdb.py` (existing — must pass unmodified)

- [ ] **Step 1: Run the existing suite now, before touching the file, to get a clean baseline**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_subghz_subdb.py -v`
Expected: PASS (baseline)

- [ ] **Step 2: Rewrite `_subdb.py` as a thin wrapper**

```python
# tools/rf/_subdb.py
"""Download the UberGuidoZ/Flipper community Sub-GHz collection (GPL-3.0) into the
user's Sub-GHz folder.

Thin wrapper over flint.core._community_db.fetch_tree_subdir: this module only
supplies what's specific to this collection (pinned ref, the Sub-GHz/ prefix,
and the .sub file filter). See flint/core/_community_db.py and
flint/core/_downloader.py for the actual fetch/extract/replace mechanics.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core._community_db import fetch_tree_subdir
from flint.core._downloader import Cancelled, DownloadError  # re-exported for callers

__all__ = [
    "DownloadError", "Cancelled", "download_database",
    "SUBDB_REF", "SUBDB_SUBDIR", "SUBDB_TREE_URL", "SUBDB_RAW_BASE",
]

SUBDB_REF = "41fc08dbc4c53cf2c87dd4f2de3d3a5fe3eb016f"   # UberGuidoZ/Flipper, 2026-07-28
SUBDB_SUBDIR = "Sub-GHz"
SUBDB_TREE_URL = (
    f"https://api.github.com/repos/UberGuidoZ/Flipper/git/trees/{SUBDB_REF}?recursive=1"
)
SUBDB_RAW_BASE = f"https://raw.githubusercontent.com/UberGuidoZ/Flipper/{SUBDB_REF}"


def _accept(rel: PurePosixPath) -> "PurePosixPath | None":
    return rel if rel.suffix.lower() == ".sub" else None


def download_database(
    dest: Path,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool] = lambda: False,
    tree_url: str = SUBDB_TREE_URL,
    raw_base: str = SUBDB_RAW_BASE,
) -> int:
    """Fetch and write the collection into ``dest``; returns the number of files.

    ``on_progress(stage, done, total)`` is called with stage "list" (files found, total
    None while listing, then both equal to the count) then "download" (files written,
    total = files to fetch).
    """
    return fetch_tree_subdir(subdir=SUBDB_SUBDIR, tree_url=tree_url, raw_base=raw_base,
                             dest=dest, accept=_accept,
                             on_progress=on_progress, should_stop=should_stop)
```

Note: the old module called `on_progress("list", ...)` explicitly before listing; the new
`fetch_tree_subdir` does the listing inline without a "list" progress stage. Check
`tests/test_subghz_subdb.py`'s assertions on `steps` (it asserts `"list" in steps and
"download" in steps` in one test) — if that assertion exists, add a `on_progress("list", 0,
None)` call at the start of `download_database` here (feature-wrapper level, not the shared
engine) to keep it:

```python
def download_database(
    dest: Path,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool] = lambda: False,
    tree_url: str = SUBDB_TREE_URL,
    raw_base: str = SUBDB_RAW_BASE,
) -> int:
    on_progress("list", 0, None)
    return fetch_tree_subdir(subdir=SUBDB_SUBDIR, tree_url=tree_url, raw_base=raw_base,
                             dest=dest, accept=_accept,
                             on_progress=on_progress, should_stop=should_stop)
```

- [ ] **Step 3: Run the existing suite again to confirm nothing broke**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_subghz_subdb.py -v`
Expected: PASS, same test count as the Step 1 baseline. If the "list" stage assertion
fails, apply the amendment shown in Step 2 and rerun.

- [ ] **Step 4: Run the full RF test suite as a regression check**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -k "subghz or subdb" -v`
Expected: PASS

- [ ] **Step 5: Lint and commit**

```bash
.venv/bin/ruff check tools/rf/_subdb.py
.venv/bin/mypy tools/rf/_subdb.py
git add tools/rf/_subdb.py
git commit -m "refactor(rf): rebuild _subdb.py on the shared community-db engine"
```

---

## Task 5: Expand `hid_inject()` HAL coverage

**Files:**
- Modify: `flint/hal/real/hid.py`
- Modify: `flint/hal/mock/hid.py`
- Modify: `tests/test_hal_hid.py` (add new cases; keep existing ones passing)

- [ ] **Step 1: Write the failing tests (added to the existing file)**

Append to `tests/test_hal_hid.py`:

```python
def test_mock_hid_inject_digits_and_punctuation(hal):
    assert hal.hid_inject("STRING line1, line2.\n") is None


def test_mock_hid_inject_function_keys_and_arrows(hal):
    assert hal.hid_inject("F5\nUP\nDOWN\nLEFT\nRIGHT\n") is None


def test_real_hid_inject_rejects_non_us_layout(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    fake_dev = tmp_path / "hidg0"
    monkeypatch.setattr("flint.hal.real.hid._HID_DEVICE", str(fake_dev))
    hal = RealHidHAL()
    with pytest.raises(NotImplementedError):
        hal.inject("STRING hi\n", layout="br")


def test_real_hid_inject_multi_modifier_line(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    fake_dev = tmp_path / "hidg0"
    monkeypatch.setattr("flint.hal.real.hid._HID_DEVICE", str(fake_dev))
    hal = RealHidHAL()
    hal.inject("CTRL ALT DELETE\n")
    written = fake_dev.read_bytes()
    # one press report (modifiers set, keycode set) + one release report (all zero)
    assert len(written) == 16
    press = written[:8]
    assert press[0] == (0x01 | 0x04)          # CTRL | ALT modifier bits
    assert press[2] != 0                       # DELETE keycode present
    assert written[8:] == bytes(8)             # release report


def test_real_hid_inject_digit_and_punctuation_keys(monkeypatch, tmp_path):
    from flint.hal.real.hid import RealHidHAL

    fake_dev = tmp_path / "hidg0"
    monkeypatch.setattr("flint.hal.real.hid._HID_DEVICE", str(fake_dev))
    hal = RealHidHAL()
    hal.inject("STRING 1,.\n")
    written = fake_dev.read_bytes()
    assert len(written) == 4 * 8               # 3 chars + trailing ENTER-less string: 3 press+release pairs... see note below
```

Note for Step 1's last test: `STRING` in DuckyScript does not append a trailing ENTER by
itself (that's a separate `ENTER` line) — `STRING 1,.` is 3 characters (`1`, `,`, `.`), so
the device receives 3 press+release pairs = 6 reports = 48 bytes. Fix the assertion before
running:

```python
    assert len(written) == 6 * 8
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_hid.py -v`
Expected: FAIL — `NotImplementedError` not raised (layout is currently ignored), and the
digit/punctuation/function-key/arrow lookups return `None` reports today (keys not in the
table), so no bytes get written and the real-HAL byte-length assertions fail too.

- [ ] **Step 3: Rewrite `flint/hal/real/hid.py`**

```python
# flint/hal/real/hid.py
import time

from flint.hal.ports import HidPort

_HID_DEVICE = "/dev/hidg0"

# USB HID usage IDs (US layout). Each value is (modifier_bits, keycode) —
# modifier_bits is 0 for a plain key, or the HID modifier byte bit(s) needed
# for a shifted/typed character (e.g. "!" needs LEFT SHIFT + "1"'s keycode).
_LEFT_SHIFT = 0x02
_LEFT_CTRL = 0x01
_LEFT_ALT = 0x04
_LEFT_GUI = 0x08

_LETTERS = {chr(c): (0x00, 0x04 + (c - ord("a"))) for c in range(ord("a"), ord("z") + 1)}
_LETTERS_UPPER = {chr(c): (_LEFT_SHIFT, 0x04 + (c - ord("A"))) for c in range(ord("A"), ord("Z") + 1)}

# Digits: '1'..'9' -> 0x1E..0x26, '0' -> 0x27
_DIGITS = {str(n): (0x00, 0x1E + (n - 1) if n != 0 else 0x27) for n in range(0, 10)}
_DIGITS_SHIFTED = {  # top-row shifted symbols
    "!": (_LEFT_SHIFT, 0x1E), "@": (_LEFT_SHIFT, 0x1F), "#": (_LEFT_SHIFT, 0x20),
    "$": (_LEFT_SHIFT, 0x21), "%": (_LEFT_SHIFT, 0x22), "^": (_LEFT_SHIFT, 0x23),
    "&": (_LEFT_SHIFT, 0x24), "*": (_LEFT_SHIFT, 0x25), "(": (_LEFT_SHIFT, 0x26),
    ")": (_LEFT_SHIFT, 0x27),
}

_PUNCTUATION = {
    "-": (0x00, 0x2D), "_": (_LEFT_SHIFT, 0x2D),
    "=": (0x00, 0x2E), "+": (_LEFT_SHIFT, 0x2E),
    "[": (0x00, 0x2F), "{": (_LEFT_SHIFT, 0x2F),
    "]": (0x00, 0x30), "}": (_LEFT_SHIFT, 0x30),
    "\\": (0x00, 0x31), "|": (_LEFT_SHIFT, 0x31),
    ";": (0x00, 0x33), ":": (_LEFT_SHIFT, 0x33),
    "'": (0x00, 0x34), '"': (_LEFT_SHIFT, 0x34),
    "`": (0x00, 0x35), "~": (_LEFT_SHIFT, 0x35),
    ",": (0x00, 0x36), "<": (_LEFT_SHIFT, 0x36),
    ".": (0x00, 0x37), ">": (_LEFT_SHIFT, 0x37),
    "/": (0x00, 0x38), "?": (_LEFT_SHIFT, 0x38),
}

_NAMED_KEYS = {
    " ": (0x00, 0x2C), "SPACE": (0x00, 0x2C),
    "ENTER": (0x00, 0x28), "\n": (0x00, 0x28),
    "TAB": (0x00, 0x2B), "\t": (0x00, 0x2B),
    "BACKSPACE": (0x00, 0x2A),
    "ESC": (0x00, 0x29), "ESCAPE": (0x00, 0x29),
    "DELETE": (0x00, 0x4C),
    "INSERT": (0x00, 0x49),
    "HOME": (0x00, 0x4A),
    "END": (0x00, 0x4D),
    "PAGEUP": (0x00, 0x4B),
    "PAGEDOWN": (0x00, 0x4E),
    "CAPSLOCK": (0x00, 0x39),
    "UP": (0x00, 0x52), "UPARROW": (0x00, 0x52),
    "DOWN": (0x00, 0x51), "DOWNARROW": (0x00, 0x51),
    "LEFT": (0x00, 0x50), "LEFTARROW": (0x00, 0x50),
    "RIGHT": (0x00, 0x4F), "RIGHTARROW": (0x00, 0x4F),
    **{f"F{n}": (0x00, 0x3A + (n - 1)) for n in range(1, 13)},  # F1..F12 -> 0x3A..0x45
}

_MODIFIER_KEYWORDS = {
    "GUI": _LEFT_GUI, "WINDOWS": _LEFT_GUI, "COMMAND": _LEFT_GUI,
    "CTRL": _LEFT_CTRL, "CONTROL": _LEFT_CTRL,
    "ALT": _LEFT_ALT,
    "SHIFT": _LEFT_SHIFT,
}

_CHAR_TABLE: dict[str, tuple[int, int]] = {
    **_LETTERS, **_LETTERS_UPPER, **_DIGITS, **_DIGITS_SHIFTED, **_PUNCTUATION,
}

_KEY_RELEASE = bytes(8)  # 8 zero bytes = all keys released


class RealHidHAL(HidPort):
    def inject(self, script: str, layout: str = "us") -> None:
        if layout != "us":
            raise NotImplementedError(f"hid_inject: only 'us' is supported, got {layout!r}")
        if not script:
            return
        with open(_HID_DEVICE, "wb") as dev:
            for line in script.splitlines():
                self._exec_line(dev, line.strip())

    def _exec_line(self, dev, line: str) -> None:
        if not line or line.startswith("REM"):
            return

        if line.startswith("DELAY "):
            time.sleep(int(line.split(None, 1)[1]) / 1000.0)
            return

        if line.startswith("STRING "):
            for ch in line[7:]:
                self._send(dev, *self._lookup_char(ch))
            return

        self._send(dev, *self._lookup_line(line))

    def _lookup_char(self, ch: str) -> tuple[int, int]:
        return _CHAR_TABLE.get(ch, (0x00, 0x00))

    def _lookup_line(self, line: str) -> tuple[int, int]:
        """A non-STRING line is one or more space-separated tokens: zero or
        more modifier keywords, then exactly one key token."""
        tokens = line.split()
        modifiers = 0
        keycode = 0x00
        for tok in tokens:
            mod = _MODIFIER_KEYWORDS.get(tok.upper())
            if mod is not None:
                modifiers |= mod
                continue
            named = _NAMED_KEYS.get(tok.upper())
            if named is not None:
                keycode = named[1]
                continue
            if len(tok) == 1:
                char_mods, char_code = self._lookup_char(tok)
                modifiers |= char_mods
                keycode = char_code
        return modifiers, keycode

    def _send(self, dev, modifiers: int, keycode: int) -> None:
        if modifiers == 0 and keycode == 0:
            return
        press = bytes([modifiers, 0x00, keycode, 0, 0, 0, 0, 0])
        dev.write(press)
        dev.flush()
        dev.write(_KEY_RELEASE)
        dev.flush()
```

- [ ] **Step 4: Update `flint/hal/mock/hid.py`**

The mock already accepts any `layout` value and any script without validating key names
(it only logs). No functional change needed — confirm this explicitly by rereading it:

```python
# flint/hal/mock/hid.py (unchanged)
import logging

from flint.hal.ports import HidPort

_log = logging.getLogger(__name__)


class MockHidHAL(HidPort):
    def inject(self, script: str, layout: str = "us") -> None:
        if not script:
            return
        for line in script.splitlines():
            _log.debug("[HID mock] layout=%s  %s", layout, line)
```

If the file already matches this exactly, make no edit — this step is a verification, not
a change.

- [ ] **Step 5: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_hal_hid.py -v`
Expected: PASS (all original tests + the new ones from Step 1)

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff check flint/hal/real/hid.py tests/test_hal_hid.py
.venv/bin/mypy flint/hal/real/hid.py
git add flint/hal/real/hid.py tests/test_hal_hid.py
git commit -m "feat(hal): expand hid_inject keymap, reject non-US layout on real HAL"
```

---

## Task 6: DuckyScript parser (`tools/badusb/_ducky.py`)

**Files:**
- Create: `tools/badusb/__init__.py` (empty)
- Create: `tools/badusb/_ducky.py`
- Test: `tests/test_badusb_ducky.py`

- [ ] **Step 1: Create the package marker**

```python
# tools/badusb/__init__.py
```

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_badusb_ducky.py
"""DuckyScript -> rendered lines ready for ctx.hal.hid_inject(), one call per
resolved line. Delay/repeat/default-delay are resolved here, not in the HAL."""
import pytest


def test_parse_passes_through_simple_lines():
    from tools.badusb._ducky import parse

    lines = parse("STRING hello\nENTER\n")
    assert lines == ["STRING hello", "ENTER"]


def test_parse_expands_default_delay_between_lines():
    from tools.badusb._ducky import parse

    lines = parse("DEFAULT_DELAY 100\nSTRING a\nSTRING b\n")
    assert lines == ["STRING a", "DELAY 100", "STRING b", "DELAY 100"]


def test_parse_expands_repeat_of_previous_line():
    from tools.badusb._ducky import parse

    lines = parse("STRING x\nREPEAT 2\n")
    assert lines == ["STRING x", "STRING x", "STRING x"]


def test_parse_rejects_repeat_with_no_previous_line():
    from tools.badusb._ducky import DuckyParseError, parse

    with pytest.raises(DuckyParseError):
        parse("REPEAT 2\n")


def test_parse_ignores_comments_and_blank_lines():
    from tools.badusb._ducky import parse

    lines = parse("REM a comment\n\nSTRING a\n")
    assert lines == ["STRING a"]


def test_parse_combines_default_delay_with_explicit_delay():
    from tools.badusb._ducky import parse

    lines = parse("DEFAULT_DELAY 50\nDELAY 200\nSTRING a\n")
    assert lines == ["DELAY 200", "DELAY 50", "STRING a", "DELAY 50"]


def test_parse_string_delay_splits_string_into_per_character_lines():
    from tools.badusb._ducky import parse

    lines = parse("STRING_DELAY 50\nSTRING ab\n")
    assert lines == ["STRING a", "DELAY 50", "STRING b", "DELAY 50"]


def test_parse_string_delay_does_not_affect_non_string_lines():
    from tools.badusb._ducky import parse

    lines = parse("STRING_DELAY 50\nENTER\n")
    assert lines == ["ENTER"]
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_badusb_ducky.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.badusb._ducky'`

- [ ] **Step 4: Write the implementation**

```python
# tools/badusb/_ducky.py
"""DuckyScript -> a flat list of lines ready for ctx.hal.hid_inject(), one
call per resolved line. Resolves DEFAULT_DELAY/REPEAT here (script-level
control flow) so the HAL only ever sees a single key/string/delay action per
call — the HAL stays the dumb transport, this stays the only place that
understands DuckyScript as a language.
"""
from __future__ import annotations


class DuckyParseError(Exception):
    """Script can't be parsed; message is fit to show the user."""


def parse(script: str) -> list[str]:
    default_delay: int | None = None
    string_delay: int | None = None
    out: list[str] = []
    previous: str | None = None

    for raw in script.splitlines():
        line = raw.strip()
        if not line or line.startswith("REM"):
            continue

        if line.startswith("DEFAULT_DELAY ") or line.startswith("DEFAULTDELAY "):
            default_delay = int(line.split(None, 1)[1])
            continue

        if line.startswith("STRING_DELAY "):
            string_delay = int(line.split(None, 1)[1])
            continue

        if line.startswith("REPEAT "):
            if previous is None:
                raise DuckyParseError("REPEAT with no previous line to repeat")
            count = int(line.split(None, 1)[1])
            for _ in range(count):
                out.append(previous)
                if default_delay:
                    out.append(f"DELAY {default_delay}")
            continue

        if line.startswith("STRING ") and string_delay:
            text = line[7:]
            for ch in text:
                out.append(f"STRING {ch}")
                out.append(f"DELAY {string_delay}")
            previous = line
            continue

        out.append(line)
        if default_delay:
            out.append(f"DELAY {default_delay}")
        previous = line

    return out
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_badusb_ducky.py -v`
Expected: PASS (8 tests)

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff check tools/badusb/_ducky.py tests/test_badusb_ducky.py
.venv/bin/mypy tools/badusb/_ducky.py
git add tools/badusb/__init__.py tools/badusb/_ducky.py tests/test_badusb_ducky.py
git commit -m "feat(badusb): add DuckyScript parser (DEFAULT_DELAY/STRING_DELAY/REPEAT resolution)"
```

---

## Task 7: BadUSB payload downloader (`tools/badusb/_payloaddb.py`)

**Files:**
- Create: `tools/badusb/_payloaddb.py`
- Test: `tests/test_badusb_payloaddb.py`

- [ ] **Step 1: Commit ref for the BadUSB folder**

Already pinned (resolved 2026-12-07 via `curl -s
https://api.github.com/repos/UberGuidoZ/Flipper/commits/main`): `9cc7b0c8e8f7fefece879b944c1324cb5c0cdf7a`.
Used directly as `PAYLOADDB_REF` in Step 4 — same convention as `IRDB_REF`/`SUBDB_REF`
(pinned for reproducibility; bump it in a future PR to update the collection).

- [ ] **Step 2: Write the failing tests**

```python
# tests/test_badusb_payloaddb.py
"""Download the UberGuidoZ/Flipper BadUSB/ folder: listing, fetch, filtering
out ReadMe.md, atomic replace. Network-free, same pattern as
tests/test_subghz_subdb.py."""
import json


def _tree(tmp_path, entries):
    path = tmp_path / "tree.json"
    mode = {"blob": "100644", "tree": "040000"}
    path.write_text(json.dumps({
        "sha": "deadbeef", "truncated": False,
        "tree": [{"path": p, "type": t, "size": s, "sha": "x", "mode": mode[t]}
                 for p, t, s in entries],
    }))
    return path.as_uri()


def _raw_tree(tmp_path, files):
    root = tmp_path / "raw"
    for rel, content in files.items():
        target = root / "BadUSB" / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    return root.as_uri()


def test_download_extracts_payloads_and_skips_readme(tmp_path):
    from tools.badusb import _payloaddb

    tree_url = _tree(tmp_path, [
        ("BadUSB/Windows/reverse_shell.txt", "blob", 7),
        ("BadUSB/ReadMe.md", "blob", 3),
    ])
    raw_base = _raw_tree(tmp_path, {"Windows/reverse_shell.txt": b"STRING a\n"})
    dest = tmp_path / "badusb" / "UberGuidoZ"
    n = _payloaddb.download_database(
        dest, lambda *a: None, tree_url=tree_url, raw_base=raw_base)
    assert n == 1
    assert (dest / "Windows" / "reverse_shell.txt").read_bytes() == b"STRING a\n"
    assert not (dest / "ReadMe.md").exists()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_badusb_payloaddb.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.badusb._payloaddb'`

- [ ] **Step 4: Write the implementation**

```python
# tools/badusb/_payloaddb.py
"""Download the UberGuidoZ/Flipper community BadUSB payload collection
(GPL-3.0) into the user's BadUSB folder.

Thin wrapper over flint.core._community_db.fetch_tree_subdir — see
flint/core/_community_db.py and flint/core/_downloader.py for the actual
fetch/extract/replace mechanics. Same strategy as tools/rf/_subdb.py, same
source repository, different subdirectory.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core._community_db import fetch_tree_subdir
from flint.core._downloader import Cancelled, DownloadError  # re-exported for callers

__all__ = [
    "DownloadError", "Cancelled", "download_database",
    "PAYLOADDB_REF", "PAYLOADDB_SUBDIR", "PAYLOADDB_TREE_URL", "PAYLOADDB_RAW_BASE",
]

PAYLOADDB_REF = "9cc7b0c8e8f7fefece879b944c1324cb5c0cdf7a"   # UberGuidoZ/Flipper, 2026-12-07
PAYLOADDB_SUBDIR = "BadUSB"
PAYLOADDB_TREE_URL = (
    f"https://api.github.com/repos/UberGuidoZ/Flipper/git/trees/{PAYLOADDB_REF}?recursive=1"
)
PAYLOADDB_RAW_BASE = f"https://raw.githubusercontent.com/UberGuidoZ/Flipper/{PAYLOADDB_REF}"

_SKIP_NAMES = {"readme.md"}


def _accept(rel: PurePosixPath) -> "PurePosixPath | None":
    return None if rel.name.lower() in _SKIP_NAMES else rel


def download_database(
    dest: Path,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool] = lambda: False,
    tree_url: str = PAYLOADDB_TREE_URL,
    raw_base: str = PAYLOADDB_RAW_BASE,
) -> int:
    """Fetch and write the BadUSB payload collection into ``dest``; returns the
    number of files. ``on_progress(stage, done, total)`` mirrors
    ``tools.rf._subdb.download_database``."""
    on_progress("list", 0, None)
    return fetch_tree_subdir(subdir=PAYLOADDB_SUBDIR, tree_url=tree_url, raw_base=raw_base,
                             dest=dest, accept=_accept,
                             on_progress=on_progress, should_stop=should_stop)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_badusb_payloaddb.py -v`
Expected: PASS

- [ ] **Step 6: Lint and commit**

```bash
.venv/bin/ruff check tools/badusb/_payloaddb.py tests/test_badusb_payloaddb.py
.venv/bin/mypy tools/badusb/_payloaddb.py
git add tools/badusb/_payloaddb.py tests/test_badusb_payloaddb.py
git commit -m "feat(badusb): add community payload downloader (UberGuidoZ/Flipper BadUSB/)"
```

---

## Task 8: BadUSB tool (`tools/badusb/badusb.py`)

**Files:**
- Create: `tools/badusb/_library.py` (payload storage root, mirrors `tools/rf/_sublibrary.py`'s shape)
- Create: `tools/badusb/badusb.py`
- Test: `tests/test_badusb_tool.py`

- [ ] **Step 1: Write `_library.py`**

```python
# tools/badusb/_library.py
"""Where BadUSB payloads live on disk: the user's own files, plus a read-only
downloaded community copy. Mirrors tools/rf/_sublibrary.py's shape."""
from __future__ import annotations

from pathlib import Path


class PayloadLibrary:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (Path.home() / ".flint" / "badusb")
        self.user_root = self.root
        self.db_dir = self.root / "Community Database"
        self.user_root.mkdir(parents=True, exist_ok=True)

    def has_database(self) -> bool:
        return self.db_dir.is_dir() and any(self.db_dir.iterdir())

    def is_user_file(self, path: Path) -> bool:
        try:
            path.relative_to(self.db_dir)
            return False
        except ValueError:
            return path.is_relative_to(self.user_root) if hasattr(path, "is_relative_to") \
                else str(path).startswith(str(self.user_root))
```

- [ ] **Step 2: Write the failing tool tests**

```python
# tests/test_badusb_tool.py
"""Screen-state-machine contract for the BadUSB tool: navigation and key
handling, mocked HAL. Follows the same shape as tests covering
tools/rf/subghz.py's Home/Browse/Download screens."""
import os
os.environ["FLINT_MOCK_HAL"] = "1"

import pytest
from unittest.mock import MagicMock

from tools.badusb.badusb import BadUsbTool


@pytest.fixture
def tool(tmp_path):
    from tools.badusb._library import PayloadLibrary

    t = BadUsbTool(library=PayloadLibrary(root=tmp_path))
    ctx = MagicMock()
    ctx.hal.hid_inject = MagicMock()
    t.init(ctx)
    return t


def test_starts_on_home_screen(tool):
    assert tool._screen == "home"


def test_home_select_opens_browse(tool):
    tool.on_key("OK")           # Home has one row today: "Payloads"
    assert tool._screen == "browse"


def test_back_from_browse_returns_home(tool):
    tool.on_key("OK")
    tool.on_key("BACK")
    assert tool._screen == "home"


def test_running_a_payload_calls_hid_inject(tool, tmp_path):
    payload = tool._lib.user_root / "test.txt"
    payload.write_text("STRING hi\nENTER\n")
    tool._open_payload(payload)
    assert tool._screen == "run"
    tool._run_worker(tool._gen, payload)
    tool._ctx.hal.hid_inject.assert_any_call("STRING hi", layout="us")
    tool._ctx.hal.hid_inject.assert_any_call("ENTER", layout="us")


def test_deinit_is_idempotent(tool):
    tool.deinit(tool._ctx)
    tool.deinit(tool._ctx)   # must not raise
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_badusb_tool.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'tools.badusb.badusb'`

- [ ] **Step 4: Write the tool implementation**

```python
# tools/badusb/badusb.py
"""BadUSB: run DuckyScript payloads over the USB HID gadget (/dev/hidg0).

Requires the CardputerZero's Host/Slave USB switch (left side) in Slave
position and a cable in the right-side USB-C port — see
docs/cardputer/hardware-cardputerzero.md. Everything else about this tool's
screen flow mirrors tools/rf/subghz.py's Home -> Browse -> Download pattern.
"""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from flint.core.tool import flint_tool
from flint.ui.key_hints import ACTION_BAR_H, HINT_H, render_action_bar, render_key_hints
from flint.ui.primitives import HEADER_H, draw_alert, draw_tool_header
from flint.ui.theme import Theme
from pixie.keys import KEY1
from pixie.screens.file_browser_screen import FileBrowserScreen
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen
from pixie.widgets import Modal, ProgressBar, StepTracker
from tools.badusb import _ducky, _payloaddb
from tools.badusb._library import PayloadLibrary

_HOME, _BROWSE, _DOWNLOAD, _RUN = "home", "browse", "download", "run"
_DL_STEPS = ["List", "Download", "Done"]
_PAD_X, _PAD_Y, _STEPS_H = 4, 4, 30


@flint_tool
class BadUsbTool:
    id = "badusb"
    name = "BadUSB"
    category = "BadUSB"
    icon = ""  # fa-keyboard
    help_text = """# BadUSB
Runs DuckyScript payloads as a USB keyboard against a connected host.

# Hardware setup (required)
Flip the Host/Slave switch on the left side of the device to Slave, then
connect a USB-C cable to the RIGHT-side port. The left ports, USB-A, and
Ethernet go offline while in Slave mode — that's expected.

# Controls
OK       Open a payload / run it
4        Saved: Download/Update the community payload library
ESC      Back / stop a running payload
h        This help
"""

    def __init__(self, library: PayloadLibrary | None = None) -> None:
        self._lib = library or PayloadLibrary()
        self._ctx: Any = None
        self._lock = threading.Lock()
        self._gen = 0
        self._screen = _HOME
        self._sel = 0
        self._home_items = [ListItem(label="Payloads", sublabel="Run or manage your scripts")]
        self._home_menu = ListMenuScreen(items=self._home_items, on_select=self._home_select,
                                         module_name="BadUSB")
        self._browse_screen = FileBrowserScreen(
            root=self._lib.user_root, on_select=self._open_payload, mode="file",
            filter=None, title="Payloads", bounded=True)
        self._modal: Modal | None = None
        self._notice: str | None = None
        self._notice_variant = "error"
        self._dl: dict[str, Any] = {"state": "confirm", "stage": "", "done": 0,
                                     "total": None, "files": 0, "error": None}
        self._running = False
        self._run_path: Path | None = None
        self._run_progress = (0, 0)   # (lines done, lines total)

    # ------------------------------------------------------------------ #
    # Contract                                                            #
    # ------------------------------------------------------------------ #

    def init(self, ctx: Any) -> None:
        self._orphan()
        self._ctx = ctx
        self._screen, self._sel, self._modal, self._notice = _HOME, 0, None, None

    def deinit(self, ctx: Any) -> None:
        self._orphan()
        self._running = False

    def _orphan(self) -> int:
        with self._lock:
            self._gen += 1
            return self._gen

    def _goto(self, screen: str, sel: int = 0) -> None:
        self._screen, self._sel, self._notice = screen, sel, None

    # ------------------------------------------------------------------ #
    # Input                                                               #
    # ------------------------------------------------------------------ #

    def on_key(self, ctx: Any, key: str) -> str | None:
        if self._modal is not None and self._modal.active:
            self._modal.on_key(key)
            if not self._modal.active:
                self._modal = None
            return None
        handler = {
            _HOME: self._key_home, _BROWSE: self._key_browse,
            _DOWNLOAD: self._key_download, _RUN: self._key_run,
        }[self._screen]
        return handler(key)

    def _key_home(self, key: str) -> str | None:
        self._home_menu.select(self._sel)
        result = self._home_menu.on_key(key)
        if self._screen == _HOME:
            self._sel = self._home_menu.index
        return result

    def _home_select(self, i: int) -> None:
        self._sel = i
        self._browse_screen.open_path(self._lib.user_root)
        self._goto(_BROWSE)

    def _browse_actions(self) -> list[tuple[str, Any]]:
        if self._browse_screen.cwd == self._lib.user_root:
            label = "Update" if self._lib.has_database() else "Get DB"
            return [(label, self._open_download)]
        return []

    def _key_browse(self, key: str) -> str | None:
        actions = self._browse_actions()
        if key == KEY1 and actions:
            actions[0][1]()
            return None
        result = self._browse_screen.on_key(key)
        if result == "BACK":
            self._goto(_HOME, 0)
        return None

    def _open_payload(self, path: Path) -> None:
        self._run_path = path
        self._run_progress = (0, 0)
        self._notice = None
        self._goto(_RUN)

    def _key_run(self, key: str) -> str | None:
        if key == "OK" and not self._running and self._run_path is not None:
            self._start_run(self._run_path)
        elif key == "BACK":
            self._running = False
            self._orphan()
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        return None

    def _start_run(self, path: Path) -> None:
        gen = self._orphan()
        self._running = True
        self._notice = None
        threading.Thread(target=self._run_worker, args=(gen, path), daemon=True).start()

    def _run_worker(self, gen: int, path: Path) -> None:
        try:
            script = path.read_text()
            lines = _ducky.parse(script)
        except (_ducky.DuckyParseError, OSError) as exc:
            with self._lock:
                if gen == self._gen:
                    self._running = False
                    self._notice, self._notice_variant = str(exc), "error"
            return
        total = len(lines)
        for i, line in enumerate(lines):
            with self._lock:
                if gen != self._gen:
                    return
            if line.startswith("DELAY "):
                import time
                time.sleep(int(line.split(None, 1)[1]) / 1000.0)
            else:
                try:
                    self._ctx.hal.hid_inject(line, layout="us")
                except OSError as exc:
                    with self._lock:
                        if gen == self._gen:
                            self._running = False
                            self._notice = f"HID device unavailable: {exc}"
                            self._notice_variant = "error"
                    return
            with self._lock:
                if gen == self._gen:
                    self._run_progress = (i + 1, total)
        with self._lock:
            if gen == self._gen:
                self._running = False

    # --- download ------------------------------------------------------

    def _open_download(self) -> None:
        self._dl = {"state": "confirm", "stage": "", "done": 0, "total": None,
                    "files": 0, "error": None}
        self._goto(_DOWNLOAD)

    def _key_download(self, key: str) -> str | None:
        state = self._dl["state"]
        if key == "BACK":
            gen = self._orphan()
            if state == "running":
                self._dl["state"] = "confirm"
                return None
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        elif key == "OK" and state in ("confirm", "error"):
            gen = self._orphan()
            self._dl = {"state": "running", "stage": "list", "done": 0, "total": None,
                        "files": 0, "error": None}
            threading.Thread(target=self._download_worker, args=(gen,), daemon=True).start()
        elif key == "OK" and state == "done":
            self._browse_screen.open_path(self._lib.user_root)
            self._goto(_BROWSE)
        return None

    def _download_worker(self, gen: int) -> None:
        def progress(stage: str, done: int, total: int | None) -> None:
            with self._lock:
                if gen == self._gen:
                    self._dl.update(stage=stage, done=done, total=total)

        try:
            count = _payloaddb.download_database(
                self._lib.db_dir, progress, should_stop=lambda: gen != self._gen)
            result: dict[str, Any] = {"state": "done", "files": count}
        except _payloaddb.Cancelled:
            return
        except _payloaddb.DownloadError as exc:
            result = {"state": "error", "error": str(exc)}
        except Exception as exc:  # noqa: BLE001 — never leave the screen stuck on "running"
            result = {"state": "error", "error": str(exc) or type(exc).__name__}
        with self._lock:
            if gen == self._gen:
                self._dl.update(result)

    # ------------------------------------------------------------------ #
    # Render                                                              #
    # ------------------------------------------------------------------ #

    def render(self, c, img, theme=None) -> None:
        t = theme or Theme()
        w, h = img.width, img.height
        c.rectangle([(0, 0), (w, h)], fill=t.bg)
        draw_tool_header(c, img, "BADUSB", title_color=t.accent, bg_color=t.status_bg)
        top = HEADER_H + _PAD_Y
        actions = self._browse_actions() if self._screen == _BROWSE else []
        labels = [label for label, _ in actions]
        footer_reserve = ACTION_BAR_H + 1 if labels else HINT_H + _PAD_Y
        body = (_PAD_X, top, w - 2 * _PAD_X, h - footer_reserve - top)
        {
            _HOME: self._render_home, _BROWSE: self._render_browse,
            _DOWNLOAD: self._render_download, _RUN: self._render_run,
        }[self._screen](c, img, t, body)
        if labels:
            render_action_bar(c, img, labels)
        elif self._screen != _HOME:
            render_key_hints(c, img, hints=[("ESC", "Back")], text_color=t.muted)
        if self._modal is not None and self._modal.active:
            self._modal.render(c, img)

    def _render_home(self, c, img, t, body) -> None:
        self._home_menu.select(self._sel)
        from dataclasses import replace
        self._home_menu.render(c, img, replace(t, status_bar_h=HEADER_H))

    def _render_browse(self, c, img, t, body) -> None:
        from dataclasses import replace
        self._browse_screen.render(c, img, replace(t, status_bar_h=HEADER_H),
                                   hints=[("OK", "Open"), ("ESC", "Back")],
                                   actions=[l for l, _ in self._browse_actions()] or None)

    def _render_download(self, c, img, t, body) -> None:
        x, y, w, h = body
        d = self._dl
        step = {"confirm": 0, "error": 0, "done": 2}.get(
            d["state"], 1 if d["stage"] == "download" else 0)
        StepTracker(_DL_STEPS, step).render(c, img, (x, y, w, _STEPS_H))
        y += _STEPS_H
        if d["state"] == "confirm":
            draw_alert(img, (x, y, x + w, y + 18),
                      "Press OK to download the community payload library.", draw=c,
                      variant="info")
        elif d["state"] == "running":
            frac = (d["done"] / d["total"]) if d["total"] else 0.0
            ProgressBar(fraction=frac).render(c, img, (x, y, w, 10))
            c.text((x, y + 14), f"{d['stage']}: {d['done']}" + (f"/{d['total']}" if d["total"] else ""),
                  fill=t.muted)
        elif d["state"] == "done":
            draw_alert(img, (x, y, x + w, y + 18),
                      f"Downloaded {d['files']} payload(s). Press OK.", draw=c, variant="success")
        elif d["state"] == "error":
            draw_alert(img, (x, y, x + w, y + 18), d["error"] or "Download failed.",
                      draw=c, variant="error")

    def _render_run(self, c, img, t, body) -> None:
        x, y, w, h = body
        name = self._run_path.name if self._run_path else ""
        c.text((x, y), name, fill=t.fg)
        if self._notice:
            draw_alert(img, (x, y + 20, x + w, y + 38), self._notice, draw=c,
                      variant=self._notice_variant)
            return
        if self._running:
            done, total = self._run_progress
            frac = (done / total) if total else 0.0
            ProgressBar(fraction=frac).render(c, img, (x, y + 20, w, 10))
            c.text((x, y + 34), f"Line {done}/{total}", fill=t.muted)
        else:
            draw_alert(img, (x, y + 20, x + w, y + 54),
                      "Connect a cable to the RIGHT USB-C port and flip the "
                      "USB switch to Slave. Press OK to run.", draw=c, variant="info")
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/test_badusb_tool.py -v`
Expected: PASS (5 tests)

- [ ] **Step 6: Run the full suite + lint**

```bash
FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v
.venv/bin/ruff check tools/badusb/ tests/test_badusb_tool.py
.venv/bin/mypy tools/badusb/
```

Expected: everything PASS/clean. `make lint` and `make test` must both pass before this
task is considered done (non-negotiable per `CLAUDE.md`).

- [ ] **Step 7: Commit**

```bash
git add tools/badusb/_library.py tools/badusb/badusb.py tests/test_badusb_tool.py
git commit -m "feat(badusb): add BadUSB tool (Home/Browse/Download/Run screens)"
```

---

## Task 9: USB gadget bring-up, udev rule, and docs

**Files:**
- Modify: `packaging/postinst`
- Modify: `docs/privilege-model.md`
- Modify: `docs/cardputer/hardware-cardputerzero.md`

- [ ] **Step 1: Add the udev rule and group creation to `packaging/postinst`**

Add near the existing `for grp in video input tty gpio; do usermod -aG "$grp" ...` block:

```bash
# flint-hid group: grants /dev/hidg* access for the BadUSB tool's USB HID
# gadget, without making the device world-writable or requiring root.
if ! getent group flint-hid >/dev/null; then
  groupadd --system flint-hid
fi
usermod -aG flint-hid "$TARGET_USER" || true

mkdir -p /lib/udev/rules.d
cat > /lib/udev/rules.d/99-flint-hid.rules << 'EOF'
KERNEL=="hidg*", MODE="0660", GROUP="flint-hid"
EOF
udevadm control --reload-rules 2>/dev/null || true
udevadm trigger --subsystem-match=usb 2>/dev/null || true
```

- [ ] **Step 2: Add the gadget bring-up systemd service to `packaging/postinst`**

Add alongside the existing `flint-caps.service` block:

```bash
if command -v systemctl >/dev/null 2>&1; then
  cat > /etc/systemd/system/flint-hid-gadget.service << 'EOF'
[Unit]
Description=Create the flint USB HID gadget (BadUSB)
DefaultDependencies=no
After=local-fs.target sys-kernel-config.mount
Before=flint.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/sh -c '\
  set -e; \
  G=/sys/kernel/config/usb_gadget/flint-hid; \
  [ -d "$G" ] && exit 0; \
  mkdir -p "$G"; cd "$G"; \
  echo 0x1d6b > idVendor; echo 0x0104 > idProduct; \
  mkdir -p strings/0x409; \
  echo flint-hid-0001 > strings/0x409/serialnumber; \
  echo flint > strings/0x409/manufacturer; \
  echo "flint BadUSB" > strings/0x409/product; \
  mkdir -p configs/c.1/strings/0x409; \
  echo "BadUSB" > configs/c.1/strings/0x409/configuration; \
  echo 120 > configs/c.1/MaxPower; \
  mkdir -p functions/hid.usb0; \
  echo 1 > functions/hid.usb0/protocol; \
  echo 1 > functions/hid.usb0/subclass; \
  echo 8 > functions/hid.usb0/report_length; \
  printf "\\x05\\x01\\x09\\x06\\xa1\\x01\\x05\\x07\\x19\\xe0\\x29\\xe7\\x15\\x00\\x25\\x01\\x75\\x01\\x95\\x08\\x81\\x02\\x95\\x06\\x75\\x08\\x15\\x00\\x25\\x65\\x05\\x07\\x19\\x00\\x29\\x65\\x81\\x00\\xc0" > functions/hid.usb0/report_desc; \
  ln -s functions/hid.usb0 configs/c.1/; \
  UDC=$(ls /sys/class/udc | head -n1); \
  [ -n "$UDC" ] && echo "$UDC" > UDC || echo "WARN: no UDC found, gadget not bound" >&2'

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload || true
  systemctl enable --now flint-hid-gadget.service || true
fi
```

- [ ] **Step 3: Add the device-node-access section to `docs/privilege-model.md`**

Append a new section after "## How to add a new privileged binary":

```markdown
## Device-node access via udev

Some hardware is reached through a device file (`/dev/...`) rather than a
binary that needs capabilities. For those, a udev rule grants group ownership
instead of setcap/setuid — the device file itself becomes group-readable/
writable, and the target user is added to that group at install time.

| Device | Group | Rule file | Justification |
|--------|-------|-----------|----------------|
| `/dev/hidg*` | `flint-hid` | `/lib/udev/rules.d/99-flint-hid.rules` | USB HID gadget output for the BadUSB tool (`hid_inject`) — root-owned (0600) by default |

### How to add a new device-node rule

1. Create a dedicated system group in `postinst` (`groupadd --system <name>`)
   rather than reusing an unrelated one like `video`/`gpio` — keep capability
   boundaries legible.
2. Add the target user to that group (`usermod -aG <name> "$TARGET_USER"`).
3. Write a rule under `/lib/udev/rules.d/`: `KERNEL=="<pattern>", MODE="0660", GROUP="<name>"`.
4. `udevadm control --reload-rules && udevadm trigger` so it applies without a reboot.
5. Add a row to the table above and document the device in this file.
```

- [ ] **Step 4: Document the USB Host/Slave switch in `docs/cardputer/hardware-cardputerzero.md`**

Add a new section after "## USB Ports":

```markdown
## USB Host/Slave switch

A physical toggle switch on the **left side** of the device selects the role
of the single CM0 dwc2 USB controller (confirmed on real hardware,
2026-12-07 — not documented in the schematic-derived sections above, only in
the official M5Stack docs at <https://docs.m5stack.com/en/CardputerZero>):

| Switch position | dwc2 routed to | Effect |
|------------------|-----------------|--------|
| **Host** (right) | Internal GL852G hub | USB-A, left USB-C, HAT port, and the onboard Ethernet dongle all work; CM0 acts as a USB host. Status LED: green, on. |
| **Slave** (left) | Right-side USB-C port directly | CM0 acts as a USB **device/gadget** to whatever host is plugged into the right-side USB-C port. The hub and everything behind it (USB-A, left USB-C, HAT, Ethernet) goes offline. |

This is the switch the BadUSB tool (`tools/badusb/`) depends on: it needs the
right-side USB-C port wired directly to the dwc2 controller, which only
happens in Slave position. There is no software override — the role is
selected entirely by this physical switch; `config.txt`'s `dtoverlay=dwc2`
(bare, dual-role) does not pick a side.

Confirmed live: binding a configfs HID gadget while in Host mode left
`/sys/class/udc/*/state` at `not attached` and never disturbed the hub. The
same bind in Slave mode, with a cable in the right-side USB-C port, produced
`state: configured` and a real enumeration on the far end (`dmesg`: `new
device is high-speed`, `new address N`; confirmed in Windows Device Manager
as a new HID keyboard).
```

- [ ] **Step 5: Verify no lint/test regressions from the doc/packaging changes**

Run: `FLINT_MOCK_HAL=1 .venv/bin/pytest tests/ -v`
Expected: PASS, same count as before this task (docs/packaging changes touch no Python)

- [ ] **Step 6: Commit**

```bash
git add packaging/postinst docs/privilege-model.md docs/cardputer/hardware-cardputerzero.md
git commit -m "feat(packaging): bring up the BadUSB HID gadget at boot, document the USB switch"
```

---

## Final verification

- [ ] Run the complete test suite: `make test` — expect all green, no regressions in
      `tests/test_irdb.py`, `tests/test_subghz_subdb.py`, `tests/test_hal_hid.py`.
- [ ] Run `make lint` — ruff + mypy + import-linter + custom guards clean.
- [ ] Real-hardware check (per `docs/flint-cli.md`, CLI-first, per `AGENTS.md`'s
      verification order): with the switch in Slave and a cable in the right-side USB-C,
      use `flint-cli` to drive the BadUSB tool and confirm a real keystroke reaches the
      connected host — the physical topology itself was already proven in this session's
      investigation, so this step only needs to confirm the new tool code round-trips
      correctly, not re-prove the hardware.
- [ ] Open a PR; this resolves `#92`.
