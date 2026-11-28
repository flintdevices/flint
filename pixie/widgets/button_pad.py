from __future__ import annotations
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from pixie.font import load_font
from pixie.tokens import (
    BG_ELEVATED, BG_PRIMARY, CYAN_500, STONE_500, TEXT_INVERSE, TEXT_MUTED,
    TEXT_PRIMARY, TEXT_SIZE,
)

if TYPE_CHECKING:
    from PIL import Image
    from pixie.render_target import RenderTarget

GLYPHS = (
    "power", "mute", "up", "down", "plus", "minus", "play", "pause", "stop", "next",
    "prev", "ff", "rew", "eject", "ok", "input", "menu", "exit", "mode", "rotate",
    "timer", "dot", "text",
)


@dataclass(frozen=True)
class PadButton:
    """One key of the pad. ``key`` is the value handed back to the caller."""
    key: str
    label: str
    glyph: str = "text"
    col: int = 0
    row: int = 0
    color: tuple[int, int, int] | None = None   # dot glyph / tint (e.g. LED colour buttons)


def _tri(draw: Any, pts: list[tuple[float, float]], fill: Any) -> None:
    """Filled triangle by scanlines (RenderTarget has no polygon)."""
    ys = [p[1] for p in pts]
    for y in range(round(min(ys)), round(max(ys)) + 1):
        xs = []
        for i in range(3):
            (x1, y1), (x2, y2) = pts[i], pts[(i + 1) % 3]
            if y1 == y2:
                if y == round(y1):
                    xs += [x1, x2]
            elif min(y1, y2) <= y <= max(y1, y2):
                xs.append(x1 + (y - y1) * (x2 - x1) / (y2 - y1))
        if xs:
            draw.line([(round(min(xs)), y), (round(max(xs)), y)], fill=fill)


def draw_glyph(draw: Any, name: str, cx: int, cy: int, r: int, fill: Any, bg: Any) -> None:
    """Draw a pictogram of half-size ``r`` centred on (cx, cy)."""
    s = max(3, r)
    if name == "power":
        draw.ellipse([(cx - s, cy - s), (cx + s, cy + s)], outline=fill, width=2)
        draw.rectangle([(cx - 1, cy - s - 2), (cx + 1, cy - 1)], fill=bg)   # gap in the ring
        draw.line([(cx, cy - s - 1), (cx, cy - 1)], fill=fill, width=2)
    elif name == "mute":
        draw.rectangle([(cx - s, cy - s // 2), (cx - s // 3, cy + s // 2)], fill=fill)
        _tri(draw, [(cx - s // 3, cy - s // 2), (cx + s // 3, cy - s), (cx + s // 3, cy + s)], fill)
        draw.line([(cx + s // 2 + 1, cy - s // 2), (cx + s + 1, cy + s // 2)], fill=fill)
        draw.line([(cx + s // 2 + 1, cy + s // 2), (cx + s + 1, cy - s // 2)], fill=fill)
    elif name in ("up", "down"):
        d = -1 if name == "up" else 1
        draw.line([(cx - s, cy - d * s // 2), (cx, cy + d * s // 2), (cx + s, cy - d * s // 2)],
                  fill=fill, width=2)
    elif name in ("plus", "minus"):
        draw.line([(cx - s, cy), (cx + s, cy)], fill=fill, width=2)
        if name == "plus":
            draw.line([(cx, cy - s), (cx, cy + s)], fill=fill, width=2)
    elif name == "play":
        _tri(draw, [(cx - s // 2, cy - s), (cx - s // 2, cy + s), (cx + s, cy)], fill)
    elif name == "pause":
        draw.rectangle([(cx - s, cy - s), (cx - 2, cy + s)], fill=fill)
        draw.rectangle([(cx + 2, cy - s), (cx + s, cy + s)], fill=fill)
    elif name == "stop":
        draw.rectangle([(cx - s, cy - s), (cx + s, cy + s)], fill=fill)
    elif name in ("next", "prev", "ff", "rew"):
        d = 1 if name in ("next", "ff") else -1
        for off in (-s // 2, s // 2) if name in ("ff", "rew") else (0,):
            _tri(draw, [(cx + off - d * s // 2, cy - s), (cx + off - d * s // 2, cy + s),
                        (cx + off + d * s // 2, cy)], fill)
        if name in ("next", "prev"):
            draw.line([(cx + d * s, cy - s), (cx + d * s, cy + s)], fill=fill, width=2)
    elif name == "eject":
        _tri(draw, [(cx - s, cy), (cx + s, cy), (cx, cy - s)], fill)
        draw.rectangle([(cx - s, cy + 2), (cx + s, cy + s)], fill=fill)
    elif name == "ok":
        draw.ellipse([(cx - s, cy - s), (cx + s, cy + s)], outline=fill, width=2)
        draw.ellipse([(cx - 2, cy - 2), (cx + 2, cy + 2)], fill=fill)
    elif name == "input":
        draw.line([(cx - s, cy), (cx + s // 2, cy)], fill=fill, width=2)
        _tri(draw, [(cx + s // 2, cy - s // 2), (cx + s // 2, cy + s // 2), (cx + s, cy)], fill)
        draw.rectangle([(cx - s, cy - s), (cx + s, cy + s)], outline=fill)
    elif name == "menu":
        for dy in (-s // 2 - 1, 0, s // 2 + 1):
            draw.line([(cx - s, cy + dy), (cx + s, cy + dy)], fill=fill, width=2)
    elif name == "exit":
        draw.line([(cx - s, cy - s), (cx + s, cy + s)], fill=fill, width=2)
        draw.line([(cx - s, cy + s), (cx + s, cy - s)], fill=fill, width=2)
    elif name == "mode":
        draw.ellipse([(cx - s, cy - s), (cx + s, cy + s)], outline=fill, width=2)
        draw.line([(cx, cy), (cx + s - 1, cy - s // 2)], fill=fill, width=2)
    elif name == "rotate":
        draw.ellipse([(cx - s, cy - s), (cx + s, cy + s)], outline=fill, width=2)
        draw.rectangle([(cx, cy - s - 1), (cx + s + 1, cy - s // 2)], fill=bg)
        _tri(draw, [(cx - 1, cy - s - 3), (cx - 1, cy - s + 3), (cx + 4, cy - s)], fill)
    elif name == "timer":
        draw.ellipse([(cx - s, cy - s + 1), (cx + s, cy + s + 1)], outline=fill, width=2)
        draw.line([(cx, cy + 1), (cx, cy - s // 2 + 1)], fill=fill)
        draw.line([(cx, cy + 1), (cx + s // 2, cy + 1)], fill=fill)
    elif name == "dot":
        draw.ellipse([(cx - s, cy - s), (cx + s, cy + s)], fill=fill)


@dataclass
class ButtonPad:
    """Remote-control style grid of labelled pictogram keys with 2-D focus.

    Keys sit on a (col,row) grid; ``move()`` jumps to the nearest key in the
    pressed direction so sparse layouts (a missing cell) stay navigable.
    ``active`` marks the key whose action is running (drawn filled).
    """

    buttons: list[PadButton] = field(default_factory=list)
    focus: str | None = None
    active: str | None = None
    title: str = ""

    def __post_init__(self) -> None:
        if self.focus is None and self.buttons:
            self.focus = self.buttons[0].key

    @property
    def focused(self) -> PadButton | None:
        return next((b for b in self.buttons if b.key == self.focus), None)

    def move(self, key: str) -> None:
        cur = self.focused
        if cur is None or key not in ("UP", "DOWN", "LEFT", "RIGHT"):
            return
        dc, dr = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}[key]
        best, best_cost = None, None
        for b in self.buttons:
            ahead = (b.col - cur.col) * dc + (b.row - cur.row) * dr
            if b is cur or ahead <= 0:
                continue
            side = abs((b.col - cur.col) * dr) + abs((b.row - cur.row) * dc)
            cost = ahead + side * 3
            if best_cost is None or cost < best_cost:
                best, best_cost = b, cost
        if best is not None:
            self.focus = best.key

    def render(
        self,
        draw: "RenderTarget",
        img: "Image.Image",
        rect: tuple[int, int, int, int],
        accent: tuple[int, int, int] = CYAN_500,
    ) -> None:
        if not self.buttons:
            return
        x, y, w, h = rect
        cols = max(b.col for b in self.buttons) + 1
        rows = max(b.row for b in self.buttons) + 1
        font = load_font(TEXT_SIZE["xs"])
        if self.title:
            draw.text((x + 2, y), self.title, fill=TEXT_PRIMARY, font=load_font(TEXT_SIZE["sm"]))
            y += TEXT_SIZE["sm"] + 4
            h -= TEXT_SIZE["sm"] + 4
        gap = 3
        cw, ch = (w - gap * (cols - 1)) // cols, (h - gap * (rows - 1)) // rows
        for b in self.buttons:
            bx, by = x + b.col * (cw + gap), y + b.row * (ch + gap)
            focused, active = b.key == self.focus, b.key == self.active
            fill = accent if active else (BG_ELEVATED if focused else BG_PRIMARY)
            edge = accent if focused or active else STONE_500
            draw.rounded_rectangle([(bx, by), (bx + cw - 1, by + ch - 1)], radius=3,
                                   fill=fill, outline=edge, width=2 if focused else 1)
            ink = TEXT_INVERSE if active else (b.color or (accent if focused else TEXT_PRIMARY))
            show_label = bool(b.label) and ch >= 30
            gy = by + (ch - (TEXT_SIZE["xs"] + 2 if show_label else 0)) // 2
            draw_glyph(draw, b.glyph, bx + cw // 2, gy, max(3, min(cw, ch) // 5), ink, fill)
            if b.glyph == "text":
                lw = int(draw.textlength(b.label, font=font))
                draw.text((bx + (cw - lw) // 2, by + (ch - TEXT_SIZE["xs"]) // 2), b.label,
                          fill=ink, font=font)
            elif show_label:
                lw = int(draw.textlength(b.label, font=font))
                draw.text((bx + (cw - lw) // 2, by + ch - TEXT_SIZE["xs"] - 3), b.label,
                          fill=TEXT_INVERSE if active else (TEXT_PRIMARY if focused else TEXT_MUTED),
                          font=font)
