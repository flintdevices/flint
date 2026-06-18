from __future__ import annotations
import math
from typing import Callable
from PIL import ImageDraw

# Color palettes per tier: body, eye_on, eye_off, accent, trace
_COLORS = [
    {"body": (40, 44, 52),  "eye_on": (80, 200, 120),  "eye_off": (20, 60, 30),  "accent": (60, 160, 100), "trace": (30, 34, 42)},
    {"body": (44, 48, 60),  "eye_on": (80, 200, 120),  "eye_off": (20, 60, 30),  "accent": (100, 180, 140), "trace": (34, 38, 50)},
    {"body": (30, 60, 100), "eye_on": (100, 180, 255), "eye_off": (20, 40, 80),  "accent": (60, 140, 220), "trace": (20, 44, 76)},
    {"body": (60, 40, 10),  "eye_on": (255, 200, 60),  "eye_off": (80, 50, 10),  "accent": (220, 160, 20), "trace": (44, 30, 8)},
]

_RED_ALERT = (220, 40, 40)
_RED_OFF   = (60, 10, 10)

# Body dimensions
_BW = 20  # body half-width
_BH = 24  # body half-height


def _pulse(frame: int, state: str) -> int:
    if state in ("approval", "thinking"):
        return 0
    if state == "happy":
        return 3
    return int(2 * math.sin(frame * math.pi / 16))


def draw_body(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    bw, bh = _BW + dp, _BH + dp
    draw.rectangle([cx - bw, cy - bh, cx + bw, cy + bh], fill=c["body"])
    for i in range(1, 4):
        y = cy - bh + (2 * bh * i) // 4
        draw.line([cx - bw + 3, y, cx + bw - 3, y], fill=c["trace"], width=1)


def draw_antenna_basic(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    base_y = cy - _BH - dp

    if state == "approval":
        angle_deg = 0.0
    elif state == "working":
        angle_deg = 6.0 * math.sin(frame * math.pi / 8)
    else:
        angle_deg = 3.0 * math.sin(frame * math.pi / 16)

    angle = math.radians(angle_deg)
    length = 12
    tip_x = cx + int(length * math.sin(angle))
    tip_y = base_y - int(length * math.cos(angle))
    draw.line([cx, base_y, tip_x, tip_y], fill=c["accent"], width=2)
    draw.ellipse([tip_x - 2, tip_y - 2, tip_x + 2, tip_y + 2], fill=c["accent"])


def draw_eyes(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]

    if state == "approval":
        color = _RED_ALERT if (frame % 6) < 3 else _RED_OFF
    elif state == "working":
        color = c["eye_on"] if (frame % 4) < 2 else c["eye_off"]
    elif state == "thinking":
        color = c["eye_on"] if (frame % 40) < 2 else c["eye_off"]
    else:  # idle, happy
        color = c["eye_off"] if (frame % 28) == 0 else c["eye_on"]

    eo = 7
    ey = cy - 8
    ew, eh = 4, 3
    for ex in (cx - eo, cx + eo):
        draw.rectangle([ex - ew, ey - eh, ex + ew, ey + eh], fill=color)

    if state == "happy":
        draw.arc([cx - 6, ey + 4, cx + 6, ey + 10], start=0, end=180, fill=c["eye_on"], width=1)


def draw_antenna_pair(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    base_y = cy - _BH - dp

    if state == "approval":
        left_angle = math.radians(-20)
        right_angle = math.radians(20)
    elif state == "working":
        left_angle = math.radians(-3 + 6 * math.sin(frame * math.pi / 8))
        right_angle = math.radians(3 + 6 * math.sin(frame * math.pi / 8 + 0.5))
    elif state == "thinking":
        left_angle = math.radians(-2 * math.sin(frame * math.pi / 32))
        right_angle = math.radians(3 * math.sin(frame * math.pi / 64))
    else:
        left_angle = math.radians(-3 * math.sin(frame * math.pi / 16))
        right_angle = math.radians(3 * math.sin(frame * math.pi / 16 + 0.8))

    length = 12
    for base_x, angle, with_ball in ((cx - 6, left_angle, True), (cx + 6, right_angle, False)):
        tip_x = base_x + int(length * math.sin(angle))
        tip_y = base_y - int(length * math.cos(angle))
        draw.line([base_x, base_y, tip_x, tip_y], fill=c["accent"], width=2)
        if with_ball:
            draw.ellipse([tip_x - 2, tip_y - 2, tip_x + 2, tip_y + 2], fill=c["accent"])
        else:
            tip2_x = tip_x + int(4 * math.sin(angle + 0.4))
            tip2_y = tip_y - int(4 * math.cos(angle + 0.4))
            draw.line([tip_x, tip_y, tip2_x, tip2_y], fill=c["accent"], width=1)


def draw_arms(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    arm_y = cy - 4
    arm_len = 10
    lx = cx - _BW - dp
    rx = cx + _BW + dp

    if state == "thinking":
        draw.line([lx, arm_y, lx - 6, arm_y - arm_len], fill=c["accent"], width=2)
        draw.ellipse([lx - 8, arm_y - arm_len - 2, lx - 4, arm_y - arm_len + 2], fill=c["accent"])
    else:
        draw.line([lx, arm_y, lx - arm_len, arm_y + 4], fill=c["accent"], width=2)
        draw.ellipse([lx - arm_len - 2, arm_y + 2, lx - arm_len + 2, arm_y + 6], fill=c["accent"])

    if state == "working":
        bob = int(4 * math.sin(frame * math.pi / 4))
        draw.line([rx, arm_y, rx + arm_len, arm_y + bob], fill=c["accent"], width=2)
        draw.ellipse([rx + arm_len - 2, arm_y + bob - 2, rx + arm_len + 2, arm_y + bob + 2], fill=c["accent"])
    else:
        draw.line([rx, arm_y, rx + arm_len, arm_y + 4], fill=c["accent"], width=2)
        draw.ellipse([rx + arm_len - 2, arm_y + 2, rx + arm_len + 2, arm_y + 6], fill=c["accent"])


def draw_armor(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[min(tier, 3)]
    dp = _pulse(frame, state)
    bw, bh = _BW + dp, _BH + dp

    if state == "approval":
        plate_color = _RED_ALERT if (frame % 6) < 3 else _RED_OFF
    else:
        plate_color = c["accent"]

    draw.rectangle([cx - bw - 5, cy - bh + 4, cx - bw - 1, cy + bh - 4], fill=plate_color)
    draw.rectangle([cx + bw + 1, cy - bh + 4, cx + bw + 5, cy + bh - 4], fill=plate_color)

    if state == "happy":
        orbit_r = bw + 10
        for i in range(4):
            angle = (frame / 32.0) * 2 * math.pi + i * math.pi / 2
            px = cx + int(orbit_r * math.cos(angle))
            py = cy + int((orbit_r * 0.5) * math.sin(angle))
            draw.ellipse([px - 2, py - 2, px + 2, py + 2], fill=c["eye_on"])


def _make_part(fn: Callable, tier: int) -> Callable:
    def _wrapped(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str) -> None:
        fn(draw, cx, cy, frame, state, tier=tier)
    return _wrapped


def _parts_for(tier: int) -> list[Callable]:
    t = min(tier, 3)
    if t >= 3:
        base = [draw_body, draw_antenna_pair, draw_eyes, draw_arms, draw_armor]
    elif t >= 2:
        base = [draw_body, draw_antenna_pair, draw_eyes, draw_arms]
    elif t >= 1:
        base = [draw_body, draw_antenna_basic, draw_eyes]
    else:
        base = [draw_body, draw_antenna_basic]
    return [_make_part(fn, t) for fn in base]


def render_pet(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    tier: int,
    frame: int,
    state: str = "idle",
) -> None:
    for part in _parts_for(tier):
        part(draw, cx, cy, frame, state)
