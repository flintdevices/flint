import os
os.environ["FLINT_MOCK_HAL"] = "1"

from flint.input.keycodes import evdev_to_char, SYM_LAYER, FN_LAYER
from flint.input.evdev_input import _EVDEV_KEY_MAP


# ---------------------------------------------------------------------------
# SYM_LAYER: Linux keycode → printable character
# Source of truth (verified against the live device tree on 2026-11-29):
#   m5stack-linux-dtoverlays origin/main
#     modules/CardputerZero/cardputerzero-v5-overlay.dts  (linux,keymap1)
#     modules/tca8418-1.0/tca8418_keypad_m5stack_keymap.map
# ---------------------------------------------------------------------------

# physical key → (keycode emitted with Sym held, character)
_SYM_EXPECTED = {
    "1": (26, "!"), "2": (27, "@"), "3": (39, "#"), "4": (40, "$"),
    "5": (41, "%"), "6": (43, "^"), "7": (51, "&"), "8": (52, "*"),
    "9": (53, "("), "0": (94, ")"),
    "q": (55, "~"), "w": (69, "`"), "e": (70, "_"), "r": (71, "-"),
    "t": (72, "+"), "y": (73, "="), "u": (74, "["), "i": (75, "]"),
    "o": (76, "{"), "p": (77, "}"),
    "a": (79, ";"), "s": (80, ":"), "d": (81, "'"), "g": (82, '"'),
    "h": (83, "<"), "j": (85, ">"), "k": (86, "\\"), "l": (89, "|"),
    "v": (90, ","), "b": (91, "."), "n": (92, "/"), "m": (93, "?"),
}


def test_sym_layer_matches_device_keymap():
    for phys, (code, char) in _SYM_EXPECTED.items():
        assert evdev_to_char(code) == char, f"Sym+{phys} (keycode {code})"
    assert len(SYM_LAYER) == len(_SYM_EXPECTED)


def test_sym_layer_codes_resolve_through_evdev_reader():
    """Sym keycodes overlap US punctuation keycodes; the Sym meaning must win."""
    import queue
    from flint.input.evdev_input import _process_key_event

    class _Ev:
        def __init__(self, code, value):
            self.type, self.code, self.value = 1, code, value

    for phys, (code, char) in _SYM_EXPECTED.items():
        q: queue.SimpleQueue = queue.SimpleQueue()
        _process_key_event(q, {}, _Ev(code, 1), 1000.0)
        assert q.get_nowait() == char, f"Sym+{phys} (keycode {code})"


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
