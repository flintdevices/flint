from pixie.theme_provider import ThemeProvider, MockThemeProvider


def test_mock_theme_provider_colors():
    t = MockThemeProvider()
    assert t.bg == (13, 13, 26)
    assert t.fg == (232, 234, 242)
    assert t.accent == (0, 255, 204)
    assert t.muted == (78, 80, 112)
    assert t.status_bg == (15, 16, 24)


def test_mock_theme_provider_font_sizes():
    # ADR-0020: xs/sm raised to the 12px readability floor (was 9/10).
    t = MockThemeProvider()
    assert t.font_size_xs == 12
    assert t.font_size_sm == 12
    assert t.font_size_md == 12
    assert t.font_size_lg == 16
    assert t.font_size_icon == 80
    assert t.font_icon_ttf is None


def test_mock_theme_provider_spacing():
    t = MockThemeProvider()
    assert t.status_bar_h == 18
    assert t.module_label_h == 18
    assert t.padding_x == 8
    assert t.padding_y == 4
    assert t.carousel_arrow_w == 12


def test_mock_satisfies_protocol():
    t: ThemeProvider = MockThemeProvider()
    assert isinstance(t.bg, tuple)
    assert isinstance(t.font_size_sm, int)
    assert isinstance(t.padding_x, int)
