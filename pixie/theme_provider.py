from __future__ import annotations
from typing import Protocol

from pixie.tokens import TEXT_SIZE


class ThemeProvider(Protocol):
    @property
    def bg(self) -> tuple[int, int, int]: ...
    @property
    def fg(self) -> tuple[int, int, int]: ...
    @property
    def accent(self) -> tuple[int, int, int]: ...
    @property
    def muted(self) -> tuple[int, int, int]: ...
    @property
    def status_bg(self) -> tuple[int, int, int]: ...
    @property
    def font_size_xs(self) -> int: ...
    @property
    def font_size_sm(self) -> int: ...
    @property
    def font_size_md(self) -> int: ...
    @property
    def font_size_lg(self) -> int: ...
    @property
    def font_size_icon(self) -> int: ...
    @property
    def font_icon_ttf(self) -> str | None: ...
    @property
    def status_bar_h(self) -> int: ...
    @property
    def module_label_h(self) -> int: ...
    @property
    def padding_x(self) -> int: ...
    @property
    def padding_y(self) -> int: ...
    @property
    def carousel_arrow_w(self) -> int: ...
    @property
    def value_max_w(self) -> int: ...


class MockThemeProvider:
    # Colors sourced from flint/display/theme.py + flint/ui/theme.py defaults,
    # hard-coded here so pixie carries no flint imports (TEXT_SIZE lives in
    # pixie.tokens already, so font sizes are imported, not duplicated —
    # ADR-0020). Role names are offset from TEXT_SIZE keys by one tier
    # (font_size_md == TEXT_SIZE["base"]), matching flint/ui/theme.py's Theme.
    bg: tuple[int, int, int]        = (13, 13, 26)
    fg: tuple[int, int, int]        = (232, 234, 242)
    accent: tuple[int, int, int]    = (0, 255, 204)
    muted: tuple[int, int, int]     = (78, 80, 112)
    status_bg: tuple[int, int, int] = (15, 16, 24)
    font_size_xs: int   = TEXT_SIZE["xs"]
    font_size_sm: int   = TEXT_SIZE["sm"]
    font_size_md: int   = TEXT_SIZE["base"]
    font_size_lg: int   = TEXT_SIZE["lg"]
    font_size_icon: int = TEXT_SIZE["7xl"]
    font_icon_ttf: str | None = None
    status_bar_h: int     = 18
    module_label_h: int   = 18
    padding_x: int        = 8
    padding_y: int        = 4
    carousel_arrow_w: int = 12
    value_max_w: int = 80
