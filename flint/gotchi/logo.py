from __future__ import annotations
import math
from PIL import ImageDraw

# ── Palette ──────────────────────────────────────────────────────────
_WHITE    = (255, 255, 255)
_BODY     = (33, 38, 46)

# Stone facets: cool charcoal/slate poly-art, light source upper-left.
# Ordered dark → light; assign by facet orientation.
_S_VDARK  = (26, 31, 38)
_S_DARK   = (40, 46, 55)
_S_MID1   = (55, 63, 74)
_S_MID2   = (70, 79, 92)
_S_MID3   = (86, 96, 110)
_S_LITE1  = (104, 115, 131)
_S_LITE2  = (126, 138, 156)
_S_LITE3  = (150, 162, 180)   # brightest top-left edge catch

# Facet seam lines — subtle darker creases between faces for the cut-gem read
_SEAM     = (40, 46, 54)

# Cyan glow (cracks + eye), cool → hot
_C_HALO   = (0,  60,  80)
_C_GLOW   = (0, 140, 165)
_C_BRIGHT = (10, 205, 226)
_C_HOT    = (120, 244, 255)

# Eye
_E_IRIS1  = (0,  84, 108)
_E_IRIS2  = (0, 158, 186)
_E_IRIS3  = (24, 214, 236)
_E_PUPIL  = (4, 7, 11)
_E_SPEC   = (220, 248, 255)

_DARK_EDGE = (52, 59, 70)

# ── Blink timing (20 fps) ─────────────────────────────────────────────
_FPS    = 20
_PERIOD = _FPS * 3    # blink every 3 s
_CLOSE  = 2           # frames to close lid
_OPEN   = 6           # frames to open lid

# ── Arrowhead silhouette ─────────────────────────────────────────────
# Broad flint spearhead: rounded apex, convex shoulders, two lower barbs
# flanking a central basal notch. Clockwise from the top point.
_O = [
    (0,   -49),   # 0  apex (rounded)
    (7,   -41),   # 1
    (15,  -27),   # 2
    (23,  -10),   # 3  right shoulder
    (27,    5),   # 4  widest (lower)
    (25,   17),   # 5
    (21,   27),   # 6  right barb root
    (23,   35),   # 7  right barb tip (subtle)
    (14,   32),   # 8  barb notch
    (11,   42),   # 9  right foot
    (0,    37),   # 10 central basal notch (shallow)
    (-11,  42),   # 11 left foot
    (-14,  32),   # 12 barb notch
    (-23,  35),   # 13 left barb tip
    (-21,  27),   # 14 left barb root
    (-25,  17),   # 15
    (-27,    5),  # 16
    (-23, -10),   # 17 left shoulder
    (-15, -27),   # 18
    (-7,  -41),   # 19
]

# Interior nodes used to triangulate the face
_A  = (0, -32)    # upper spine, below apex
_B  = (0, -10)    # mid spine, top of eye/crack zone
_Cc = (0, 6)      # centre
_ER = (16, 4)     # right of eye, upper
_EL = (-16, 4)    # left of eye, upper
_RB = (16, 24)    # right, below eye
_LB = (-16, 24)   # left, below eye
_SB = (0, 24)     # spine below eye socket

# ── Stone facets (poly-art) ──────────────────────────────────────────
# Light from upper-left: left/upper faces lighter, right/lower faces darker.
_FACETS: list[tuple[list[tuple[int, int]], tuple[int, int, int]]] = [
    # Apex
    ([_O[0], _A, _O[19]],            _S_LITE3),   # apex left — brightest catch
    ([_O[0], _O[1], _A],             _S_MID3),    # apex right
    # Upper flanks
    ([_O[19], _A, _B, _O[18]],       _S_LITE2),   # upper-left
    ([_O[1], _O[2], _B, _A],         _S_MID2),    # upper-right
    # Shoulders
    ([_O[18], _B, _EL, _O[17]],      _S_LITE2),   # left shoulder upper
    ([_O[17], _EL, _LB, _O[16]],     _S_LITE1),   # left shoulder lower
    ([_O[2], _O[3], _ER, _B],        _S_MID2),    # right shoulder upper
    ([_O[3], _O[4], _RB, _ER],       _S_MID1),    # right shoulder lower
    # Centre, above the eye
    ([_B, _EL, _Cc],                 _S_MID3),    # centre-left
    ([_B, _Cc, _ER],                 _S_MID2),    # centre-right
    # Eye socket — dark hollow
    ([_EL, _Cc, _ER, _RB, _SB, _LB], _S_VDARK),
    # Lower sides
    ([_O[16], _LB, _O[15]],          _S_MID2),    # left side
    ([_O[15], _LB, _O[14]],          _S_MID1),
    ([_O[4], _RB, _O[5]],            _S_DARK),    # right side
    ([_O[5], _RB, _O[6]],            _S_DARK),
    # Barbs + feet (lower third recedes — darker, unified mass)
    ([_LB, _O[14], _O[12]],          _S_MID1),    # left barb inner
    ([_O[14], _O[13], _O[12]],       _S_DARK),    # left barb tip
    ([_LB, _O[12], _O[11], _O[10], _SB], _S_MID1),  # left base
    ([_RB, _O[6], _O[8]],            _S_DARK),    # right barb inner
    ([_O[6], _O[7], _O[8]],          _S_DARK),    # right barb tip
    ([_RB, _O[8], _O[9], _O[10], _SB], _S_DARK),  # right base
]

# Seams: a few interior edges drawn faintly to sharpen the facet read
_SEAMS: list[tuple[tuple[int, int], tuple[int, int]]] = [
    (_O[0], _A), (_A, _B), (_B, _Cc),
    (_O[19], _A), (_O[1], _A),
    (_O[18], _B), (_O[2], _B),
    (_O[17], _EL), (_O[3], _ER),
    (_EL, _LB), (_ER, _RB),
    (_LB, _O[12]), (_RB, _O[8]),
    (_SB, _O[10]),
]

# ── Cracks (branching glowing fissure network, upper centre) ─────────
_CRACKS: list[list[tuple[int, int]]] = [
    [(0, -40), (3, -30), (-1, -20), (1, -10)],   # central trunk, apex → eye
    [(3, -30), (12, -23), (18, -17)],            # upper-right branch
    [(3, -30), (-9, -25), (-15, -19)],           # upper-left branch
    [(-1, -20), (-10, -16), (-16, -11)],         # left-mid branch
    [(1, -10), (10, -7), (16, -3)],              # right-mid branch
    [(1, -10), (-7, -6), (-12, -2)],             # left-lower branch
    [(18, -17), (22, -20)],                      # right twig
    [(-15, -19), (-19, -23)],                    # left twig
    [(-16, -11), (-19, -8)],                     # left-mid twig
]

# Tiny hot specks at crack junctions (rel coords) — subtle, not beads
_CRACK_NODES = [(3, -30), (-1, -20), (1, -10)]

# ── Eye ──────────────────────────────────────────────────────────────
_EYE_DX = 3
_EYE_DY = 11
_EYE_RX = 13
_EYE_RY = 8


def _almond(cx: int, cy: int, rx: int, ry: int) -> list[tuple[int, int]]:
    """Octagonal approximation of an almond (cat-eye) shape."""
    r = 0.60
    return [
        (cx,              cy - ry),
        (cx + int(rx * r), cy - int(ry * 0.30)),
        (cx + rx,         cy),
        (cx + int(rx * r), cy + int(ry * 0.30)),
        (cx,              cy + ry),
        (cx - int(rx * r), cy + int(ry * 0.30)),
        (cx - rx,         cy),
        (cx - int(rx * r), cy - int(ry * 0.30)),
    ]


def _lid_t(frame: int) -> float:
    """Eyelid coverage fraction: 0.0 = open, 1.0 = fully closed."""
    phase = frame % _PERIOD
    if phase < _CLOSE:
        return phase / _CLOSE
    if phase < _CLOSE + _OPEN:
        return 1.0 - (phase - _CLOSE) / _OPEN
    return 0.0


def draw_flint_logo(draw: ImageDraw.ImageDraw, cx: int, cy: int, frame: int) -> None:
    """Draw the Flint arrowhead logo centred at (cx, cy) for the given frame."""
    pts = [(cx + dx, cy + dy) for dx, dy in _O]

    # 1. White sticker rim — drawn wide first; body + facets cover the inside,
    #    leaving an even outer ring (the die-cut sticker signature).
    draw.polygon(pts, fill=_WHITE, outline=_WHITE, width=9)

    # 2. Stone body base (inset so the white rim survives)
    draw.polygon(pts, fill=_BODY)

    # 3. Poly-art stone facets
    for rel_pts, fill in _FACETS:
        fpts = [(cx + dx, cy + dy) for dx, dy in rel_pts]
        draw.polygon(fpts, fill=fill)

    # 3b. Faint facet seams for the cut-gem read
    for (ax, ay), (bx, by) in _SEAMS:
        draw.line([(cx + ax, cy + ay), (cx + bx, cy + by)], fill=_SEAM, width=1)

    # 4. Crack glow: four passes, outermost halo → hottest core
    for crack in _CRACKS:
        draw.line([(cx + dx, cy + dy) for dx, dy in crack], fill=_C_HALO,   width=4, joint="curve")
    for crack in _CRACKS:
        draw.line([(cx + dx, cy + dy) for dx, dy in crack], fill=_C_GLOW,   width=3, joint="curve")
    for crack in _CRACKS:
        draw.line([(cx + dx, cy + dy) for dx, dy in crack], fill=_C_BRIGHT, width=2, joint="curve")
    for crack in _CRACKS:
        draw.line([(cx + dx, cy + dy) for dx, dy in crack], fill=_C_HOT,    width=1, joint="curve")

    # Tiny hot specks at key crack junctions (1px highlight, not beads)
    for ndx, ndy in _CRACK_NODES:
        nx, ny = cx + ndx, cy + ndy
        draw.ellipse([nx - 1, ny - 1, nx + 1, ny + 1], fill=_C_HOT)

    # 5. Eye
    ex, ey = cx + _EYE_DX, cy + _EYE_DY
    rx, ry = _EYE_RX, _EYE_RY

    # Ambient glow behind the eye (concentric, cool → warm)
    draw.ellipse([ex - rx - 8, ey - ry - 6, ex + rx + 8, ey + ry + 6], fill=_C_HALO)
    draw.ellipse([ex - rx - 4, ey - ry - 3, ex + rx + 4, ey + ry + 3], fill=_E_IRIS1)

    # Almond (cat-eye) iris layers, outer → inner
    draw.polygon(_almond(ex, ey, rx,     ry),     fill=_E_IRIS2)
    draw.polygon(_almond(ex, ey, rx - 3, ry - 2), fill=_E_IRIS3)
    draw.polygon(_almond(ex, ey, rx - 6, ry - 3), fill=_C_HOT)

    # Vertical slit pupil
    sw, sh = 2, ry - 1
    draw.ellipse([ex - sw, ey - sh, ex + sw, ey + sh], fill=_E_PUPIL)

    # Specular highlight
    draw.ellipse([ex + 3, ey - 5, ex + 7, ey - 1], fill=_E_SPEC)

    # Eye rim
    draw.polygon(_almond(ex, ey, rx, ry), outline=_C_BRIGHT, width=1)

    # 6. Eyelid blink (horizontal scan clipped to almond)
    lid = _lid_t(frame)
    if lid > 0:
        lid_h = int(2 * ry * lid)
        for row in range(ey - ry, ey - ry + lid_h + 1):
            dy_norm = (row - ey) / ry
            if abs(dy_norm) > 1:
                continue
            half_w = int(rx * math.sqrt(max(0.0, 1.0 - dy_norm ** 2)))
            if half_w > 0:
                draw.line([(ex - half_w, row), (ex + half_w, row)], fill=_S_VDARK)

    # 7. Final body outline (crisp inner edge against the white rim)
    draw.polygon(pts, outline=_DARK_EDGE, width=1)
