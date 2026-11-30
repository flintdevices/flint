from __future__ import annotations
from pixie.screens.list_menu_screen import ListMenuItem, ListMenuScreen
from pixie.theme_provider import MockThemeProvider


def _make_screen(n_items: int = 5) -> tuple[ListMenuScreen, list[int]]:
    selected: list[int] = []
    items = [ListMenuItem(label=f"Tool {i}", icon=None) for i in range(n_items)]
    screen = ListMenuScreen(items=items, on_select=lambda i: selected.append(i), module_name="TestCat")
    return screen, selected


def test_initial_state():
    screen, _ = _make_screen()
    assert screen.module_name == "TestCat"
    assert screen.index == 0


def test_down_moves_selection():
    screen, _ = _make_screen()
    screen.on_key("DOWN")
    assert screen.index == 1


def test_up_wraps():
    screen, _ = _make_screen()
    screen.on_key("UP")
    assert screen.index == 4  # wraps from 0 to last


def test_down_wraps():
    screen, _ = _make_screen()
    for _ in range(5):
        screen.on_key("DOWN")
    assert screen.index == 0


def test_ok_calls_on_select():
    screen, selected = _make_screen()
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    screen.on_key("OK")
    assert selected == [2]


def test_back_returns_back():
    screen, _ = _make_screen()
    result = screen.on_key("BACK")
    assert result == "BACK"


def test_other_keys_return_none():
    screen, _ = _make_screen()
    assert screen.on_key("LEFT") is None


def test_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    screen, _ = _make_screen()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())  # must not raise


# --- Exit item and LONG_BACK ---

def test_long_back_returns_quit():
    screen, _ = _make_screen()
    assert screen.on_key("LONG_BACK") == "QUIT"


def test_show_exit_appends_exit_item():
    items = [ListMenuItem(label=f"Tool {i}") for i in range(3)]
    screen = ListMenuScreen(items=items, on_select=lambda i: None, module_name="Home", show_exit=True)
    assert len(screen._items) == 4
    assert screen._items[-1].label == "Exit"


def test_show_exit_false_does_not_append_exit_item():
    screen, _ = _make_screen(3)
    assert len(screen._items) == 3


def test_selecting_exit_item_returns_quit():
    items = [ListMenuItem(label=f"Tool {i}") for i in range(2)]
    screen = ListMenuScreen(items=items, on_select=lambda i: None, module_name="Home", show_exit=True)
    # navigate to last item (Exit, index 2)
    screen.on_key("DOWN")
    screen.on_key("DOWN")
    result = screen.on_key("OK")
    assert result == "QUIT"


def test_normal_items_unaffected_with_show_exit():
    selected = []
    items = [ListMenuItem(label=f"Tool {i}") for i in range(2)]
    screen = ListMenuScreen(items=items, on_select=lambda i: selected.append(i), module_name="Home", show_exit=True)
    screen.on_key("OK")   # index 0
    assert selected == [0]


def test_show_exit_does_not_mutate_caller_list():
    items = [ListMenuItem(label=f"Tool {i}") for i in range(2)]
    ListMenuScreen(items=items, on_select=lambda i: None, module_name="Home", show_exit=True)
    assert len(items) == 2


# --- Rich ListItem ---

def test_list_item_minimal_fields():
    from pixie.screens.list_menu_screen import ListItem
    item = ListItem(label="Foo")
    assert item.sublabel is None
    assert item.badge is None
    assert item.right_text is None
    assert item.icon is None


def test_list_item_full_fields():
    from pixie.screens.list_menu_screen import ListItem
    item = ListItem(label="NMAP", sublabel="Host scan", badge="4 up", right_text="2.1s", icon="")
    assert item.sublabel == "Host scan"
    assert item.badge == "4 up"
    assert item.right_text == "2.1s"


def test_render_with_rich_items_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    from pixie.screens.list_menu_screen import ListItem
    items = [
        ListItem(label="NMAP", sublabel="Host Discovery", badge="4 hosts", right_text="2.1s"),
        ListItem(label="Ping", sublabel="192.168.1.1"),
        ListItem(label="Whois"),
    ]
    screen = ListMenuScreen(items=items, on_select=lambda i: None, module_name="Net")
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_bold_font_used_for_selected_item():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    from pixie.screens.list_menu_screen import ListItem
    import pixie.screens.list_menu_screen as lms_mod
    from pixie import font as font_mod
    calls = []
    original = font_mod.load_bold_font
    lms_mod.load_bold_font = lambda size: (calls.append(size), original(size))[1]
    try:
        items = [ListItem(label="A"), ListItem(label="B")]
        screen = ListMenuScreen(items=items, on_select=lambda i: None, module_name="T")
        img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
        draw = ScaledDraw(img)
        screen.render(draw, img, Theme())
        assert len(calls) > 0
    finally:
        lms_mod.load_bold_font = original


# --- Inline value cycling (menu_switch pattern) ---

def _make_cycling_screen() -> tuple[ListMenuScreen, list[str]]:
    changed: list[str] = []
    items = [
        ListMenuItem(
            label="Mode",
            choices=["A", "B", "C"],
            value="A",
            on_change=lambda v: changed.append(v),
        ),
        ListMenuItem(label="Other"),
    ]
    screen = ListMenuScreen(items=items, on_select=lambda i: None, module_name="Test")
    return screen, changed


def test_list_menu_item_accepts_cycling_fields():
    item = ListMenuItem(label="X", value="A", choices=["A", "B"], on_change=lambda v: None)
    assert item.value == "A"
    assert item.choices == ["A", "B"]
    assert item.on_change is not None


def test_right_cycles_forward():
    screen, changed = _make_cycling_screen()
    screen.on_key("RIGHT")
    assert screen._items[0].value == "B"
    assert changed == ["B"]


def test_right_wraps_at_end():
    screen, changed = _make_cycling_screen()
    screen.on_key("RIGHT")
    screen.on_key("RIGHT")
    screen.on_key("RIGHT")
    assert screen._items[0].value == "A"


def test_left_cycles_backward():
    screen, changed = _make_cycling_screen()
    screen.on_key("LEFT")
    assert screen._items[0].value == "C"
    assert changed == ["C"]


def test_left_wraps_at_start():
    screen, changed = _make_cycling_screen()
    screen.on_key("LEFT")
    screen.on_key("LEFT")
    screen.on_key("LEFT")
    assert screen._items[0].value == "A"


def test_ok_on_cycling_row_cycles_forward_not_on_select():
    selected: list[int] = []
    items = [
        ListMenuItem(label="X", choices=["A", "B"], value="A", on_change=lambda v: None),
    ]
    screen = ListMenuScreen(items=items, on_select=lambda i: selected.append(i), module_name="T")
    screen.on_key("OK")
    assert screen._items[0].value == "B"
    assert selected == []


def test_on_change_called_with_correct_value_each_step():
    changed: list[str] = []
    items = [ListMenuItem(label="X", choices=["A", "B", "C"], value="A", on_change=changed.append)]
    screen = ListMenuScreen(items=items, on_select=lambda i: None, module_name="T")
    screen.on_key("RIGHT")
    screen.on_key("RIGHT")
    assert changed == ["B", "C"]


def test_non_cycling_rows_unaffected_by_left_right():
    screen, _ = _make_cycling_screen()
    screen.on_key("DOWN")  # move to "Other" row (no choices)
    result_left = screen.on_key("LEFT")
    result_right = screen.on_key("RIGHT")
    assert result_left is None
    assert result_right is None
    assert screen._items[1].value is None


def test_cycling_render_does_not_crash():
    from PIL import Image
    from flint.display.config import ScaledDraw, DISPLAY_WIDTH, DISPLAY_HEIGHT
    from flint.ui.theme import Theme
    screen, _ = _make_cycling_screen()
    img = Image.new("RGB", (DISPLAY_WIDTH, DISPLAY_HEIGHT))
    draw = ScaledDraw(img)
    screen.render(draw, img, Theme())


def test_actions_render_the_action_bar_instead_of_hints():
    """ADR-0022: a host with slot actions (e.g. Export) shows them positionally."""
    from unittest.mock import patch
    from PIL import Image, ImageDraw
    screen, _ = _make_screen(3)
    screen.actions = ["Start", "Export"]
    img = Image.new("RGB", (320, 170))
    with patch("pixie.screens.list_menu_screen.render_action_bar") as bar, \
         patch("pixie.screens.list_menu_screen.render_key_hints") as hints:
        screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
    bar.assert_called_once()
    assert bar.call_args.args[2] == ["Start", "Export"]
    hints.assert_not_called()


def test_no_actions_keeps_text_hints():
    from unittest.mock import patch
    from PIL import Image, ImageDraw
    screen, _ = _make_screen(3)
    img = Image.new("RGB", (320, 170))
    with patch("pixie.screens.list_menu_screen.render_key_hints") as hints:
        screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
    hints.assert_called_once()


def test_slot_centers_override_is_forwarded_to_render_action_bar():
    from unittest.mock import patch
    from PIL import Image, ImageDraw
    screen, _ = _make_screen(3)
    screen.actions = ["Detect"]
    screen.slot_centers = (49, 105, 161, 217)
    screen.slot_key_labels = ("", "", "", "")
    img = Image.new("RGB", (320, 170))
    with patch("pixie.screens.list_menu_screen.render_action_bar") as bar:
        screen.render(ImageDraw.Draw(img), img, MockThemeProvider())
    bar.assert_called_once()
    assert bar.call_args.kwargs["base_centers"] == (49, 105, 161, 217)
    assert bar.call_args.kwargs["key_labels"] == ("", "", "", "")
