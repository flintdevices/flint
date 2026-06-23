from __future__ import annotations
import math
from typing import Callable
from PIL import ImageDraw

_COLORS = [
    {"body": (26, 30, 56),  "eye_core": (64, 96, 192),  "eye_mid": (30, 50, 120),
     "eye_dark": (10, 12, 30), "accent": (48, 80, 160)},
    {"body": (30, 42, 69),  "eye_core": (64, 128, 208), "eye_mid": (26, 58, 128),
     "eye_dark": (10, 16, 32), "accent": (80, 144, 220)},
    {"body": (30, 48, 80),  "eye_core": (64, 176, 255), "eye_mid": (16, 80, 160),
     "eye_dark": (8, 14, 26),  "accent": (48, 160, 220)},
    {"body": (42, 32, 16),  "eye_core": (224, 128, 0),  "eye_mid": (128, 64, 0),
     "eye_dark": (16, 10, 2),  "accent": (192, 112, 0)},
]

_RED_ALERT    = (220, 40, 40)
_RED_DIM      = (60, 10, 10)
_EYE_HIGHLIGHT = (220, 240, 255)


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

def _make_part(fn: Callable, tier: int) -> Callable:
    def _wrapped(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int, state: str) -> None:
        fn(draw, cx, cy, frame, state, tier=tier)
    return _wrapped


def _parts_for(tier: int) -> list[Callable]:
    t = min(tier, 3)
    if t == 0:
        base = [draw_egg]
    elif t == 1:
        base = [draw_ghost_tail, draw_ghost_body, draw_eye_lens]
    elif t == 2:
        base = [draw_ghost_tail, draw_ghost_body, draw_ghost_arms, draw_eye_lens]
    else:
        base = [draw_aura, draw_ghost_tail, draw_ghost_body,
                draw_ghost_arms, draw_eye_lens, draw_particles]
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
