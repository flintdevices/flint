from pixie.widgets.widget import Widget
from pixie.widgets.stat_card import StatCard
from pixie.widgets.sparkline import Sparkline
from pixie.widgets.line_chart import LineChart
from pixie.widgets.stats_grid import StatsGrid
from pixie.widgets import Canvas, StepHistogram, PieChart, BatteryIcon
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


# ---------------------------------------------------------------------------
# StepHistogram
# ---------------------------------------------------------------------------

def test_step_histogram_renders_with_data():
    widget = StepHistogram(samples=[10.0, 50.0, 80.0, 30.0], fg_color=SUCCESS)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 100, 60))


def test_step_histogram_renders_empty():
    widget = StepHistogram(samples=[])
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 100, 60))  # must not raise


def test_step_histogram_custom_max_val():
    widget = StepHistogram(samples=[256.0, 512.0], max_val=1024.0)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 0, 80, 50))


def test_step_histogram_tiny_rect_does_not_raise():
    widget = StepHistogram(samples=[10.0, 20.0])
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 0, 1, 1))  # degenerate rect


# ---------------------------------------------------------------------------
# PieChart
# ---------------------------------------------------------------------------

def test_pie_chart_renders_fully_used():
    widget = PieChart(used_pct=100.0, used_color=ERROR)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 30, 30))


def test_pie_chart_renders_zero():
    widget = PieChart(used_pct=0.0)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 30, 30))  # must not raise


def test_pie_chart_renders_partial():
    widget = PieChart(used_pct=42.5, used_color=WARNING)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (100, 40, 26, 26))


def test_pie_chart_tiny_rect_does_not_raise():
    widget = PieChart(used_pct=50.0)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 0, 1, 1))


# ---------------------------------------------------------------------------
# BatteryIcon
# ---------------------------------------------------------------------------

def test_battery_icon_renders_charged():
    widget = BatteryIcon(percent=90, charging=False)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 52, 22))


def test_battery_icon_renders_charging():
    widget = BatteryIcon(percent=45, charging=True)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 52, 22))


def test_battery_icon_renders_critical():
    widget = BatteryIcon(percent=5, charging=False)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 52, 22))


def test_battery_icon_renders_unavailable():
    widget = BatteryIcon(percent=-1, charging=False)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    widget.render(draw, img, (0, 18, 52, 22))  # must not raise


def test_battery_icon_renders_via_mock_rt():
    widget = BatteryIcon(percent=69, charging=False)
    rt = MockRenderTarget()
    img = Image.new("RGB", (320, 170))
    widget.render(rt, img, (10, 10, 52, 22))
