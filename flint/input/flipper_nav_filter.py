"""Input filter for Flipper One's dedicated buttons.

Flipper One has no printable-key keyboard matrix (``has_keyboard=False``), so
unlike the Cardputer there is never a literal-character collision: its 4
slot buttons and menu button are dedicated hardware, always actions, never
text input. This filter has no ``is_text_editing`` gate for that reason.

No real GPIO/evdev driver for this board exists in this repo yet — that needs
real hardware access this repo does not have. This filter instead defines the
raw-token contract such a driver must emit for its 4 slot buttons and menu
button:

- ``BTN1``-``BTN4`` (the 4 buttons under the display, same physical position
  as the Cardputer's first 4 of 5 action keys) -> ``KEY1``-``KEY4``;
- ``MENU`` (the one extra button with no Cardputer equivalent) -> ``HELP``
  (same contract as the Cardputer's ``h``, ADR-0014/0022 — ``ToolScreen``
  already opens ``help_text``/``help_painter`` on ``HELP``).

The D-pad, ``OK`` and ``BACK`` are assumed to already arrive as those exact
tokens from the raw source (same convention as ``keyboard_input.py`` and
``RemoteInput``), so this filter passes them through unchanged.
"""
from __future__ import annotations

from flint.input.base import Input

_ACTION_MAP = {"BTN1": "KEY1", "BTN2": "KEY2", "BTN3": "KEY3", "BTN4": "KEY4"}
_HELP_MAP = {"MENU": "HELP"}
_SHORTCUTS = {**_ACTION_MAP, **_HELP_MAP}


class FlipperNavFilter(Input):
    """Wraps any Input and remaps Flipper One's dedicated-button raw tokens."""

    def __init__(self, source: Input) -> None:
        self._source = source

    def get_key(self) -> str | None:
        key = self._source.get_key()
        if key is None:
            return None
        return _SHORTCUTS.get(key, key)
