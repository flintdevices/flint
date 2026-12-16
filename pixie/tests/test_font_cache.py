"""Fonts are opened once per (role, size), not once per draw call.

On the Pi Zero-class device the status bar and screens re-opened TTF files on
every frame (180 `ImageFont.truetype` calls in 30 frames, ~8 ms of a ~58 ms
frame). A host that calls `configure()` again must still get fresh fonts.
"""
import pytest
from PIL import ImageFont

from pixie import font


class _FakeTruetype:
    def __init__(self):
        self.calls = []

    def __call__(self, path, size, index=0, layout_engine=None):
        self.calls.append((path, size))
        return object()


@pytest.fixture
def fake(monkeypatch):
    fake = _FakeTruetype()
    monkeypatch.setattr(ImageFont, "truetype", fake)
    font.configure(ttf="/r.ttf", icon_ttf="/i.ttf", bold_ttf="/b.ttf", display_ttf="/d.ttf")
    yield fake
    font.configure()  # leave the module unconfigured for other tests


def test_repeated_loads_return_the_same_font_and_open_the_file_once(fake):
    first = font.load_font(12)
    for _ in range(50):
        assert font.load_font(12) is first
    assert fake.calls == [("/r.ttf", 12)]


@pytest.mark.parametrize("loader,path", [
    (font.load_font, "/r.ttf"),
    (font.load_bold_font, "/b.ttf"),
    (font.load_display_font, "/d.ttf"),
    (font.load_icon_font, "/i.ttf"),
])
def test_every_role_is_cached(fake, loader, path):
    a = loader(14)
    b = loader(14)
    assert a is b
    assert fake.calls.count((path, 14)) == 1


def test_sizes_and_roles_are_cached_separately(fake):
    assert font.load_font(12) is not font.load_font(14)
    assert font.load_font(12) is not font.load_bold_font(12)
    assert len(fake.calls) == 3


def test_configure_invalidates_the_cache(fake):
    before = font.load_font(12)
    font.configure(ttf="/other.ttf")
    after = font.load_font(12)
    assert after is not before
    assert fake.calls[-1] == ("/other.ttf", 12)


def test_unconfigured_roles_fall_back_and_stay_cached(monkeypatch):
    monkeypatch.setattr(ImageFont, "truetype", _FakeTruetype())
    font.configure()
    assert font.load_font(12) is font.load_font(12)
    assert font.load_bold_font(12) is font.load_bold_font(12)


def test_a_font_that_fails_to_open_degrades_to_the_default_and_never_raises(monkeypatch):
    real = ImageFont.truetype  # Pillow's own load_default() goes through truetype too

    def boom(path, *a, **kw):
        if path == "/broken.ttf":
            raise OSError("bad ttf")
        return real(path, *a, **kw)

    monkeypatch.setattr(ImageFont, "truetype", boom)
    font.configure(ttf="/broken.ttf")
    try:
        assert font.load_font(12) is not None
    finally:
        font.configure()
