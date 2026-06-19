from pixie import font as pixie_font


def setup_function():
    pixie_font.configure()  # reset to defaults


def test_load_font_falls_back_to_default_without_config():
    f = pixie_font.load_font(10)
    assert f is not None


def test_load_bold_font_falls_back_to_load_font_without_config():
    """With no bold TTF configured, load_bold_font must return a valid font (fallback to regular)."""
    f = pixie_font.load_bold_font(10)
    assert f is not None


def test_load_display_font_falls_back_to_load_font_without_config():
    """With no display TTF configured, load_display_font must return a valid font (fallback to regular)."""
    f = pixie_font.load_display_font(10)
    assert f is not None


def test_configure_accepts_display_and_bold_ttf(tmp_path):
    """configure() must accept display_ttf and bold_ttf kwargs without raising."""
    # Pass non-existent paths; load_display_font must fall back gracefully.
    pixie_font.configure(display_ttf="/nonexistent.ttf", bold_ttf="/nonexistent_bold.ttf")
    f = pixie_font.load_display_font(10)
    assert f is not None
    f2 = pixie_font.load_bold_font(10)
    assert f2 is not None


def test_configure_with_none_resets_to_fallback():
    pixie_font.configure(ttf=None, display_ttf=None, bold_ttf=None, icon_ttf=None)
    assert pixie_font.load_font(10) is not None
    assert pixie_font.load_bold_font(10) is not None
    assert pixie_font.load_display_font(10) is not None
