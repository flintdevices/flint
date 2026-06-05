"""Sym-layer and Fn-layer evdev keycode translation for the tca8418c keyboard.

The tca8418 driver emits keycodes from keymap1 (Sym active) or keymap2 (Fn
active) directly via EV_KEY events. These tables map those Linux keycodes to
the characters or navigation token strings that flint uses internally.

Sources:
  ~/git/cardputer-official/m5stack-linux-dtoverlays/modules/tca8418-1.0/tca8418_m5stack.dts
  ~/git/cardputer-zero-os/files/usr/share/X11/xkb/symbols/cardputerzero
"""
from __future__ import annotations

# Sym-layer: Linux keycode (from keymap1) → printable character string
# Row 0 (digit row): F13–F22 (183–192)
# Row 1 (QWERTY row): F23–F24 (193–194), 195–202
# Row 2 (home row): 209–213, 231–233
# Row 3 (bottom row): 214–217
SYM_LAYER: dict[int, str] = {
    # Digit row (1–0 with Sym)
    183: "!",   # KEY_F13  — 1
    184: "@",   # KEY_F14  — 2
    185: "#",   # KEY_F15  — 3
    186: "$",   # KEY_F16  — 4
    187: "%",   # KEY_F17  — 5
    188: "^",   # KEY_F18  — 6
    189: "&",   # KEY_F19  — 7
    190: "*",   # KEY_F20  — 8
    191: "(",   # KEY_F21  — 9
    192: ")",   # KEY_F22  — 0

    # QWERTY row with Sym
    193: "~",   # KEY_F23  — Q
    194: "`",   # KEY_F24  — W
    195: "+",   # KEY_PLAYCD   — E
    196: "-",   # KEY_PAUSECD  — R
    197: "/",   # KEY_PROG3    — T
    198: "\\",  # KEY_PROG4    — Y
    199: "{",   # KEY_DASHBOARD — U
    200: "}",   # KEY_SUSPEND  — I
    201: "[",   # KEY_CLOSE    — O
    202: "]",   # KEY_PLAY     — P

    # Home row with Sym
    231: ",",   # KEY_SEND         — A
    232: ".",   # KEY_REPLY        — S
    233: "|",   # KEY_FORWARDMAIL  — D
    209: "=",   # KEY_BASSBOOST    — G
    210: ":",   # KEY_PRINT        — H
    211: ";",   # KEY_HP           — J
    212: "_",   # KEY_CAMERA       — K
    213: "?",   # KEY_SOUND        — L

    # Bottom row with Sym
    214: "<",   # KEY_QUESTION — Z
    215: ">",   # KEY_EMAIL    — X
    216: "'",   # KEY_CHAT     — C
    217: '"',   # KEY_SEARCH   — V
}

# Fn-layer: Linux keycode (from keymap2) → flint navigation token or name
# F-key row (1–0 with Fn): KEY_F1–KEY_F10 (59–68)
# Navigation: LEFT/DOWN/RIGHT mapped to Z/X/C with Fn
FN_LAYER: dict[int, str] = {
    # Function keys
    59: "F1",    # KEY_F1  — 1
    60: "F2",    # KEY_F2  — 2
    61: "F3",    # KEY_F3  — 3
    62: "F4",    # KEY_F4  — 4
    63: "F5",    # KEY_F5  — 5
    64: "F6",    # KEY_F6  — 6
    65: "F7",    # KEY_F7  — 7
    66: "F8",    # KEY_F8  — 8
    87: "F11",   # KEY_F11 — O
    88: "F12",   # KEY_F12 — P
    111: "DELETE",  # KEY_DELETE — Backspace

    # Navigation (Fn + ZXCV row)
    105: "LEFT",    # KEY_LEFT  — Z
    108: "DOWN",    # KEY_DOWN  — X
    106: "RIGHT",   # KEY_RIGHT — C

    # Page navigation
    104: "PAGEUP",    # KEY_PAGEUP   — K
    109: "PAGEDOWN",  # KEY_PAGEDOWN — L
    102: "HOME",      # KEY_HOME     — N
    110: "INSERT",    # KEY_INSERT   — M

    # Up arrow (Fn + F key in keymap2)
    103: "UP",   # KEY_UP — F
}


def evdev_to_char(keycode: int) -> str | None:
    """Return the Sym-layer character for *keycode*, or None if not in table."""
    return SYM_LAYER.get(keycode)
