from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, TYPE_CHECKING

from flint.ui.focus import FocusRing

if TYPE_CHECKING:
    from PIL import Image
    from flint.display.config import ScaledDraw
    from flint.ui.theme import Theme


@dataclass
class _Entry:
    name: str
    path: Path
    is_dir: bool


class FileBrowserScreen:
    def __init__(
        self,
        root: Path,
        on_select: Callable[[Path], None],
        *,
        mode: str = "file",
        filter: str | None = None,
        title: str = "FILES",
    ) -> None:
        self._root = root
        self._on_select = on_select
        self._mode = mode
        self._filter = filter
        self._title = title
        self._cwd = root
        self._entries: list[_Entry] = []
        self._focus = FocusRing(1)
        self._scroll = 0
        self._error: str | None = None
        self._load_entries()

    @property
    def module_name(self) -> str:
        return self._title

    def _load_entries(self) -> None:
        self._error = None
        try:
            children = sorted(self._cwd.iterdir(), key=lambda p: p.name.lower())
        except (PermissionError, OSError) as exc:
            self._error = str(exc)
            self._entries = []
            self._focus = FocusRing(1)
            return

        dirs = [_Entry(p.name, p, True) for p in children if p.is_dir()]

        if self._mode == "dir":
            entries = dirs
        else:
            if self._filter is None:
                files = [_Entry(p.name, p, False) for p in children if p.is_file()]
            else:
                files = [_Entry(p.name, p, False) for p in children if p.is_file() and p.suffix == self._filter]
            entries = dirs + files

        self._entries = entries
        self._focus = FocusRing(max(1, len(entries)))
        self._scroll = 0

    def on_key(self, key: str) -> str | None:
        if key == "UP":
            self._focus.move_prev()
            self._clamp_scroll()
            return None
        if key == "DOWN":
            self._focus.move_next()
            self._clamp_scroll()
            return None
        if key == "OK":
            return self._handle_ok()
        if key == "BACK":
            return self._handle_back()
        if key == "KEY1" and self._mode == "dir":
            self._on_select(self._cwd)
            return None
        return None

    def _handle_ok(self) -> str | None:
        if not self._entries:
            return None
        entry = self._entries[self._focus.index]
        if entry.is_dir:
            self._cwd = entry.path
            self._load_entries()
        else:
            self._on_select(entry.path)
        return None

    def _handle_back(self) -> str | None:
        if self._cwd == self._root:
            return "BACK"
        self._cwd = self._cwd.parent
        self._load_entries()
        return None

    def _clamp_scroll(self, visible: int = 8) -> None:
        idx = self._focus.index
        if idx < self._scroll:
            self._scroll = idx
        elif idx >= self._scroll + visible:
            self._scroll = idx - visible + 1

    def render(self, draw: "ScaledDraw", img: "Image.Image", theme: "Theme") -> None:
        pass  # rendering implemented in Task 5
