from __future__ import annotations

import dataclasses

from flint.core.prefs import Prefs, PrefsStore
from flint.core.i18n import N_, available_languages, tr
from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from pixie.screens.list_menu_screen import ListItem, ListMenuScreen

_THEME_CHOICES = ["dark-cyan", "dark-green", "light", "flipper"]
_MENU_CHOICES = ["carousel", "list"]
_BEEP_CHOICES = ["on", "off"]
# Native names, never translated. Unknown codes are shown as the raw code.
_LANGUAGE_NAMES = {
    "en": "English",
    "pt_BR": "Português (BR)",
    "zh_CN": "简体中文",
    "ko_KR": "한국어",
}
_DIR_LABELS = [
    ("shortcut_up",    N_("Shortcut ▲")),
    ("shortcut_down",  N_("Shortcut ▼")),
    ("shortcut_left",  N_("Shortcut ◄")),
    ("shortcut_right", N_("Shortcut ►")),
]


@flint_tool
class SettingsTool:
    id = "settings"
    name = N_("Settings")
    category = N_("System")
    icon = chr(0xF013)  # fa-gear
    help_text = N_("""\
Configure theme, display, and device preferences.

# Controls
▲▼      Navigate
◄ ►     Change value
OK      Save
ESC     Exit
""")

    def __init__(self) -> None:
        self._prefs: Prefs = Prefs()
        self._theme = _THEME_CHOICES[0]
        self._menu_mode = _MENU_CHOICES[0]
        self._beep_enabled: bool = True
        self._language: str = "en"
        self._shortcut_up: str = "settings"
        self._shortcut_down: str = "file_manager"
        self._shortcut_left: str = "codegotchi"
        self._shortcut_right: str = "sysmon"
        self._screen: ListMenuScreen | None = None

    def _language_codes(self) -> list[str]:
        codes = available_languages()
        if self._language not in codes:
            codes.append(self._language)
        return codes

    def _build_screen(self, tool_choices: list[str]) -> ListMenuScreen:
        codes = self._language_codes()
        names = [_LANGUAGE_NAMES.get(c, c) for c in codes]
        items = [
            ListItem(
                label=tr("Theme"),
                choices=_THEME_CHOICES,
                value=self._theme,
                on_change=self._on_theme_change,
            ),
            ListItem(
                label=tr("Menu"),
                choices=_MENU_CHOICES,
                value=self._menu_mode,
                on_change=self._on_menu_change,
            ),
            ListItem(
                label=tr("Beep"),
                choices=_BEEP_CHOICES,
                value="on" if self._beep_enabled else "off",
                on_change=self._on_beep_change,
            ),
            ListItem(
                label=tr("Language"),
                choices=names,
                value=_LANGUAGE_NAMES.get(self._language, self._language),
                on_change=lambda v: self._on_language_change(v, codes, names),
            ),
        ]
        for attr, label in _DIR_LABELS:
            current = getattr(self, f"_{attr}")
            items.append(ListItem(
                label=tr(label),
                choices=tool_choices,
                value=current if current in tool_choices else (tool_choices[0] if tool_choices else ""),
                on_change=lambda v, a=attr: setattr(self, f"_{a}", v),  # type: ignore[misc]
            ))
        return ListMenuScreen(items=items, on_select=lambda i: None, module_name=tr("Settings"))

    def _on_theme_change(self, value: str) -> None:
        self._theme = value

    def _on_menu_change(self, value: str) -> None:
        self._menu_mode = value

    def _on_beep_change(self, value: str) -> None:
        self._beep_enabled = value == "on"

    def _on_language_change(self, name: str, codes: list[str], names: list[str]) -> None:
        if name in names:
            self._language = codes[names.index(name)]

    def init(self, ctx) -> None:
        prefs = PrefsStore.load()
        self._prefs = prefs
        self._theme = prefs.theme
        self._menu_mode = prefs.menu_mode
        self._shortcut_up = prefs.shortcut_up
        self._shortcut_down = prefs.shortcut_down
        self._shortcut_left = prefs.shortcut_left
        self._shortcut_right = prefs.shortcut_right
        self._beep_enabled = prefs.beep_enabled
        self._language = prefs.language
        try:
            all_tools = ctx.registry.all()
            tool_choices = [t.id for t in all_tools]
        except Exception:
            tool_choices = []
        self._screen = self._build_screen(tool_choices)

    def deinit(self, ctx) -> None:
        pass

    def on_key(self, ctx, key: str) -> str | None:
        if self._screen is None:
            return None
        if key == "BACK":
            PrefsStore.save(dataclasses.replace(
                self._prefs,
                theme=self._theme,
                menu_mode=self._menu_mode,
                shortcut_up=self._shortcut_up,
                shortcut_down=self._shortcut_down,
                shortcut_left=self._shortcut_left,
                shortcut_right=self._shortcut_right,
                beep_enabled=self._beep_enabled,
                language=self._language,
            ))
            return "RELOAD"
        self._screen.on_key(key)
        return None

    def render(self, draw: ScaledDraw, img, theme=None) -> None:
        if self._screen is None:
            return
        from flint.ui.theme import Theme
        self._screen.render(draw, img, theme if theme is not None else Theme())
