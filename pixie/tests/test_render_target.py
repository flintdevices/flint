from pixie import font as pixie_font
from pixie.render_target import RenderTarget, MockRenderTarget, ClippedDraw


def test_mock_render_target_constructs():
    rt = MockRenderTarget()
    assert rt.image is not None
    assert rt.image.size == (320, 170)


def test_mock_text_does_not_raise():
    rt = MockRenderTarget()
    rt.text((0, 0), "hello", fill=(255, 255, 255))


def test_mock_rectangle_does_not_raise():
    rt = MockRenderTarget()
    rt.rectangle([0, 0, 10, 10], fill=(0, 0, 0))


def test_mock_line_does_not_raise():
    rt = MockRenderTarget()
    rt.line([0, 0, 10, 10], fill=(255, 0, 0), width=1)


def test_mock_ellipse_does_not_raise():
    rt = MockRenderTarget()
    rt.ellipse([0, 0, 10, 10], fill=(0, 255, 0))


def test_mock_satisfies_protocol():
    rt: RenderTarget = MockRenderTarget()
    assert callable(rt.text)
    assert callable(rt.rectangle)
    assert callable(rt.line)
    assert callable(rt.ellipse)


class _SpyRT:
    """Records calls for assertion."""
    def __init__(self):
        self.text_calls: list = []
        self.rect_calls: list = []
        self.line_calls: list = []
        self.ellipse_calls: list = []
        self.textlength_calls: list = []

    def text(self, xy, text, fill=None, font=None, **kw):
        self.text_calls.append((xy, text))

    def rectangle(self, xy, fill=None, outline=None, width=1, **kw):
        self.rect_calls.append(xy)

    def line(self, xy, fill=None, width=1, **kw):
        self.line_calls.append(xy)

    def ellipse(self, xy, fill=None, outline=None, width=1, **kw):
        self.ellipse_calls.append(xy)

    def textlength(self, text, font=None, **kw):
        self.textlength_calls.append(text)
        return 0.0


def test_clipped_draw_shifts_text_xy():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=10, oy=20)
    cd.text((0, 0), "hello", fill=(255, 255, 255))
    assert spy.text_calls == [((10, 20), "hello")]


def test_clipped_draw_shifts_text_nonzero():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=10, oy=20)
    cd.text((5, 3), "x", fill=(0, 0, 0))
    assert spy.text_calls == [((15, 23), "x")]


def test_clipped_draw_shifts_rectangle_list_of_pairs():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=5, oy=3)
    cd.rectangle([(0, 0), (10, 10)], fill=(0, 0, 0))
    assert spy.rect_calls == [[(5, 3), (15, 13)]]


def test_clipped_draw_shifts_rectangle_flat_4tuple():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=5, oy=3)
    cd.rectangle((0, 0, 10, 10), fill=(0, 0, 0))
    assert spy.rect_calls == [(5, 3, 15, 13)]


def test_clipped_draw_shifts_line_list_of_pairs():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=2, oy=4)
    cd.line([(0, 0), (10, 20)], fill=(255, 0, 0))
    assert spy.line_calls == [[(2, 4), (12, 24)]]


def test_clipped_draw_shifts_ellipse_list_of_pairs():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=1, oy=1)
    cd.ellipse([(5, 5), (15, 15)], fill=(0, 255, 0))
    assert spy.ellipse_calls == [[(6, 6), (16, 16)]]


def test_clipped_draw_textlength_delegates():
    rt = MockRenderTarget()
    cd = ClippedDraw(rt, ox=10, oy=10)
    result = cd.textlength("hello")
    assert isinstance(result, float)


def test_clipped_draw_zero_offset_is_identity():
    spy = _SpyRT()
    cd = ClippedDraw(spy, ox=0, oy=0)
    cd.text((7, 8), "z", fill=(1, 2, 3))
    assert spy.text_calls == [((7, 8), "z")]


def test_clipped_draw_satisfies_render_target_protocol():
    cd: RenderTarget = ClippedDraw(MockRenderTarget(), ox=0, oy=0)
    assert callable(cd.text)
    assert callable(cd.rectangle)
    assert callable(cd.line)
    assert callable(cd.ellipse)
    assert callable(cd.textlength)


def test_mock_render_target_draws_cjk_text_without_fallback_configured():
    """No fallback TTF configured (emulator default) -- must still not raise."""
    pixie_font.configure()
    rt = MockRenderTarget()
    rt.text((0, 0), "无线网络", fill=(255, 255, 255))


def test_mock_render_target_routes_cjk_runs_to_the_fallback_font():
    """Issue #202: with a fallback TTF configured, CJK runs use it, not the primary font."""
    import os

    fonts_dir = os.path.join(os.path.dirname(__file__), "..", "..", "flint", "assets", "fonts")
    jbm_regular = os.path.join(fonts_dir, "JetBrainsMono-Regular.ttf")
    jbm_bold = os.path.join(fonts_dir, "JetBrainsMono-Bold.ttf")  # stand-in CJK font: just must differ from primary
    pixie_font.configure(ttf=jbm_regular, fallback_ttf=jbm_bold)
    try:
        primary = pixie_font.load_font(12)
        fallback = pixie_font.load_fallback_font(12)
        assert fallback is not None and fallback is not primary
        calls: list = []
        rt = MockRenderTarget()
        rt._draw.text = lambda xy, text, fill=None, font=None, **kw: calls.append((text, font))
        rt.text((0, 0), "SSID 无线", fill=(255, 255, 255), font=primary)
        assert calls == [("SSID ", primary), ("无线", fallback)]
    finally:
        pixie_font.configure()
