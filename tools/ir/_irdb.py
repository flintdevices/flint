"""Download the Flipper-IRDB community database (CC0) into the user's IR folder.

Network + extraction only, no drawing. The tarball is pinned to one commit so
the result is reproducible; bump ``IRDB_REF`` to update. Only ``*.ir`` regular
files are extracted — links, devices and anything outside the target folder are
ignored — and the new tree replaces the old one atomically.
"""
from __future__ import annotations

import shutil
import tarfile
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path, PurePosixPath

IRDB_REF = "d126fb1b6f1e114c52b4a8c19839ea65e3a9c24d"   # logickworkshop/Flipper-IRDB, 2026-04-11
IRDB_URL = f"https://codeload.github.com/logickworkshop/Flipper-IRDB/tar.gz/{IRDB_REF}"
MAX_ARCHIVE_BYTES = 120 * 1024 * 1024
MAX_UNPACKED_BYTES = 400 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
_CHUNK = 64 * 1024


class DownloadError(Exception):
    """Failure with a message fit for the user."""


class Cancelled(Exception):
    pass


def _check(should_stop: Callable[[], bool]) -> None:
    if should_stop():
        raise Cancelled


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
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".irdb-") as tmp:
        archive = Path(tmp) / "irdb.tar.gz"
        _fetch(url, archive, on_progress, should_stop)
        staging = Path(tmp) / "tree"
        count = _unpack(archive, staging, on_progress, should_stop)
        if count == 0:
            raise DownloadError("The archive contained no .ir files.")
        _check(should_stop)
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


def _fetch(url: str, out: Path, on_progress, should_stop) -> None:
    try:
        with urllib.request.urlopen(url, timeout=20) as resp, out.open("wb") as fh:  # noqa: S310
            length = resp.headers.get("Content-Length")
            total = int(length) if length and length.isdigit() else None
            if total is not None and total > MAX_ARCHIVE_BYTES:
                raise DownloadError("The download is larger than expected; aborting.")
            done = 0
            on_progress("download", 0, total)
            while chunk := resp.read(_CHUNK):
                _check(should_stop)
                done += len(chunk)
                if done > MAX_ARCHIVE_BYTES:
                    raise DownloadError("The download is larger than expected; aborting.")
                fh.write(chunk)
                on_progress("download", done, total)
    except DownloadError:
        raise
    except OSError as exc:      # URLError, timeouts and disk errors are all OSError
        raise DownloadError(f"Could not download: {getattr(exc, 'reason', None) or exc}") from exc


def _safe_relative(name: str) -> PurePosixPath | None:
    """Member path without its top-level folder, or None if unsafe / not wanted."""
    parts = PurePosixPath(name).parts[1:]
    if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
        return None
    rel = PurePosixPath(*parts)
    return rel if rel.suffix.lower() == ".ir" else None


def _unpack(archive: Path, staging: Path, on_progress, should_stop) -> int:
    count = unpacked = 0
    on_progress("unpack", 0, None)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                _check(should_stop)
                rel = _safe_relative(member.name)
                if rel is None or not member.isreg() or member.size > MAX_FILE_BYTES:
                    continue
                unpacked += member.size
                if unpacked > MAX_UNPACKED_BYTES:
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
                    on_progress("unpack", count, None)
    except (tarfile.TarError, EOFError, OSError) as exc:
        raise DownloadError(f"The archive is damaged: {exc}") from exc
    on_progress("unpack", count, None)
    return count
