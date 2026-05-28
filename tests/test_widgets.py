from flint.shell.widgets.widget import Widget
from flint.shell.widgets.stat_card import StatCard
from flint.display.config import ScaledDraw
from PIL import Image


def test_widget_protocol_accepted_by_structural_check():
    class MyWidget:
        def render(self, draw: ScaledDraw, img: Image.Image, rect: tuple[int, int, int, int]) -> None:
            pass

    w: Widget = MyWidget()  # type: ignore[assignment]
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    w.render(draw, img, (0, 0, 100, 50))


def test_stat_card_renders_without_error():
    card = StatCard(label="AVG", value="12ms", color=(0, 255, 157))
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    card.render(draw, img, (0, 0, 100, 50))


def test_stat_card_renders_with_none_value():
    card = StatCard(label="AVG", value=None, color=(0, 255, 157))
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    card.render(draw, img, (0, 0, 100, 50))  # must not raise
