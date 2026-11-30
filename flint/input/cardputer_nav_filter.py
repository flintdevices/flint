"""Input filter that turns single-key shortcuts into navigation/action tokens.

On the Cardputer Zero keyboard several keys double as shortcuts, but the
driver emits them as plain printable chars. Whenever the UI is *not* editing
text, this filter promotes them at the input boundary:

- ``f``/``x``/``z``/``c`` → ``UP``/``DOWN``/``LEFT``/``RIGHT`` (the arrow
  glyphs printed on those keys), so no Fn chord is needed to navigate;
- number keys ``4``–``8`` (directly below the display) → action slots
  ``KEY1``–``KEY5`` (ADR-0022);
- ``h`` → ``HELP`` (ADR-0022).

While a text field is being edited every key passes through untouched.

The filter wraps every input source on every target (device, emulator, web
remote) so the emulator behaves exactly like the device.
"""
from __future__ import annotations

from typing import Callable

from flint.input.base import Input

_NAV_MAP = {"f": "UP", "x": "DOWN", "z": "LEFT", "c": "RIGHT"}
_ACTION_MAP = {"4": "KEY1", "5": "KEY2", "6": "KEY3", "7": "KEY4", "8": "KEY5"}
_HELP_MAP = {"h": "HELP"}
_SHORTCUTS = {**_NAV_MAP, **_ACTION_MAP, **_HELP_MAP}


class CardputerNavFilter(Input):
    """Wraps any Input and remaps shortcut chars to tokens when not editing."""

    def __init__(self, source: Input, is_text_editing: Callable[[], bool]) -> None:
        self._source = source
        self._is_text_editing = is_text_editing

    def get_key(self) -> str | None:
        key = self._source.get_key()
        if key is None:
            return None
        if key in _SHORTCUTS and not self._is_text_editing():
            return _SHORTCUTS[key]
        return key
