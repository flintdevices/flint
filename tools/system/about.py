from __future__ import annotations

import os

from flint.core.i18n import N_, tr
from flint.core.tool import flint_tool
from flint.config import VERSION as _VERSION
from flint.display.image_utils import load_rgba
from flint.ui.primitives import HEADER_H
from pixie.screens.detail_screen import DetailScreen, DetailField

_REPO_URL = "github.com/flintdevices/flint"
_LICENSE = "GPL-3.0"
_DESCRIPTION = N_("Offensive security firmware")
_PLATFORM = "M5Stack CardputerZero"

_CONTRIBUTORS = [
    "Marivaldo Junior",
]

_LOGO_SIZE = 38
_LOGO_PATH = os.path.join(
    os.path.dirname(__file__), "..", "..", "flint", "assets", "images", "flint_icon.png"
)

_logo_cache: object | None = None


def _get_logo() -> object | None:
    global _logo_cache
    if _logo_cache is not None:
        return _logo_cache
    _logo_cache = load_rgba(os.path.normpath(_LOGO_PATH), size=_LOGO_SIZE)
    return _logo_cache


def _build_info_screen() -> DetailScreen:
    return DetailScreen(
        title=tr("ABOUT — INFO"),
        fields=[
            DetailField("name",     tr("Name"),     "FLINT",         accent=True),
            DetailField("version",  tr("Version"),  f"v{_VERSION}"),
            DetailField("platform", tr("Platform"), _PLATFORM),
            DetailField("repo",     tr("Repo"),     _REPO_URL),
            DetailField("license",  tr("License"),  _LICENSE),
            DetailField("desc",     tr("Description"), tr(_DESCRIPTION)),
        ],
        module_name=tr("About"),
    )


def _build_contrib_screen() -> DetailScreen:
    return DetailScreen(
        title=tr("ABOUT — CONTRIB"),
        fields=[
            DetailField(f"c{i}", f"#{i+1}", name)
            for i, name in enumerate(_CONTRIBUTORS)
        ],
        module_name=tr("About"),
    )


@flint_tool
class AboutTool:
    id = "about"
    name = N_("About")
    category = N_("System")
    icon = chr(0xF05A)  # fa-circle-info
    help_text = N_("""\
Displays flint firmware version, hardware info, and license.

# Controls
ESC     Exit
""")

    def __init__(self) -> None:
        self._tab = 0
        self._info_screen = _build_info_screen()
        self._contrib_screen = _build_contrib_screen()

    def init(self, ctx) -> None:
        pass

    def deinit(self, ctx) -> None:
        pass

    def render(self, c, img, theme=None) -> None:
        screen = self._info_screen if self._tab == 0 else self._contrib_screen
        screen.render(c, img, theme)

        if self._tab == 0:
            logo = _get_logo()
            if logo is not None:
                img.paste(logo, (6, HEADER_H + 4), logo)

    def on_key(self, ctx, key: str) -> str | None:
        if key == "LEFT":
            self._tab = (self._tab - 1) % 2
        elif key == "RIGHT":
            self._tab = (self._tab + 1) % 2
        elif key in ("UP", "DOWN"):
            screen = self._info_screen if self._tab == 0 else self._contrib_screen
            screen.on_key(key)
        elif key == "BACK":
            return "BACK"
        return None
