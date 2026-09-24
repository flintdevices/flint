import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.input.keycodes import evdev_to_char, SYM_LAYER, FN_LAYER
from flint.input.evdev_input import _EVDEV_KEY_MAP


# ---------------------------------------------------------------------------
# SYM_LAYER: Linux keycode → printable character
# Source: tca8418 linux,keymap1 + cardputerzero XKB symbols
# ---------------------------------------------------------------------------

def test_sym_layer_digit_row_maps_to_symbols():
    # 1-key (row=0x04 col=0x04) → Sym → KEY_F13 (0xb7=183) → '!'
    assert evdev_to_char(183) == "!"
    # 2-key (row=0x00 col=0x00) → KEY_F14 (0xb8=184) → '@'
    assert evdev_to_char(184) == "@"
    # 3 → KEY_F15 (185) → '#'
    assert evdev_to_char(185) == "#"
    # 4 → KEY_F16 (186) → '$'
    assert evdev_to_char(186) == "$"
    # 5 → KEY_F17 (187) → '%'
    assert evdev_to_char(187) == "%"
    # 6 → KEY_F18 (188) → '^'
    assert evdev_to_char(188) == "^"
    # 7 → KEY_F19 (189) → '&'
    assert evdev_to_char(189) == "&"
    # 8 → KEY_F20 (190) → '*'
    assert evdev_to_char(190) == "*"
    # 9 → KEY_F21 (191) → '('
    assert evdev_to_char(191) == "("
    # 0 → KEY_F22 (192) → ')'
    assert evdev_to_char(192) == ")"


def test_sym_layer_qwerty_row_maps_to_symbols():
    # Q-key Sym → KEY_F23 (193) → '~'
    assert evdev_to_char(193) == "~"
    # W-key Sym → KEY_F24 (194) → '`'
    assert evdev_to_char(194) == "`"
    # E-key Sym → KEY_PLAYCD (195) → '+'
    assert evdev_to_char(195) == "+"
    # R-key Sym → KEY_PAUSECD (196) → '-'
    assert evdev_to_char(196) == "-"
    # T-key Sym → KEY_PROG3 (197) → '/'
    assert evdev_to_char(197) == "/"
    # Y-key Sym → KEY_PROG4 (198) → '\\'
    assert evdev_to_char(198) == "\\"
    # U-key Sym → KEY_DASHBOARD (199) → '{'
    assert evdev_to_char(199) == "{"
    # I-key Sym → KEY_SUSPEND (200) → '}'
    assert evdev_to_char(200) == "}"
    # O-key Sym → KEY_CLOSE (201) → '['
    assert evdev_to_char(201) == "["
    # P-key Sym → KEY_PLAY (202) → ']'
    assert evdev_to_char(202) == "]"


def test_sym_layer_home_row_maps_to_symbols():
    # A-key Sym → KEY_SEND (231) → ','
    assert evdev_to_char(231) == ","
    # S-key Sym → KEY_REPLY (232) → '.'
    assert evdev_to_char(232) == "."
    # D-key Sym → KEY_FORWARDMAIL (233) → '|'
    assert evdev_to_char(233) == "|"
    # G-key Sym → KEY_BASSBOOST (209) → '='
    assert evdev_to_char(209) == "="
    # H-key Sym → KEY_PRINT (210) → ':'
    assert evdev_to_char(210) == ":"
    # J-key Sym → KEY_HP (211) → ';'
    assert evdev_to_char(211) == ";"
    # K-key Sym → KEY_CAMERA (212) → '_'
    assert evdev_to_char(212) == "_"
    # L-key Sym → KEY_SOUND (213) → '?'
    assert evdev_to_char(213) == "?"


def test_sym_layer_bottom_row_maps_to_symbols():
    # Z-key Sym → KEY_QUESTION (214) → '<'
    assert evdev_to_char(214) == "<"
    # X-key Sym → KEY_EMAIL (215) → '>'
    assert evdev_to_char(215) == ">"
    # C-key Sym → KEY_CHAT (216) → "'"
    assert evdev_to_char(216) == "'"
    # V-key Sym → KEY_SEARCH (217) → '"'
    assert evdev_to_char(217) == '"'


def test_fn_layer_digit_row_maps_to_function_keys():
    # 1-key Fn → KEY_F1 (59)
    assert FN_LAYER[59] == "F1"
    # Backspace Fn → KEY_DELETE (111)
    assert FN_LAYER[111] == "DELETE"


def test_fn_layer_navigation_keys():
    # Z-key Fn → KEY_LEFT (105)
    assert FN_LAYER[105] == "LEFT"
    # X-key Fn → KEY_DOWN (108)
    assert FN_LAYER[108] == "DOWN"
    # C-key Fn → KEY_RIGHT (106)
    assert FN_LAYER[106] == "RIGHT"


def test_fn_layer_page_navigation_keys():
    # Per the official CardputerZero key spec (cardputer.cc/#/documents/cp0-keys):
    # fn+L=PageUp, fn+M=PageDown, fn+N=End
    assert FN_LAYER[104] == "PAGEUP"
    assert FN_LAYER[109] == "PAGEDOWN"
    assert FN_LAYER[107] == "END"


def test_evdev_to_char_returns_none_for_unknown_code():
    assert evdev_to_char(999) is None


def test_sym_layer_dict_exported():
    assert isinstance(SYM_LAYER, dict)
    assert len(SYM_LAYER) >= 20


def test_fn_layer_dict_exported():
    assert isinstance(FN_LAYER, dict)
    assert len(FN_LAYER) >= 10


# ---------------------------------------------------------------------------
# _EVDEV_KEY_MAP: normal-layer keycodes from DTS cardputerzero-overlay.dts
# Row 3: HOME (0x66=102) and INSERT (0x6e=110) are direct keycodes
# Modifier keys: LSHIFT (42), LCTRL (29), LALT (56), CAPSLOCK (58)
# ---------------------------------------------------------------------------

def test_evdev_key_map_has_home_and_insert():
    assert _EVDEV_KEY_MAP[102] == "HOME"
    assert _EVDEV_KEY_MAP[110] == "INSERT"


def test_evdev_key_map_has_modifier_keys():
    assert _EVDEV_KEY_MAP[42] == "LSHIFT"
    assert _EVDEV_KEY_MAP[29] == "LCTRL"
    assert _EVDEV_KEY_MAP[56] == "LALT"


def test_evdev_key_map_has_capslock():
    assert _EVDEV_KEY_MAP[58] == "CAPSLOCK"
