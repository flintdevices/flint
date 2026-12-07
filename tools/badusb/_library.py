"""Where BadUSB payloads live on disk: the user's own files, plus a read-only
downloaded community copy. Mirrors tools/rf/_sublibrary.py's shape."""
from __future__ import annotations

from pathlib import Path


class PayloadLibrary:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or (Path.home() / ".flint" / "badusb")
        self.user_root = self.root
        self.db_dir = self.root / "Community Database"
        self.user_root.mkdir(parents=True, exist_ok=True)

    def has_database(self) -> bool:
        return self.db_dir.is_dir() and any(self.db_dir.iterdir())

    def is_user_file(self, path: Path) -> bool:
        try:
            path.relative_to(self.db_dir)
            return False
        except ValueError:
            return path.is_relative_to(self.user_root)
