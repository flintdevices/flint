"""MIFARE Classic key dictionaries (issue #224): a bundled system list
(tools/nfc/assets/mifare_classic_system_keys.txt, from proxmark3's
mfc_default_keys.dic -- the same list Flipper/Momentum ships) plus an
editable user list at ~/.flint/nfc/keys/user.txt. Pure logic: no HAL, no
drawing. Mirrors tools/ir/_library.py's separation of pure logic from the
tool/UI layer.
"""
from __future__ import annotations

import re
from pathlib import Path

_ASSETS = Path(__file__).parent / "assets"
_SYSTEM_KEYS_FILE = _ASSETS / "mifare_classic_system_keys.txt"
USER_KEYS_FILE = Path.home() / ".flint" / "nfc" / "keys" / "user.txt"
_KEY_RE = re.compile(r"^[0-9A-Fa-f]{12}$")


def _parse_keys(text: str) -> list[bytes]:
    out = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if _KEY_RE.match(line):
            out.append(bytes.fromhex(line))
    return out


def system_keys() -> list[bytes]:
    return _parse_keys(_SYSTEM_KEYS_FILE.read_text())


def user_keys(path: "Path | None" = None) -> list[bytes]:
    file = path if path is not None else USER_KEYS_FILE
    if not file.is_file():
        return []
    return _parse_keys(file.read_text())


def add_user_key(key: bytes, path: "Path | None" = None) -> None:
    if len(key) != 6:
        raise ValueError("key must be exactly 6 bytes")
    file = path if path is not None else USER_KEYS_FILE
    existing = user_keys(file)
    if key in existing:
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a") as f:
        f.write(key.hex().upper() + "\n")


def all_keys(user_path: "Path | None" = None) -> list[bytes]:
    """User keys first -- a key the user added for their own card should
    be tried before the 2000+ system defaults -- then system keys,
    de-duplicated."""
    seen: list[bytes] = []
    for key in user_keys(user_path) + system_keys():
        if key not in seen:
            seen.append(key)
    return seen
