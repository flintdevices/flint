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
