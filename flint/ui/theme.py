from dataclasses import dataclass
from pixie.tokens import (
    BG_PRIMARY, TEXT_PRIMARY, CYAN_500, TEXT_MUTED, STONE_900,
    SPACE, TEXT_SIZE
)


@dataclass
class Theme:
    # Colors
    bg: tuple[int, int, int]         = BG_PRIMARY
    fg: tuple[int, int, int]         = TEXT_PRIMARY
    accent: tuple[int, int, int]     = CYAN_500
    muted: tuple[int, int, int]      = TEXT_MUTED
    status_bg: tuple[int, int, int]  = STONE_900

    # True on 1-bit e-ink panels: chrome (title bar, key-hint buttons) switches
    # to high-contrast black/white so divisions survive the mono conversion.
    eink: bool = False

    # Typography (px sizes for PIL ImageFont)
    font_size_xs: int   = TEXT_SIZE["xs"]
    font_size_sm: int   = TEXT_SIZE["sm"]
    font_size_md: int   = TEXT_SIZE["base"]
    font_size_lg: int   = TEXT_SIZE["lg"]
    font_size_icon: int = TEXT_SIZE["7xl"]
    font_icon_ttf: str | None = None

    # Spacing
    status_bar_h: int     = SPACE[4] + 2  # ~18px
    module_label_h: int   = SPACE[4] + 2  # ~18px
    padding_x: int        = SPACE[2]      # 8px
    padding_y: int        = SPACE[1]      # 4px
    carousel_arrow_w: int = SPACE[3]      # 12px
    value_max_w: int      = 80
