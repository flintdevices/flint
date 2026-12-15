from __future__ import annotations
import json
from dataclasses import dataclass, asdict
from pathlib import Path


def _default_path() -> Path:
    return Path.home() / ".flint" / "prefs.json"


@dataclass
class Prefs:
    theme: str = "dark-cyan"
    menu_mode: str = "carousel"
    shortcut_up: str = "settings"
    shortcut_down: str = "file_manager"
    shortcut_left: str = "codegotchi"
    shortcut_right: str = "sysmon"
    show_home: bool = True
    beep_enabled: bool = True
    monitor_source: str = "dongle"  # "dongle" or "onboard" (nexmon)
    language: str = "en"  # gettext language code, e.g. "pt_BR"

    def resolve_theme(self):  # returns flint.ui.theme.Theme
        from flint.ui.theme import Theme
        from flint.display.theme import (
            BG_PRIMARY, TEXT_PRIMARY, CYAN_500, SUCCESS,
            STONE_050, VOID, CYAN_700, TEXT_MUTED, STONE_900, STONE_300, STONE_100,
            FLIPPER_BG, FLIPPER_FG, FLIPPER_ACCENT, FLIPPER_MUTED, FLIPPER_STATUS,
        )

        palettes = {
            "dark-cyan": dict(
                bg=BG_PRIMARY, fg=TEXT_PRIMARY, accent=CYAN_500,
                muted=TEXT_MUTED, status_bg=STONE_900,
            ),
            "dark-green": dict(
                bg=BG_PRIMARY, fg=TEXT_PRIMARY, accent=SUCCESS,
                muted=TEXT_MUTED, status_bg=STONE_900,
            ),
            "light": dict(
                bg=STONE_050, fg=VOID, accent=CYAN_700,
                muted=STONE_300, status_bg=STONE_100,
            ),
            "flipper": dict(
                bg=FLIPPER_BG, fg=FLIPPER_FG, accent=FLIPPER_ACCENT,
                muted=FLIPPER_MUTED, status_bg=FLIPPER_STATUS,
            ),
        }
        palette = palettes.get(self.theme, palettes["dark-cyan"])
        return Theme(**palette)


class PrefsStore:
    @staticmethod
    def _path() -> Path:
        return _default_path()

    @staticmethod
    def load() -> Prefs:
        path = PrefsStore._path()
        try:
            data = json.loads(path.read_text())
            return Prefs(
                theme=data.get("theme", "dark-cyan"),
                menu_mode=data.get("menu_mode", "carousel"),
                shortcut_up=data.get("shortcut_up", "settings"),
                shortcut_down=data.get("shortcut_down", "file_manager"),
                shortcut_left=data.get("shortcut_left", "codegotchi"),
                shortcut_right=data.get("shortcut_right", "sysmon"),
                show_home=bool(data.get("show_home", True)),
                beep_enabled=bool(data.get("beep_enabled", True)),
                monitor_source=data.get("monitor_source", "dongle"),
                language=str(data.get("language", "en")),
            )
        except Exception:
            return Prefs()

    @staticmethod
    def beep_enabled() -> bool:
        return PrefsStore.load().beep_enabled

    @staticmethod
    def save(prefs: Prefs) -> None:
        path = PrefsStore._path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(prefs), indent=2))
