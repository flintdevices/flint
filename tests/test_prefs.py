from __future__ import annotations
from flint.core.prefs import Prefs, PrefsStore


def test_prefs_defaults():
    p = Prefs()
    assert p.theme == "dark-cyan"
    assert p.menu_mode == "carousel"


def test_prefsstore_load_missing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    p = PrefsStore.load()
    assert p.theme == "dark-cyan"
    assert p.menu_mode == "carousel"


def test_prefsstore_save_and_reload(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    original = Prefs(theme="dark-green", menu_mode="list")
    PrefsStore.save(original)
    loaded = PrefsStore.load()
    assert loaded.theme == "dark-green"
    assert loaded.menu_mode == "list"


def test_prefsstore_load_corrupt_file(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text("not json")
    p = PrefsStore.load()
    assert p.theme == "dark-cyan"


def test_resolve_theme_dark_cyan():
    from flint.display.theme import CYAN_500  # noqa: F401 — ensures display.theme loads before ui.theme
    from flint.ui.theme import Theme
    t = Prefs(theme="dark-cyan").resolve_theme()
    assert isinstance(t, Theme)


def test_resolve_theme_dark_green():
    from flint.display.theme import SUCCESS
    t = Prefs(theme="dark-green").resolve_theme()
    assert t.accent == SUCCESS


def test_resolve_theme_light():
    from flint.display.theme import STONE_050, VOID
    t = Prefs(theme="light").resolve_theme()
    assert t.bg == STONE_050
    assert t.fg == VOID


def test_resolve_theme_unknown_falls_back():
    t = Prefs(theme="nonexistent").resolve_theme()
    from flint.display.theme import CYAN_500
    assert t.accent == CYAN_500


def test_resolve_theme_flipper():
    from flint.display.theme import FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT
    t = Prefs(theme="flipper").resolve_theme()
    assert t.bg == FLIPPER_BG
    assert t.fg == FLIPPER_FG
    assert t.accent == FLIPPER_ACCENT
