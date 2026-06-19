from flint.ui.widgets.widget import Widget
from flint.ui.widgets.stat_card import StatCard
from flint.ui.widgets.sparkline import Sparkline
from flint.ui.widgets.line_chart import LineChart
from flint.ui.widgets.stats_grid import StatsGrid
from flint.ui.widgets import Canvas
from flint.display.config import ScaledDraw
from flint.display.theme import SUCCESS, WARNING, ERROR, TEXT_PRIMARY
from PIL import Image
from pixie.render_target import MockRenderTarget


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


def test_sparkline_renders_with_data():
    spark = Sparkline(samples=[10.0, 20.0, 15.0, 25.0, 12.0])
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    spark.render(draw, img, (200, 20, 112, 100))


def test_sparkline_renders_empty():
    spark = Sparkline(samples=[])
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    spark.render(draw, img, (200, 20, 112, 100))  # must not raise


def test_sparkline_renders_single_sample():
    spark = Sparkline(samples=[42.0])
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    spark.render(draw, img, (200, 20, 112, 100))  # must not raise


def test_line_chart_renders_with_data():
    chart = LineChart(samples=[10.0, 50.0, 30.0, 80.0], label="ms")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    chart.render(draw, img, (0, 18, 320, 138))


def test_line_chart_renders_empty():
    chart = LineChart(samples=[], label="ms")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    chart.render(draw, img, (0, 18, 320, 138))  # must not raise


def test_line_chart_renders_single_point():
    chart = LineChart(samples=[55.0], label="ms")
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    chart.render(draw, img, (0, 18, 320, 138))  # must not raise


def test_stats_grid_renders_four_cards():
    cards = [
        StatCard(label="AVG",    value="12ms",  color=TEXT_PRIMARY),
        StatCard(label="JITTER", value="4ms",   color=WARNING),
        StatCard(label="LOSS",   value="3%",    color=ERROR),
        StatCard(label="PKTS",   value="4/100", color=SUCCESS),
    ]
    grid = StatsGrid(cards=cards)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    grid.render(draw, img, (0, 18, 200, 138))


def test_stats_grid_renders_partial_cards():
    cards = [StatCard(label="AVG", value="12ms", color=(232, 234, 242))]
    grid = StatsGrid(cards=cards)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    grid.render(draw, img, (0, 18, 200, 138))  # must not raise


# ---------------------------------------------------------------------------
# Canvas
# ---------------------------------------------------------------------------

class _SpyRT:
    def __init__(self):
        self.rect_calls: list = []
        self.text_calls: list = []

    def text(self, xy, text, fill=None, font=None, **kw):
        self.text_calls.append((xy, text))

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self.rect_calls.append((xy, fill))

    def line(self, *a, **k): pass
    def ellipse(self, *a, **k): pass
    def textlength(self, *a, **k): return 0.0


def test_canvas_painter_receives_local_coordinate_space():
    """Painter gets (0, 0, w, h) regardless of where the Canvas is placed."""
    received: list = []

    def painter(draw, img, rect):
        received.append(rect)

    canvas = Canvas(painter=painter)
    img = Image.new("RGB", (320, 170))
    rt = MockRenderTarget(320, 170)
    canvas.render(rt, img, (50, 30, 100, 60))
    assert received == [(0, 0, 100, 60)]


def test_canvas_painter_draw_offset_to_rect_origin():
    """draw.rectangle at local (0,0) lands at the Canvas rect origin."""
    spy = _SpyRT()

    def painter(draw, img, rect):
        draw.rectangle([(0, 0), (10, 10)], fill=(255, 0, 0))

    canvas = Canvas(painter=painter)
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (10, 20, 100, 50))
    # (0,0) → (10,20); (10,10) → (20,30)
    assert spy.rect_calls[0][0] == [(10, 20), (20, 30)]


def test_canvas_painter_draw_offset_text():
    """draw.text at local (5, 3) lands at (rect_x+5, rect_y+3)."""
    spy = _SpyRT()

    def painter(draw, img, rect):
        draw.text((5, 3), "hi", fill=(255, 255, 255))

    canvas = Canvas(painter=painter)
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (10, 20, 100, 50))
    assert spy.text_calls[0][0] == (15, 23)


def test_canvas_fills_background_before_painter():
    """With bg set, a background fill covers the full rect before painting."""
    spy = _SpyRT()
    painter_called: list = []

    def painter(draw, img, rect):
        painter_called.append(True)

    canvas = Canvas(painter=painter, bg=(0, 0, 0))
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (5, 5, 50, 30))

    assert painter_called, "painter must be called"
    # First rect call is the background fill
    bg_xy, bg_fill = spy.rect_calls[0]
    assert bg_xy == [(5, 5), (54, 34)]  # (x,y) to (x+w-1, y+h-1)
    assert bg_fill == (0, 0, 0)


def test_canvas_no_bg_does_not_draw_background():
    """Without bg, no rectangle is drawn before calling painter."""
    spy = _SpyRT()

    def painter(draw, img, rect):
        pass

    canvas = Canvas(painter=painter)  # bg=None
    img = Image.new("RGB", (320, 170))
    canvas.render(spy, img, (0, 0, 320, 170))
    assert spy.rect_calls == []
