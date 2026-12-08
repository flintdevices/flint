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
    empty_message: str = "The archive contained no matching files.",
    max_archive_bytes: int = _DEFAULT_MAX_ARCHIVE_BYTES,
    max_unpacked_bytes: int = _DEFAULT_MAX_UNPACKED_BYTES,
    max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES,
) -> int:
    """Download the whole repo at ``url`` as a tarball and extract only the
    members ``accept`` keeps. ``accept`` receives each member's path with its
    top-level folder already stripped off. ``empty_message`` lets each caller
    phrase the "nothing matched" error in its own terms (e.g. "no .ir
    files")."""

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
            raise DownloadError(empty_message)
        check_stop(should_stop)
        return count

    return replace_dir_atomically(dest, populate)


def fetch_tree_subdir(
    *, subdir: str, tree_url: str, raw_base: str, dest: Path,
    accept: Callable[[PurePosixPath], "PurePosixPath | None"],
    on_progress: Callable[[str, int, int | None], None],
    should_stop: Callable[[], bool],
    empty_message: str = "The file listing contained no matching files.",
    list_stage: str = "list",
    max_tree_bytes: int = _DEFAULT_MAX_TREE_BYTES,
    max_unpacked_bytes: int = _DEFAULT_MAX_UNPACKED_BYTES,
    max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES,
    workers: int = _DEFAULT_WORKERS,
) -> int:
    """List ``subdir`` via the Git Trees API (``tree_url``) and fetch each
    matching file from ``raw_base/subdir/<path>``. ``accept`` receives each
    entry's path relative to ``subdir`` and returns the path to extract to,
    or None to skip it. ``empty_message`` lets each caller phrase the
    "nothing matched" error in its own terms (e.g. "no .sub files")."""
    prefix = f"{subdir}/"

    def safe_relative(path: str) -> "PurePosixPath | None":
        if not path.startswith(prefix):
            return None
        parts = PurePosixPath(path[len(prefix):]).parts
        if not parts or any(p in ("", ".", "..") or p.startswith(".") for p in parts):
            return None
        return accept(PurePosixPath(*parts))

    def list_entries() -> list[PurePosixPath]:
        on_progress(list_stage, 0, None)
        try:
            raw = fetch_bytes(tree_url, max_tree_bytes)
        except DownloadError as exc:
            raise DownloadError(f"Could not list files: {exc}") from exc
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
            raise DownloadError(empty_message)
        on_progress(list_stage, len(entries), len(entries))

        def url_for(rel: PurePosixPath) -> str:
            rel_url = "/".join(urllib.parse.quote(p) for p in rel.parts)
            return f"{raw_base}/{subdir}/{rel_url}"

        count = fetch_many_to_dir(entries, staging, url_for, max_file_bytes,
                                  max_unpacked_bytes, workers, on_progress, should_stop)
        if count == 0:
            raise DownloadError("Could not download any matching files.")
        return count

    return replace_dir_atomically(dest, populate)
