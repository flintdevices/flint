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

Thin wrapper over the shared community-db engine (flint/core/_community_db.py).
MAX_FILE_BYTES / MAX_UNPACKED_BYTES stay plain module globals, read at call time, so
tests can monkeypatch them to exercise the size caps.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core._community_db import fetch_tree_subdir
from flint.core._downloader import Cancelled, DownloadError
from flint.core.i18n import tr

__all__ = [
    "Cancelled", "DownloadError", "download_database",
    "SUBDB_REF", "SUBDB_SUBDIR", "SUBDB_TREE_URL", "SUBDB_RAW_BASE",
]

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


def _accept_sub(rel: PurePosixPath) -> PurePosixPath | None:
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
    return fetch_tree_subdir(
        subdir=SUBDB_SUBDIR,
        tree_url=tree_url,
        raw_base=raw_base,
        dest=dest,
        accept=_accept_sub,
        on_progress=on_progress,
        should_stop=should_stop,
        empty_message=tr("The file listing contained no .sub files."),
        max_tree_bytes=MAX_TREE_BYTES,
        max_unpacked_bytes=MAX_UNPACKED_BYTES,
        max_file_bytes=MAX_FILE_BYTES,
        workers=_WORKERS,
    )
