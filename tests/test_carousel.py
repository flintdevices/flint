import os
os.environ["FLINT_MOCK_HAL"] = "1"

from PIL import Image
from flint.display.config import ScaledDraw
from flint.ui.screens.carousel_screen import CarouselItem, CarouselScreen
from flint.ui.theme import Theme


def make_items(n=3):
    return [CarouselItem(label=f"Item{i}", icon=None) for i in range(n)]


def test_initial_index_is_zero():
    c = CarouselScreen(items=make_items(), on_select=lambda i: None, module_name="Test")
    assert c._index == 0

def test_right_advances_index():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    c.on_key("RIGHT")
    assert c._index == 1

def test_left_wraps_from_zero_to_last():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    c.on_key("LEFT")
    assert c._index == 2  # wraps circular

def test_right_wraps_from_last_to_zero():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    c.on_key("RIGHT")
    c.on_key("RIGHT")
    c.on_key("RIGHT")  # was at 2, wraps to 0
    assert c._index == 0

def test_ok_calls_on_select_with_index():
    selected = []
    c = CarouselScreen(items=make_items(3), on_select=lambda i: selected.append(i), module_name="Test")
    c.on_key("RIGHT")  # index = 1
    c.on_key("OK")
    assert selected == [1]

def test_module_name_property():
    c = CarouselScreen(items=make_items(), on_select=lambda i: None, module_name="WiFi")
    assert c.module_name == "WiFi"

def test_render_returns_without_error():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Test")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    c.render(draw, img, theme)  # must not raise

def test_render_with_icon():
    items = [CarouselItem(label="WiFi", icon="W")]
    c = CarouselScreen(items=items, on_select=lambda i: None, module_name="WiFi")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    c.render(draw, img, Theme())  # must not raise

def test_carousel_item_defaults():
    item = CarouselItem(label="Test")
    assert item.icon is None


def test_carousel_renders_fa_icon_without_crash():
    """Icon that is a FA codepoint string renders without raising."""
    items = [CarouselItem(label="WiFi", icon="")]  # FA wifi glyph
    screen = CarouselScreen(items=items, on_select=lambda i: None, module_name="Test")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    theme = Theme()
    screen.render(draw, img, theme)  # must not raise


# --- Exit item and LONG_BACK ---

def test_long_back_returns_quit():
    c = CarouselScreen(items=make_items(3), on_select=lambda i: None, module_name="Home")
    assert c.on_key("LONG_BACK") == "QUIT"


def test_show_exit_appends_exit_item():
    c = CarouselScreen(items=make_items(2), on_select=lambda i: None, module_name="Home", show_exit=True)
    assert len(c._items) == 3
    assert c._items[-1].label == "Exit"


def test_show_exit_false_does_not_append_exit_item():
    c = CarouselScreen(items=make_items(2), on_select=lambda i: None, module_name="Home")
    assert len(c._items) == 2


def test_selecting_exit_item_returns_quit():
    c = CarouselScreen(items=make_items(2), on_select=lambda i: None, module_name="Home", show_exit=True)
    c.on_key("LEFT")   # wraps to last (index 2 = Exit)
    result = c.on_key("OK")
    assert result == "QUIT"


def test_normal_items_unaffected_with_show_exit():
    selected = []
    c = CarouselScreen(items=make_items(2), on_select=lambda i: selected.append(i), module_name="Home", show_exit=True)
    c.on_key("OK")   # index 0 — normal item
    assert selected == [0]


def test_show_exit_does_not_mutate_caller_list():
    original = make_items(2)
    CarouselScreen(items=original, on_select=lambda i: None, module_name="Home", show_exit=True)
    assert len(original) == 2
