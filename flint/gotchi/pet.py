from __future__ import annotations
import math
from PIL import ImageDraw

_COLORS = [
    {"body": (120, 120, 140), "eye": (200, 200, 220), "accent": (80, 80, 100)},
    {"body": (220, 190, 60),  "eye": (40,  30,  10),  "accent": (180, 140, 20)},
    {"body": (60,  140, 220), "eye": (220, 240, 255), "accent": (30,  80,  180)},
    {"body": (220, 180, 30),  "eye": (255, 255, 200), "accent": (255, 220, 80)},
]

_R = 22


def render_pet(draw: ImageDraw.ImageDraw, cx: int, cy: int, tier: int, frame: int) -> None:
    c = _COLORS[min(tier, 3)]
    pulse = math.sin(frame * math.pi / 8)

    r = _R + (2 if tier == 0 else 0)
    scale = 1.0 + 0.06 * pulse if tier == 0 else 1.0
    rx, ry = int(r * scale), int(r * (0.9 if tier < 2 else 1.0) * scale)
    draw.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=c["body"])

    if tier >= 1:
        eo = 9
        er = 3 + (1 if tier >= 3 else 0)
        for ex in (cx - eo, cx + eo):
            draw.ellipse([ex - er, cy - 6 - er, ex + er, cy - 6 + er], fill=c["eye"])

    if tier >= 2:
        ax = cx + int(6 * math.cos(frame * math.pi / 16))
        draw.line([cx, cy - ry, ax, cy - ry - 12], fill=c["accent"], width=2)
        draw.ellipse([ax - 3, cy - ry - 15, ax + 3, cy - ry - 9], fill=c["accent"])

    if tier == 3:
        for i in range(4):
            angle = (frame / 32.0) * 2 * math.pi + i * math.pi / 2
            px = cx + int((rx + 10) * math.cos(angle))
            py = cy + int((ry + 10) * math.sin(angle))
            draw.ellipse([px - 3, py - 3, px + 3, py + 3], fill=c["accent"])
