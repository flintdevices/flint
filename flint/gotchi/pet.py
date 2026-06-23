from __future__ import annotations
import math
from typing import Callable
from PIL import ImageDraw

_COLORS = [
    # Tier 0 — Egg (deep indigo)
    {"body": (26, 30, 56),  "eye_core": (64, 96, 192),  "eye_mid": (30, 50, 120),
     "eye_dark": (10, 12, 30), "accent": (48, 80, 160),  "trace": (18, 22, 44),
     "eye_on": (64, 96, 192), "eye_off": (10, 12, 30)},
    # Tier 1 — Chick (medium blue)
    {"body": (30, 42, 69),  "eye_core": (64, 128, 208), "eye_mid": (26, 58, 128),
     "eye_dark": (10, 16, 32), "accent": (80, 144, 220), "trace": (20, 30, 52),
     "eye_on": (64, 128, 208), "eye_off": (10, 16, 32)},
    # Tier 2 — Claude (electric blue/cyan)
    {"body": (30, 48, 80),  "eye_core": (64, 176, 255), "eye_mid": (16, 80, 160),
     "eye_dark": (8, 14, 26),  "accent": (48, 160, 220), "trace": (18, 34, 60),
     "eye_on": (64, 176, 255), "eye_off": (8, 14, 26)},
    # Tier 3 — Legend (gold/amber)
    {"body": (42, 32, 16),  "eye_core": (224, 128, 0),  "eye_mid": (128, 64, 0),
     "eye_dark": (16, 10, 2),  "accent": (192, 112, 0),  "trace": (30, 22, 8),
     "eye_on": (224, 128, 0), "eye_off": (16, 10, 2)},
]

_RED_ALERT    = (220, 40, 40)
_RED_DIM      = (60, 10, 10)
_RED_OFF      = _RED_DIM  # backward compat for old draw_eyes
_EYE_HIGHLIGHT = (220, 240, 255)

# Old robot constants — kept until Task 8 removes old drawing functions
_BW = 20
_BH = 24


def _pulse(frame: int, state: str) -> int:
    if state in ("approval", "thinking"):
        return 0
    if state == "happy":
        return 3
    return int(2 * math.sin(frame * math.pi / 16))


# Ghost body dimensions per tier (index 0 = egg, unused for ghost functions)
_GHOST_HEAD_R  = [0, 13, 16, 19]   # head ellipse radius
_GHOST_BODY_EXT = [0, 10, 14, 16]  # extra rect height below head
_GHOST_TAIL_DEPTH = [0, 12, 14, 16]  # max tail wave depth
_GHOST_TAIL_WAVES = [0,  2,  3,  3]  # number of tail lobes

_EGG_RX = 16  # egg half-width
_EGG_RY = 20  # egg half-height


def _float_dy(frame: int, state: str) -> int:
    """Vertical float offset (logical px). Positive = down."""
    if state == "approval":
        return 0
    amp = 5 if state == "happy" else 3
    return int(amp * math.sin(frame * math.pi / 16))


def _tail_phase(frame: int, state: str) -> float:
    """Phase offset for tail wave animation (radians)."""
    if state == "approval":
        return 0.0
    if state in ("happy", "working"):
        return frame * math.pi / 8
    return frame * math.pi / 16


def _wave_polygon(cx: int, base_y: int, half_w: int, depth: int,
                  n_waves: int, phase: float) -> list:
    """Return list of (x, y) points for a ghost tail polygon."""
    n_pts = n_waves * 10 + 1
    pts: list = [(cx - half_w, base_y)]
    for i in range(n_pts):
        t = i / max(n_pts - 1, 1)
        x = cx - half_w + int(t * 2 * half_w)
        wave = (1.0 - math.cos(t * n_waves * 2 * math.pi + phase)) / 2.0
        y = base_y + int(depth * wave)
        pts.append((x, y))
    pts.append((cx + half_w, base_y))
    return pts


def draw_egg(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    c = _COLORS[0]
    dy = _float_dy(frame, state)
    ey = cy + dy
    draw.ellipse([cx - _EGG_RX, ey - _EGG_RY, cx + _EGG_RX, ey + _EGG_RY], fill=c["body"])
    crack_color = _RED_ALERT if state == "approval" else c["accent"]
    crack_pts = [
        (cx - 2, ey - _EGG_RY + 4),
        (cx + 1, ey - _EGG_RY + 10),
        (cx - 3, ey - _EGG_RY + 16),
        (cx + 2, ey - _EGG_RY + 23),
    ]
    for i in range(len(crack_pts) - 1):
        draw.line([crack_pts[i], crack_pts[i + 1]], fill=crack_color, width=2)
    glow_pt = crack_pts[1]
    glow_color = _RED_ALERT if state == "approval" else c["eye_mid"]
    draw.ellipse([glow_pt[0] - 2, glow_pt[1] - 2,
                  glow_pt[0] + 2, glow_pt[1] + 2], fill=glow_color)
    if state == "approval":
        eye_color = _RED_ALERT if (frame % 6) < 3 else _RED_DIM
    else:
        eye_color = c["eye_core"]
    inner_y = ey + 2
    draw.ellipse([cx - 3, inner_y - 3, cx + 3, inner_y + 3], fill=c["eye_dark"])
    draw.ellipse([cx - 1, inner_y - 1, cx + 1, inner_y + 1], fill=eye_color)


def draw_ghost_body(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy
    hr  = _GHOST_HEAD_R[t]
    ext = _GHOST_BODY_EXT[t]
    fill = c["body"]
    draw.ellipse([cx - hr, ey - hr, cx + hr, ey + hr], fill=fill)
    draw.rectangle([cx - hr, ey, cx + hr, ey + ext], fill=fill)


def draw_ghost_tail(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy
    hr     = _GHOST_HEAD_R[t]
    ext    = _GHOST_BODY_EXT[t]
    depth  = _GHOST_TAIL_DEPTH[t]
    n_waves = _GHOST_TAIL_WAVES[t]
    phase  = _tail_phase(frame, state)
    base_y = ey + ext
    pts = _wave_polygon(cx, base_y, hr, depth, n_waves, phase)
    draw.polygon(pts, fill=c["body"])


_EYE_RINGS = [
    (0, 0, 0, 0, 0, 0),          # tier 0
    (7, 4, 0, 2, 1,   0),        # tier 1
    (11, 8, 5, 2, 1,  10),       # tier 2
    (14, 10, 7, 4, 2, 13),       # tier 3
]

_EYE2_OFFSET = (14, -14)
_EYE2_RADII  = (5, 3, 0, 2, 1, 0)


def _draw_eye_rings(draw, ex: int, ey: int,
                     r_dark: int, r_mid: int, r_accent: int, r_core: int, r_dot: int,
                     c: dict, core_color, scan_dx: int, r_ring: int) -> None:
    def _ell(r: int, fill):
        if r > 0:
            draw.ellipse([ex - r, ey - r, ex + r, ey + r], fill=fill)
    _ell(r_dark,   c["eye_dark"])
    _ell(r_mid,    c["eye_mid"])
    if r_accent > 0:
        _ell(r_accent, c["accent"])
    _ell(r_core,   core_color)
    if r_dot > 0:
        hx = ex + scan_dx - max(1, r_core // 2)
        hy = ey - max(1, r_core // 2)
        draw.ellipse([hx - r_dot, hy - r_dot, hx + r_dot, hy + r_dot], fill=_EYE_HIGHLIGHT)
    if r_ring > 0:
        dim_accent = tuple(v // 2 for v in c["accent"])
        draw.ellipse([ex - r_ring, ey - r_ring, ex + r_ring, ey + r_ring],
                     fill=None, outline=dim_accent, width=1)


def draw_eye_lens(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy
    rings = _EYE_RINGS[t]
    r_dark, r_mid, r_accent, r_core, r_dot, r_ring = rings
    if state == "approval":
        core_color = _RED_ALERT if (frame % 6) < 3 else _RED_DIM
        _draw_eye_rings(draw, cx, ey, r_dark, r_mid, r_accent, r_core, r_dot, c, core_color, 0, 0)
        return
    scan_dx = int(3 * math.sin(frame * math.pi / 12)) if state == "thinking" else 0
    if state == "working":
        core_color = c["eye_core"]
    elif (frame % 28) == 0 and state == "idle":
        core_color = c["eye_dark"]
    else:
        core_color = c["eye_core"]
    _draw_eye_rings(draw, cx, ey, r_dark, r_mid, r_accent, r_core, r_dot, c, core_color, scan_dx, r_ring)
    if t == 3:
        ox, oy = _EYE2_OFFSET
        e2x, e2y = cx + ox, ey + oy
        r2d, r2m, r2a, r2c, r2dot, _ = _EYE2_RADII
        e2_core = _RED_ALERT if state == "approval" and (frame % 6) < 3 else c["eye_core"]
        _draw_eye_rings(draw, e2x, e2y, r2d, r2m, r2a, r2c, r2dot, c, e2_core, 0, 0)


_ARM_RX = 6
_ARM_RY = 4


def draw_ghost_arms(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy
    hr  = _GHOST_HEAD_R[t]
    ext = _GHOST_BODY_EXT[t]
    arm_y = ey + ext // 2
    if state == "approval":
        left_dy = right_dy = 0
    else:
        speed = 8 if state in ("happy", "working") else 20
        left_dy  = int(3 * math.sin(frame * math.pi / speed))
        right_dy = int(3 * math.sin(frame * math.pi / speed + 0.6))
    fill = c["body"]
    lx = cx - hr - _ARM_RX
    ly = arm_y + left_dy
    draw.ellipse([lx - _ARM_RX, ly - _ARM_RY, lx + _ARM_RX, ly + _ARM_RY], fill=fill)
    rx = cx + hr + _ARM_RX
    ry = arm_y + right_dy
    draw.ellipse([rx - _ARM_RX, ry - _ARM_RY, rx + _ARM_RX, ry + _ARM_RY], fill=fill)


def draw_aura(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy
    hr = _GHOST_HEAD_R[t]
    ar = hr + 12
    if state == "happy":
        pulse = 0.5 + 0.5 * math.sin(frame * math.pi / 12)
    else:
        pulse = 0.2 + 0.15 * math.sin(frame * math.pi / 24)
    base = c["accent"]
    aura_color = tuple(max(0, int(v * pulse)) for v in base)
    draw.ellipse([cx - ar, ey - ar, cx + ar, ey + ar], fill=None, outline=aura_color, width=1)


_N_PARTICLES = 4


def draw_particles(draw, cx: int, cy: int, frame: int, state: str, tier: int = 0) -> None:
    t = min(tier, 3)
    c = _COLORS[t]
    dy = _float_dy(frame, state)
    ey = cy + dy
    hr = _GHOST_HEAD_R[t]
    orbit_r = hr + 12
    orbit_ry = int(orbit_r * 0.55)
    speed = 16.0 if state == "happy" else 32.0
    for i in range(_N_PARTICLES):
        angle = (frame / speed) * 2 * math.pi + i * (2 * math.pi / _N_PARTICLES)
        px = cx + int(orbit_r * math.cos(angle))
        py = ey + int(orbit_ry * math.sin(angle))
        pr = 2 if i % 2 == 0 else 1
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=c["accent"])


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
