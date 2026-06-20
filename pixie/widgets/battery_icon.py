from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pixie.tokens import ERROR, STONE_500, STONE_600, STONE_700, STONE_800, SUCCESS, WARNING

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget


def _charge_color(percent: int, charging: bool) -> tuple[int, int, int]:
    if charging or percent > 60:
        return SUCCESS
    if percent > 20:
        return WARNING
    return ERROR


@dataclass
class BatteryIcon:
    """Horizontal battery icon with a proportional charge-level fill.

    ``percent`` may be −1 to indicate an unavailable reading, in which case
    the body is drawn empty.  When ``charging`` is True a cross is overlaid
    and the fill colour becomes green regardless of the level.
    """

    percent: int = -1
    charging: bool = False

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
    ) -> None:
        x, y, w, h = rect
        term_w = max(3, w // 10)
        term_h = max(4, h * 2 // 5)
        body_w = w - term_w
        term_y = y + (h - term_h) // 2

        # Terminal bump (positive pole)
        draw.rectangle(
            [(x + body_w, term_y), (x + w - 1, term_y + term_h - 1)],
            fill=STONE_600,
        )

        # Body outline
        draw.rectangle(
            [(x, y), (x + body_w - 1, y + h - 1)],
            fill=STONE_800,
            outline=STONE_500,
            width=1,
        )

        # Charge fill
        if self.percent >= 0:
            pad = 2
            max_fw = body_w - 2 * pad - 2
            fw = max(0, int(max_fw * min(self.percent, 100) / 100))
            if fw > 0:
                draw.rectangle(
                    [(x + pad + 1, y + pad), (x + pad + fw, y + h - pad - 1)],
                    fill=_charge_color(self.percent, self.charging),
                )

        # Charging cross overlay
        if self.charging:
            mx = x + body_w // 2
            my = y + h // 2
            draw.line([(mx, my - 3), (mx, my + 3)], fill=STONE_700, width=1)
            draw.line([(mx - 3, my), (mx + 3, my)], fill=STONE_700, width=1)
