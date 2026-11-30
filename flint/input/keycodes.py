"""Sym-layer and Fn-layer evdev keycode translation for the tca8418c keyboard.

The tca8418 driver emits keycodes from keymap1 (Sym active) or keymap2 (Fn
active) directly via EV_KEY events. These tables map those Linux keycodes to
the characters or navigation token strings that flint uses internally.

Sources (m5stack-linux-dtoverlays, origin/main; keymap1/keymap2 verified
against the live device tree of a CardputerZero on 2026-11-29):
  modules/CardputerZero/cardputerzero-v5-overlay.dts
  modules/tca8418-1.0/tca8418_keypad_m5stack_keymap.map

The Sym layer reuses existing Linux keycodes as carriers; the keycode name
(e.g. KEY_NUMLOCK) is unrelated to the character it stands for.
"""
from __future__ import annotations

# Sym-layer: Linux keycode (from keymap1) → printable character string
SYM_LAYER: dict[int, str] = {
    # Digit row (1–0 with Sym)
    26: "!",    # KEY_LEFTBRACE   — 1
    27: "@",    # KEY_RIGHTBRACE  — 2
    39: "#",    # KEY_SEMICOLON   — 3
    40: "$",    # KEY_APOSTROPHE  — 4
    41: "%",    # KEY_GRAVE       — 5
    43: "^",    # KEY_BACKSLASH   — 6
    51: "&",    # KEY_COMMA       — 7
    52: "*",    # KEY_DOT         — 8
    53: "(",    # KEY_SLASH       — 9
    94: ")",    # KEY_MUHENKAN    — 0

    # QWERTY row with Sym
    55: "~",    # KEY_KPASTERISK  — Q
    69: "`",    # KEY_NUMLOCK     — W
    70: "_",    # KEY_SCROLLLOCK  — E
    71: "-",    # KEY_KP7         — R
    72: "+",    # KEY_KP8         — T
    73: "=",    # KEY_KP9         — Y
    74: "[",    # KEY_KPMINUS     — U
    75: "]",    # KEY_KP4         — I
    76: "{",    # KEY_KP5         — O
    77: "}",    # KEY_KP6         — P

    # Home row with Sym (F is disabled on this layer)
    79: ";",    # KEY_KP1         — A
    80: ":",    # KEY_KP2         — S
    81: "'",    # KEY_KP3         — D
    82: '"',    # KEY_KP0         — G
    83: "<",    # KEY_KPDOT       — H
    85: ">",    # KEY_ZENKAKUHANKAKU — J
    86: "\\",   # KEY_102ND       — K
    89: "|",    # KEY_RO          — L

    # Bottom row with Sym (Z/X/C are disabled on this layer)
    90: ",",    # KEY_KATAKANA    — V
    91: ".",    # KEY_HIRAGANA    — B
    92: "/",    # KEY_HENKAN      — N
    93: "?",    # KEY_KATAKANAHIRAGANA — M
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
    # Physical-key comments corrected 2026-09-24 against the official
    # CardputerZero key specification (https://cardputer.cc/#/documents/cp0-keys):
    # fn+K=Home, fn+L=PageUp, fn+M=PageDown, fn+B=Insert, fn+N=End. Only the
    # comments changed here — the keycode/value pairs were already correct
    # per Linux's own keycode numbering. NEEDS ON-DEVICE VERIFICATION: this
    # supersedes an earlier reverse-engineering of the same table that
    # attributed these codes to different physical keys; nobody has
    # cross-checked which source matches the shipped firmware.
    104: "PAGEUP",    # KEY_PAGEUP   — L
    109: "PAGEDOWN",  # KEY_PAGEDOWN — M
    102: "HOME",      # KEY_HOME     — K (also a direct row-3 keycode per
                       # tests/test_input_keycodes.py — _EVDEV_KEY_MAP is
                       # checked first in _resolve(), so this entry is
                       # currently unreachable)
    110: "INSERT",    # KEY_INSERT   — B (same shadowing as HOME above)
    107: "END",       # KEY_END      — N (was missing from this table)

    # Up arrow (Fn + F key in keymap2)
    103: "UP",   # KEY_UP — F
}


def evdev_to_char(keycode: int) -> str | None:
    """Return the Sym-layer character for *keycode*, or None if not in table."""
    return SYM_LAYER.get(keycode)
