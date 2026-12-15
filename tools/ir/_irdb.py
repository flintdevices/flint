"""Download the Flipper-IRDB community database (CC0) into the user's IR folder.

Network + extraction only, no drawing. The tarball is pinned to one commit so
the result is reproducible; bump ``IRDB_REF`` to update. Only ``*.ir`` regular
files are extracted — links, devices and anything outside the target folder are
ignored — and the new tree replaces the old one atomically.

Thin wrapper over the shared community-db engine (flint/core/_community_db.py).
"""
from __future__ import annotations

from collections.abc import Callable
from pathlib import Path, PurePosixPath

from flint.core.i18n import tr
from flint.core._community_db import fetch_tarball
from flint.core._downloader import Cancelled, DownloadError

__all__ = ["Cancelled", "DownloadError", "download_database", "IRDB_REF", "IRDB_URL"]

IRDB_REF = "d126fb1b6f1e114c52b4a8c19839ea65e3a9c24d"   # logickworkshop/Flipper-IRDB, 2026-04-11
IRDB_URL = f"https://codeload.github.com/logickworkshop/Flipper-IRDB/tar.gz/{IRDB_REF}"
MAX_ARCHIVE_BYTES = 120 * 1024 * 1024
MAX_UNPACKED_BYTES = 400 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024


def _accept_ir(rel: PurePosixPath) -> PurePosixPath | None:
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
    return fetch_tarball(
        url=url,
        dest=dest,
        accept=_accept_ir,
        on_progress=on_progress,
        should_stop=should_stop,
        empty_message=tr("The archive contained no .ir files."),
        max_archive_bytes=MAX_ARCHIVE_BYTES,
        max_unpacked_bytes=MAX_UNPACKED_BYTES,
        max_file_bytes=MAX_FILE_BYTES,
    )
