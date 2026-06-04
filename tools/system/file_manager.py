from __future__ import annotations

from enum import Enum, auto
from pathlib import Path
from typing import TYPE_CHECKING

from PIL import Image

from flint.core.tool import flint_tool
from flint.display.config import ScaledDraw
from flint.ui.screens.file_browser_screen import FileBrowserScreen

if TYPE_CHECKING:
    from flint.core.context import FlintContext
    from flint.ui.theme import Theme


class _State(Enum):
    BROWSE = auto()
    ACTION_MENU = auto()
    RENAME = auto()
    MOVE = auto()
    DETAILS = auto()
    EDITOR = auto()


@flint_tool
class FileManagerTool:
    id = "file_manager"
    name = "File Manager"
    category = "System"
    icon = chr(0xF07C)  # fa-folder-open

    def __init__(self) -> None:
        self._root: Path = Path.home()
        self._state: _State = _State.BROWSE
        self._browser: FileBrowserScreen | None = None
        self._ctx: FlintContext | None = None

    def init(self, ctx: FlintContext) -> None:
        self._ctx = ctx
        self._state = _State.BROWSE
        self._browser = FileBrowserScreen(
            root=self._root,
            title="FILE MANAGER",
        )

    def deinit(self, ctx: FlintContext) -> None:
        self._browser = None
        self._state = _State.BROWSE

    def on_key(self, ctx: FlintContext, key: str) -> str | None:
        if self._state == _State.BROWSE:
            return self._on_key_browse(ctx, key)
        return None

    def _on_key_browse(self, ctx: FlintContext, key: str) -> str | None:
        assert self._browser is not None
        if key == "BACK":
            result = self._browser.on_key("BACK")
            if result == "BACK":
                return "BACK"
            return None
        result = self._browser.on_key(key)
        if result == "ACTION":
            self._enter_action_menu()
        elif key == "OK" and self._browser.focused_entry and not self._browser.focused_entry.is_dir:
            self._enter_action_menu()
        return None

    def _enter_action_menu(self) -> None:
        self._state = _State.ACTION_MENU

    def render(self, draw: ScaledDraw, img: Image.Image, theme: Theme = None) -> None:
        from flint.ui.theme import Theme as _Theme
        t = theme or _Theme()
        if self._state == _State.BROWSE:
            assert self._browser is not None
            self._browser.render(draw, img, t)
