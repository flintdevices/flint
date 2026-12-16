"""Download the UberGuidoZ/Flipper community BadUSB payload collection
(GPL-3.0) into the user's BadKB folder.

Thin wrapper over flint.core._community_db.fetch_tree_subdir — see
flint/core/_community_db.py and flint/core/_downloader.py for the actual
fetch/extract/replace mechanics. Same strategy as tools/rf/_subdb.py, same
source repository, different subdirectory.
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core.i18n import tr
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
    return fetch_tree_subdir(
        subdir=PAYLOADDB_SUBDIR,
        tree_url=tree_url,
        raw_base=raw_base,
        dest=dest,
        accept=_accept,
        on_progress=on_progress,
        should_stop=should_stop,
        empty_message=tr("The file listing contained no payload files."),
    )
