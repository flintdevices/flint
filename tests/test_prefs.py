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


def test_prefs_shortcut_defaults():
    p = Prefs()
    assert p.shortcut_up == "settings"
    assert p.shortcut_down == "file_manager"
    assert p.shortcut_left == "codegotchi"
    assert p.shortcut_right == "sysmon"
    assert p.show_home is True


def test_prefsstore_saves_and_reloads_shortcuts(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    original = Prefs(
        shortcut_up="sysmon",
        shortcut_down="settings",
        shortcut_left="file_manager",
        shortcut_right="codegotchi",
        show_home=False,
    )
    PrefsStore.save(original)
    loaded = PrefsStore.load()
    assert loaded.shortcut_up == "sysmon"
    assert loaded.shortcut_down == "settings"
    assert loaded.shortcut_left == "file_manager"
    assert loaded.shortcut_right == "codegotchi"
    assert loaded.show_home is False


def test_prefsstore_load_missing_shortcuts_uses_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text('{"theme": "light", "menu_mode": "list"}')
    p = PrefsStore.load()
    assert p.shortcut_up == "settings"
    assert p.show_home is True


def test_prefs_beep_enabled_default():
    assert Prefs().beep_enabled is True


def test_prefsstore_saves_and_reloads_beep_enabled(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(beep_enabled=False))
    loaded = PrefsStore.load()
    assert loaded.beep_enabled is False
    assert PrefsStore.beep_enabled() is False


def test_prefsstore_load_missing_beep_enabled_uses_default(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text('{"theme": "light"}')
    assert PrefsStore.load().beep_enabled is True


def test_prefs_monitor_source_default():
    assert Prefs().monitor_source == "dongle"


def test_prefsstore_saves_and_reloads_monitor_source(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(monitor_source="onboard"))
    loaded = PrefsStore.load()
    assert loaded.monitor_source == "onboard"


def test_prefsstore_load_missing_monitor_source_uses_default(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text('{"theme": "light"}')
    assert PrefsStore.load().monitor_source == "dongle"


def test_prefs_language_defaults_to_english():
    assert Prefs().language == "en"


def test_prefsstore_language_round_trips(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    PrefsStore.save(Prefs(language="pt_BR"))
    assert PrefsStore.load().language == "pt_BR"


def test_prefsstore_load_old_file_without_language(tmp_path, monkeypatch):
    monkeypatch.setattr(PrefsStore, "_path", lambda: tmp_path / "prefs.json")
    (tmp_path / "prefs.json").write_text('{"theme": "light"}')
    p = PrefsStore.load()
    assert p.theme == "light"
    assert p.language == "en"
