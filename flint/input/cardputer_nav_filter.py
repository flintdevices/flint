"""Input filter that remaps f/x/z/c to UP/DOWN/LEFT/RIGHT on Cardputer Zero.

On the Cardputer Zero keyboard these four keys double as navigation keys
(labelled with a Fn arrow glyph) but the driver emits them as plain printable
chars when Fn is not held. This filter intercepts them at the input boundary
and promotes them to navigation tokens whenever the UI is not actively editing
text, so that menus and screens can be navigated without holding Fn.

The filter is hardware-specific and is only instantiated when
FLINT_TARGET == "cardputer" in main.py.
"""
from __future__ import annotations

from typing import Callable

from flint.input.base import Input

_NAV_MAP = {"f": "UP", "x": "DOWN", "z": "LEFT", "c": "RIGHT"}


class CardputerNavFilter(Input):
    """Wraps any Input and remaps nav chars to direction tokens when not editing."""

    def __init__(self, source: Input, is_text_editing: Callable[[], bool]) -> None:
        self._source = source
        self._is_text_editing = is_text_editing

    def get_key(self) -> str | None:
        key = self._source.get_key()
        if key is None:
            return None
        if key in _NAV_MAP and not self._is_text_editing():
            return _NAV_MAP[key]
        return key
