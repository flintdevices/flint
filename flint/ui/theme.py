from dataclasses import dataclass


@dataclass
class Theme:
    # Colors
    bg: tuple[int, int, int]         = (0, 0, 0)
    fg: tuple[int, int, int]         = (220, 220, 220)
    accent: tuple[int, int, int]     = (255, 255, 100)
    muted: tuple[int, int, int]      = (120, 120, 120)
    status_bg: tuple[int, int, int]  = (20, 20, 20)

    # Typography (px sizes for PIL ImageFont)
    font_size_sm: int = 10
    font_size_md: int = 12
    font_size_lg: int = 16
    font_size_icon: int = 36

    # Spacing
    status_bar_h: int     = 14
    module_label_h: int   = 18
    padding_x: int        = 8
    padding_y: int        = 4
    carousel_arrow_w: int = 12
