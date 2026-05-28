from PIL import Image
from flint.display.config import ScaledDraw
from flint.shell.widgets.scrollable_table import ScrollableTable


def _make_table(rows=None):
    return ScrollableTable(
        columns=["HOP", "HOST", "LOSS"],
        col_widths=[24, 120, 36],
        rows=rows or [],
    )


def test_renders_empty_without_error():
    t = _make_table()
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t.render(draw, img, (0, 18, 320, 138))


def test_renders_with_rows():
    rows = [["1", "192.168.1.1", "0%"], ["2", "10.0.0.1", "5%"]]
    t = _make_table(rows)
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t.render(draw, img, (0, 18, 320, 138))


def test_scroll_down_clamps_to_last_visible():
    rows = [[str(i), f"host{i}", "0%"] for i in range(20)]
    t = _make_table(rows)
    for _ in range(100):
        t.on_key("DOWN")
    assert t.scroll_offset < len(rows)


def test_scroll_up_clamps_to_zero():
    rows = [[str(i), f"host{i}", "0%"] for i in range(5)]
    t = _make_table(rows)
    t.on_key("DOWN")
    t.on_key("DOWN")
    t.on_key("UP")
    t.on_key("UP")
    t.on_key("UP")
    assert t.scroll_offset == 0


def test_highlight_last_row_flag_accepted():
    t = ScrollableTable(
        columns=["A"], col_widths=[100], rows=[["x"], ["y"]], highlight_last=True
    )
    img = Image.new("RGB", (320, 170))
    draw = ScaledDraw(img)
    t.render(draw, img, (0, 18, 320, 138))  # must not raise


def test_rows_are_shared_reference():
    rows = [["1", "host1", "0%"]]
    t = _make_table(rows)
    rows.append(["2", "host2", "1%"])
    assert len(t.rows) == 2
