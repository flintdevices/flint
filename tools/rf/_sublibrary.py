"""Saved Sub-GHz signals: a browsable tree of Flipper ``.sub`` files (no drawing).

Everything lives under ``~/.flint/subghz``. New captures are saved at the top level;
sub-folders (e.g. files copied from a Flipper) are browsable. The downloaded community
collection lives in ``Community Database/`` (read-only in the UI; re-download to
update). Files are plain Flipper ``.sub``, so they can be copied to and from a Flipper
or Momentum.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from flint.core.i18n import tr
from tools.rf._subfile import SubFile, save

USER_ROOT = Path.home() / ".flint" / "subghz"
DB_DIRNAME = "Community Database"
_LEGACY_DB_DIRNAME = "UberGuidoZ"  # pre-rename name; migrated on first load
MAX_NAME = 32
_SAFE = re.compile(r"[^A-Za-z0-9 ._()+-]")


def clean_name(name: str) -> str:
    return " ".join(_SAFE.sub("", name).split())[:MAX_NAME]


def suggest_name(sub: SubFile, when: float | None = None) -> str:
    stamp = time.strftime("%m%d-%H%M", time.localtime(when))
    proto = "RAW" if sub.is_raw else sub.protocol.split(" ")[0]
    return clean_name(f"{proto}_{sub.freq_mhz:.2f}_{stamp}")


class SubLibrary:
    def __init__(self, user_root: Path | None = None) -> None:
        self.user_root = USER_ROOT if user_root is None else user_root
        self.user_root.mkdir(parents=True, exist_ok=True)
        self._migrate_legacy_db_dir()

    def _migrate_legacy_db_dir(self) -> None:
        legacy = self.user_root / _LEGACY_DB_DIRNAME
        current = self.user_root / DB_DIRNAME
        if legacy.is_dir() and not current.exists():
            legacy.rename(current)

    def _inside(self, path: Path) -> bool:
        return self.user_root.resolve() in path.resolve().parents

    @property
    def db_dir(self) -> Path:
        return self.user_root / DB_DIRNAME

    def has_database(self) -> bool:
        return self.db_dir.is_dir() and any(self.db_dir.iterdir())

    def is_user_file(self, path: Path) -> bool:
        """True for signals the user may edit: not part of the downloaded database."""
        resolved = path.resolve()
        return self._inside(path) and self.db_dir.resolve() not in resolved.parents

    def listing(self, rel: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
        """(folders, .sub files) at ``rel``, case-insensitively sorted."""
        d = self.user_root.joinpath(*rel)
        if not d.is_dir() or (rel and not self._inside(d / "x")):
            return [], []
        folders = [p.name for p in d.iterdir() if p.is_dir() and not p.name.startswith(".")]
        files = [p.name for p in d.iterdir()
                 if p.is_file() and p.suffix.lower() == ".sub" and not p.name.startswith(".")]
        return sorted(folders, key=str.lower), sorted(files, key=str.lower)

    def resolve(self, rel: tuple[str, ...], filename: str) -> Path | None:
        p = self.user_root.joinpath(*rel, filename)
        if p.is_file() and self._inside(p):
            return p
        return None

    def path_for(self, name: str) -> Path:
        clean = clean_name(name)
        if not clean:
            raise ValueError(tr("name must not be empty"))
        return self.user_root / f"{clean}.sub"

    def save(self, sub: SubFile, name: str, *, overwrite: bool = False) -> Path:
        path = self.path_for(name)
        if path.exists() and not overwrite:
            raise FileExistsError(path.name)
        save(path, sub)
        return path

    def rename(self, path: Path, name: str) -> Path:
        if not self.is_user_file(path):
            raise PermissionError(tr("downloaded files can't be renamed"))
        clean = clean_name(name)
        if not clean:
            raise ValueError(tr("name must not be empty"))
        new = path.with_name(f"{clean}.sub")
        if new == path:
            return path
        if new.exists():
            raise FileExistsError(new.name)
        path.rename(new)
        return new

    def delete(self, path: Path) -> None:
        if self.is_user_file(path):
            path.unlink(missing_ok=True)
