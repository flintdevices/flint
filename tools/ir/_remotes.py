"""Saved IR remotes: pure data layer over the HAL key/value storage (no drawing).

A remote is a named list of learned buttons. Stored as one JSON document so a
half-written remote can never be seen: the whole value is replaced at once.
"""
from __future__ import annotations

import json
from typing import Any

TOOL_ID = "ir_remote"
_KEY = "remotes"
MAX_NAME = 24


def clean_name(name: str) -> str:
    return " ".join(name.split())[:MAX_NAME]


class RemoteStore:
    def __init__(self, hal: Any, ctx: Any = None) -> None:
        self._hal = hal
        self._ctx = ctx

    # --- persistence -------------------------------------------------------

    def load(self) -> dict[str, list[dict]]:
        try:
            raw = self._hal.storage_get(self._ctx, TOOL_ID, _KEY)
            data = json.loads(raw) if raw else {}
        except (ValueError, OSError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {
            str(name): [b for b in buttons if _valid_button(b)]
            for name, buttons in data.items()
            if isinstance(buttons, list)
        }

    def _save(self, remotes: dict[str, list[dict]]) -> None:
        self._hal.storage_set(self._ctx, TOOL_ID, _KEY, json.dumps(remotes))

    # --- queries -----------------------------------------------------------

    def remote_names(self) -> list[str]:
        return sorted(self.load(), key=str.lower)

    def buttons(self, remote: str) -> list[dict]:
        return self.load().get(remote, [])

    # --- mutations ---------------------------------------------------------

    def add_button(
        self, remote: str, name: str, freq: int, data: bytes, duty: float | None = None
    ) -> dict:
        """Append (or replace, if the name exists) a button; returns the stored dict."""
        remote, name = clean_name(remote), clean_name(name)
        if not remote or not name:
            raise ValueError("remote and button names must not be empty")
        remotes = self.load()
        button = {"name": name, "freq": int(freq), "duty": duty, "data": data.hex()}
        buttons = remotes.setdefault(remote, [])
        for i, b in enumerate(buttons):
            if b["name"].lower() == name.lower():
                buttons[i] = button
                break
        else:
            buttons.append(button)
        self._save(remotes)
        return button

    def delete_button(self, remote: str, name: str) -> None:
        remotes = self.load()
        remotes[remote] = [b for b in remotes.get(remote, []) if b["name"] != name]
        if not remotes[remote]:
            del remotes[remote]
        self._save(remotes)

    def delete_remote(self, remote: str) -> None:
        remotes = self.load()
        if remotes.pop(remote, None) is not None:
            self._save(remotes)


def button_data(button: dict) -> bytes:
    return bytes.fromhex(button["data"])


def _valid_button(b: Any) -> bool:
    if not isinstance(b, dict):
        return False
    try:
        bytes.fromhex(b["data"])
        int(b["freq"])
    except (KeyError, ValueError, TypeError):
        return False
    return bool(b.get("name")) and bool(b["data"])
