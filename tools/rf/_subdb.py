"""Download the UberGuidoZ/Flipper community Sub-GHz collection (GPL-3.0) into the
user's Sub-GHz folder.

GitHub has no API to archive a single subdirectory, and the whole repository (~2.2 GB,
mostly unrelated NFC/IR/badge content) is far too large to fetch as a tarball like
``tools/ir/_irdb.py`` does. Instead this lists every blob under ``Sub-GHz/`` with one
call to the Git Trees API, then fetches each ``*.sub`` file individually over plain
HTTPS (``raw.githubusercontent.com``), pinned to one commit so the result is
reproducible; bump ``SUBDB_REF`` to update. A small thread pool overlaps the many small
requests. A file that fails to fetch is skipped, not fatal. The new tree replaces the
old one atomically.
"""
from __future__ import annotations

import json
import tempfile
import threading
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

SUBDB_REF = "41fc08dbc4c53cf2c87dd4f2de3d3a5fe3eb016f"   # UberGuidoZ/Flipper, 2026-07-28
SUBDB_SUBDIR = "Sub-GHz"
SUBDB_TREE_URL = (
    f"https://api.github.com/repos/UberGuidoZ/Flipper/git/trees/{SUBDB_REF}?recursive=1"
)
SUBDB_RAW_BASE = f"https://raw.githubusercontent.com/UberGuidoZ/Flipper/{SUBDB_REF}"
MAX_TREE_BYTES = 20 * 1024 * 1024
MAX_UNPACKED_BYTES = 400 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
_WORKERS = 6
_PREFIX = f"{SUBDB_SUBDIR}/"


class DownloadError(Exception):
    """Failure with a message fit for the user."""


class Cancelled(Exception):
    pass


class _FetchState:
    """Shared, lock-protected progress across the fetch thread pool."""

    def __init__(self) -> None:
        self.count = 0
        self.unpacked = 0
        self.aborted = False
        self.reason: str | None = None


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
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".subdb-") as tmp:
        on_progress("list", 0, None)
        entries = _list_files(tree_url, should_stop)
        if not entries:
            raise DownloadError("The file listing contained no .sub files.")
        on_progress("list", len(entries), len(entries))
        staging = Path(tmp) / "tree"
        count = _fetch_all(raw_base, entries, staging, on_progress, should_stop)
        old = Path(tmp) / "old"
        if dest.exists():
            dest.rename(old)
        try:
            staging.rename(dest)
        except OSError:
            if old.exists():
                old.rename(dest)            # keep the previous database on failure
            raise
    return count


def _safe_relative(path: str) -> PurePosixPath | None:
    """Path relative to ``Sub-GHz/``, or None if unsafe / not a .sub file."""
    if not path.startswith(_PREFIX):
        return None
    parts = PurePosixPath(path[len(_PREFIX):]).parts
    if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    rel = PurePosixPath(*parts)
    return rel if rel.suffix.lower() == ".sub" else None


def _list_files(tree_url: str, should_stop: Callable[[], bool]) -> list[PurePosixPath]:
    try:
        with urllib.request.urlopen(tree_url, timeout=20) as resp:  # noqa: S310
            raw = resp.read(MAX_TREE_BYTES + 1)
    except OSError as exc:      # URLError, timeouts and disk errors are all OSError
        raise DownloadError(
            f"Could not list files: {getattr(exc, 'reason', None) or exc}") from exc
    if len(raw) > MAX_TREE_BYTES:
        raise DownloadError("The file listing is larger than expected; aborting.")
    if should_stop():
        raise Cancelled
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise DownloadError(f"The file listing is damaged: {exc}") from exc
    if data.get("truncated"):
        raise DownloadError("The file listing was truncated by the server; aborting.")
    out = []
    for item in data.get("tree", []):
        if item.get("type") != "blob" or item.get("mode") not in ("100644", "100755"):
            continue                                    # skip symlinks (mode 120000) etc.
        rel = _safe_relative(item.get("path", ""))
        if rel is None:
            continue
        if (item.get("size") or 0) > MAX_FILE_BYTES:
            continue
        out.append(rel)
    return out


def _fetch_bytes(url: str) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=20) as resp:  # noqa: S310
            data = resp.read(MAX_FILE_BYTES + 1)
    except OSError as exc:
        raise DownloadError(f"Could not download: {getattr(exc, 'reason', None) or exc}") from exc
    if len(data) > MAX_FILE_BYTES:
        raise DownloadError("A file is larger than expected; aborting.")
    return data


def _fetch_all(
    raw_base: str,
    entries: list[PurePosixPath],
    staging: Path,
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
) -> int:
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
        rel_url = "/".join(urllib.parse.quote(p) for p in rel.parts)
        try:
            data = _fetch_bytes(f"{raw_base}/{SUBDB_SUBDIR}/{rel_url}")
        except DownloadError:
            return                                    # best-effort: skip this one file
        with lock:
            if state.aborted:
                return
            state.unpacked += len(data)
            if state.unpacked > MAX_UNPACKED_BYTES:
                state.aborted, state.reason = True, "size"
                return
        target = staging.joinpath(*rel.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        with lock:
            state.count += 1
            count = state.count
        if count % 50 == 0:
            on_progress("download", count, total)

    with ThreadPoolExecutor(max_workers=_WORKERS) as pool:
        list(pool.map(worker, entries))

    if state.reason == "stop" or should_stop():
        raise Cancelled
    if state.reason == "size":
        raise DownloadError("The database is larger than expected; aborting.")
    if state.count == 0:
        raise DownloadError("Could not download any .sub files.")
    on_progress("download", state.count, total)
    return state.count
