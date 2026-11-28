"""Saved IR remotes: a browsable tree of Flipper ``.ir`` files (no drawing).

Two roots are merged into one virtual tree: the user's folder (where learned
remotes are written, ``~/.flint/ir``) and the system folder installed by the
optional ``flint-ir-db`` package (``/usr/share/flint/ir``, e.g. Flipper-IRDB).
Files are plain Flipper ``.ir`` so they can be copied to/from a Flipper.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path

from tools.ir._parser import raw_entry, read_entries, write_entries

USER_ROOT = Path.home() / ".flint" / "ir"
SYSTEM_ROOT = Path("/usr/share/flint/ir")
MAX_NAME = 24
_SAFE = re.compile(r"[^A-Za-z0-9 ._()+-]")


def clean_name(name: str) -> str:
    return " ".join(_SAFE.sub("", name).split())[:MAX_NAME]


def timings_of(data: bytes) -> list[int]:
    """Alternating mark/space durations (µs) from a uint16-BE capture."""
    n = len(data) // 2
    return [v for v in struct.unpack(f">{n}H", data[: n * 2]) if v] if n else []


class Library:
    def __init__(self, user_root: Path | None = None, system_root: Path | None = None) -> None:
        self.user_root = USER_ROOT if user_root is None else user_root
        self.system_root = SYSTEM_ROOT if system_root is None else system_root

    def _roots(self) -> list[Path]:
        return [r for r in (self.user_root, self.system_root) if r.is_dir()]

    def has_database(self) -> bool:
        return self.system_root.is_dir() and any(self.system_root.iterdir())

    # --- browsing ----------------------------------------------------------

    def listing(self, rel: tuple[str, ...] = ()) -> tuple[list[str], list[str]]:
        """(folders, files) at ``rel``, merged across roots, case-insensitively sorted."""
        folders: set[str] = set()
        files: set[str] = set()
        for root in self._roots():
            d = root.joinpath(*rel)
            if not d.is_dir():
                continue
            for p in d.iterdir():
                if p.name.startswith("."):
                    continue
                if p.is_dir():
                    folders.add(p.name)
                elif p.suffix.lower() == ".ir":
                    files.add(p.name)
        key = str.lower
        return sorted(folders, key=key), sorted(files, key=key)

    def resolve(self, rel: tuple[str, ...], filename: str) -> Path | None:
        for root in self._roots():
            p = root.joinpath(*rel, filename)
            if p.is_file() and root.resolve() in p.resolve().parents:
                return p
        return None

    def is_user_file(self, path: Path) -> bool:
        return self.user_root.resolve() in path.resolve().parents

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
            raise ValueError("remote name must not be empty")
        return self.user_root / f"{name}.ir"

    def save_button(
        self, remote: str, button: str, freq: int, data: bytes, duty: float | None = None
    ) -> Path:
        """Add (or replace by name) a learned button in the remote's ``.ir`` file."""
        button = clean_name(button)
        if not button:
            raise ValueError("button name must not be empty")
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
