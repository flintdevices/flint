"""Saved NFC tags: a browsable folder of Flipper .nfc files under
~/.flint/nfc. Mirrors tools/ir/_library.py. No drawing."""
from __future__ import annotations

import re
from pathlib import Path

from tools.nfc._nfcfile import NfcFile, NfcFileError, parse_path, write_path

USER_ROOT = Path.home() / ".flint" / "nfc"
MAX_NAME = 24
_SAFE = re.compile(r"[^A-Za-z0-9 ._()+-]")


def clean_name(name: str) -> str:
    return " ".join(_SAFE.sub("", name).split())[:MAX_NAME]


class Library:
    def __init__(self, user_root: "Path | None" = None) -> None:
        self.user_root = USER_ROOT if user_root is None else user_root

    def listing(self) -> list[str]:
        if not self.user_root.is_dir():
            return []
        return sorted(
            (p.name for p in self.user_root.iterdir()
             if p.is_file() and p.suffix.lower() == ".nfc" and not p.name.startswith(".")),
            key=str.lower,
        )

    def resolve(self, filename: str) -> "Path | None":
        p = self.user_root / filename
        if p.is_file() and self.user_root.resolve() in p.resolve().parents:
            return p
        return None

    def open(self, filename: str) -> NfcFile:
        path = self.resolve(filename)
        if path is None:
            raise NfcFileError(f"{filename} not found")
        return parse_path(path)

    def save(self, name: str, nfc_file: NfcFile) -> Path:
        clean = clean_name(name)
        if not clean:
            raise ValueError("name must not be empty")
        self.user_root.mkdir(parents=True, exist_ok=True)
        path = self.user_root / f"{clean}.nfc"
        write_path(path, nfc_file)
        # 0600: a .nfc file can carry Wi-Fi keys (NDEF), a PAN (flint's EMV
        # extension), or other personal data -- readable only by this user,
        # same privacy posture as the loot-JSON saves this replaces.
        path.chmod(0o600)
        return path

    def rename(self, path: Path, new_name: str) -> Path:
        clean = clean_name(new_name)
        if not clean:
            raise ValueError("name must not be empty")
        if self.user_root.resolve() not in path.resolve().parents:
            raise ValueError("cannot rename a file outside the library")
        dest = self.user_root / f"{clean}.nfc"
        path.rename(dest)
        return dest

    def delete(self, path: Path) -> None:
        if self.user_root.resolve() not in path.resolve().parents:
            raise ValueError("cannot delete a file outside the library")
        path.unlink(missing_ok=True)
