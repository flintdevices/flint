"""Saved IR remotes: a browsable tree of Flipper ``.ir`` files (no drawing).

Everything lives under ``~/.flint/ir``: learned remotes at the top level and the
downloaded Flipper-IRDB in ``Community Database/`` (read-only in the UI; re-download
to update). Files are plain Flipper ``.ir`` so they can be copied to/from a Flipper.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

from flint.core.i18n import N_
from tools.ir._parser import raw_entry, read_entries, write_entries

USER_ROOT = Path.home() / ".flint" / "ir"
DB_DIRNAME = "Community Database"
_LEGACY_DB_DIRNAME = "IRDB"  # pre-rename name; migrated on first load
MAX_NAME = 24
_SAFE = re.compile(r"[^A-Za-z0-9 ._()+-]")


def clean_name(name: str) -> str:
    return " ".join(_SAFE.sub("", name).split())[:MAX_NAME]


def timings_of(data: bytes) -> list[int]:
    """Alternating mark/space durations (µs) from a uint16-BE capture."""
    n = len(data) // 2
    return [v for v in struct.unpack(f">{n}H", data[: n * 2]) if v] if n else []


class Library:
    def __init__(self, user_root: Path | None = None) -> None:
        self.user_root = USER_ROOT if user_root is None else user_root
        self.user_root.mkdir(parents=True, exist_ok=True)
        self._migrate_legacy_db_dir()

    def _migrate_legacy_db_dir(self) -> None:
        legacy = self.user_root / _LEGACY_DB_DIRNAME
        current = self.user_root / DB_DIRNAME
        if legacy.is_dir() and not current.exists():
            legacy.rename(current)

    @property
    def db_dir(self) -> Path:
        return self.user_root / DB_DIRNAME

    def has_database(self) -> bool:
        return self.db_dir.is_dir() and any(self.db_dir.iterdir())

    # --- browsing ----------------------------------------------------------

    def listing(self, rel: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
        """(folders, files) at ``rel``, case-insensitively sorted."""
        d = self.user_root.joinpath(*rel)
        if not d.is_dir():
            return [], []
        folders = [p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")]
        files = [
            p.name for p in d.iterdir()
            if p.is_file() and p.suffix.lower() == ".ir" and not p.name.startswith(".")
        ]
        return sorted(folders, key=str.lower), sorted(files, key=str.lower)

    def resolve(self, rel: tuple[str, ...], filename: str) -> Path | None:
        p = self.user_root.joinpath(*rel, filename)
        if p.is_file() and self.user_root.resolve() in p.resolve().parents:
            return p
        return None

    def is_user_file(self, path: Path) -> bool:
        """True for remotes the user may edit: not part of the downloaded database."""
        resolved = path.resolve()
        return self.user_root.resolve() in resolved.parents \
            and self.db_dir.resolve() not in resolved.parents

    # --- reading -----------------------------------------------------------

    @staticmethod
    def entries(path: Path) -> list[dict[str, str]]:
        try:
            return read_entries(path)
        except OSError:
            return []

    # --- writing (user root only) -----------------------------------------

    def remote_path(self, remote: str) -> Path:
        name = clean_name(remote)
        if not name:
            raise ValueError(N_("remote name must not be empty"))
        return self.user_root / f"{name}.ir"

    def save_button(
        self, remote: str, button: str, freq: int, data: bytes, duty: float | None = None
    ) -> Path:
        """Add (or replace by name) a learned button in the remote's ``.ir`` file."""
        button = clean_name(button)
        if not button:
            raise ValueError(N_("button name must not be empty"))
        path = self.remote_path(remote)
        entries = self.entries(path) if path.exists() else []
        entry = raw_entry(button, freq, duty, timings_of(data))
        for i, e in enumerate(entries):
            if e["name"].lower() == button.lower():
                entries[i] = entry
                break
        else:
            entries.append(entry)
        write_entries(path, entries)
        return path

    def delete_button(self, path: Path, button: str) -> None:
        entries = [e for e in self.entries(path) if e["name"] != button]
        if entries:
            write_entries(path, entries)
        else:
            path.unlink(missing_ok=True)

    def delete_remote(self, path: Path) -> None:
        if self.is_user_file(path):
            path.unlink(missing_ok=True)
