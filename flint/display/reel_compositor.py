"""Reel video compositor — all PIL-heavy composition for capture_reel.py lives here.

Isolated here so tools/scripts/capture_reel.py does not import PIL directly
(draw-guard rule: no PIL imports in tools/).
"""
from __future__ import annotations

import io
import math
import subprocess
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

from flint.display.theme import VOID, BG_PRIMARY, CYAN_500, TEXT_PRIMARY
from pixie.font import BASIC_LAYOUT

# ---------------------------------------------------------------------------
# Reel constants (shared between compositor functions)
# ---------------------------------------------------------------------------

CANVAS_W = 2160   # portrait 9:16 at 4K
CANVAS_H = 3840

LAND_W = CANVAS_H   # 3840 (landscape sub-canvas width)
LAND_H = CANVAS_W   # 2160 (landscape sub-canvas height)

# The emulator renders at EMULATOR_SCALE=2 (640×340). The WebSocket multiplies
# by SCALE on top of that, so the received JPEG is 320*2*SCALE × 170*2*SCALE.
# We want the final JPEG to be LAND_W×(≤LAND_H) = 3840×2040, so SCALE=6.
EMULATOR_SCALE = 2
SCALE  = 6
DISP_W = 320 * EMULATOR_SCALE * SCALE   # 3840
DISP_H = 170 * EMULATOR_SCALE * SCALE   # 2040

WATERMARK_COLOR: tuple[int, int, int, int] = (255, 255, 255, 64)   # white 25% alpha
TRANSITION_FRAMES = 8

FONT_PATHS = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
]


# ---------------------------------------------------------------------------
# Font helpers
# ---------------------------------------------------------------------------

def load_font(px: int) -> Any:
    for path in FONT_PATHS:
        try:
            # BASIC layout: no raqm ligature substitution — see pixie.font.BASIC_LAYOUT.
            return ImageFont.truetype(path, px, layout_engine=BASIC_LAYOUT)
        except Exception:
            pass
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Canvas helpers
# ---------------------------------------------------------------------------

def gradient_bg() -> Image.Image:
    """CANVAS_W×CANVAS_H gradient: VOID top/bottom, BG_PRIMARY centre."""
    img = Image.new("RGB", (CANVAS_W, CANVAS_H), VOID)
    d = ImageDraw.Draw(img)
    mid = CANVAS_H // 2
    for y in range(CANVAS_H):
        t = 1.0 - abs(y - mid) / mid
        r = round(VOID[0] + (BG_PRIMARY[0] - VOID[0]) * t)
        g = round(VOID[1] + (BG_PRIMARY[1] - VOID[1]) * t)
        b = round(VOID[2] + (BG_PRIMARY[2] - VOID[2]) * t)
        d.line([(0, y), (CANVAS_W, y)], fill=(r, g, b))
    return img


_CACHED_BG: Image.Image | None = None


def bg() -> Image.Image:
    global _CACHED_BG
    if _CACHED_BG is None:
        _CACHED_BG = gradient_bg()
    return _CACHED_BG.copy()


def add_watermark(img: Image.Image, rotated: bool = False) -> None:
    """Draw '@marivaaldo' centred, white 25% alpha, in-place."""
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    font = load_font(140 if rotated else 100)
    text = "@marivaaldo"
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if rotated:
        txt_img = Image.new("RGBA", (int(tw) + 4, int(th) + 4), (0, 0, 0, 0))
        td = ImageDraw.Draw(txt_img)
        td.text((2, 2), text, font=font, fill=WATERMARK_COLOR)
        txt_rot = txt_img.rotate(90, expand=True)
        px = (img.width - txt_rot.width) // 2
        py = (img.height - txt_rot.height) // 2
        overlay.alpha_composite(txt_rot, (px, py))
    else:
        x = (img.width - tw) // 2
        y = (img.height - th) // 2
        d.text((x, y), text, font=font, fill=WATERMARK_COLOR)
    rgba_base = img.convert("RGBA")
    rgba_base.alpha_composite(overlay)
    img.paste(rgba_base.convert("RGB"))


BORDER_PX = 6   # border thickness in landscape pixels


def compose_scene_frame(jpeg: bytes, label: str) -> Image.Image:
    """Compose a pre-scaled flint JPEG frame on the portrait canvas."""
    canvas = bg()
    disp = Image.open(io.BytesIO(jpeg)).convert("RGB")
    landscape = Image.new("RGB", (LAND_W, LAND_H), VOID)
    lx = (LAND_W - DISP_W) // 2
    ly = (LAND_H - DISP_H) // 2
    landscape.paste(disp, (lx, ly))
    ld = ImageDraw.Draw(landscape)

    # Border around the display area
    border = BORDER_PX
    ld.rectangle(
        [lx - border, ly - border, lx + DISP_W + border - 1, ly + DISP_H + border - 1],
        outline=CYAN_500,
        width=border,
    )

    font_label = load_font(56)
    margin = 48
    ld.text(
        (LAND_W - margin, LAND_H - margin),
        label,
        font=font_label,
        fill=CYAN_500,
        anchor="rb",
    )

    add_watermark(landscape, rotated=False)
    portrait = landscape.rotate(90, expand=True)
    canvas.paste(portrait, (0, 0))
    return canvas


def phone_icon(
    d: ImageDraw.ImageDraw, cx: int, cy: int, angle: float, size: int = 120
) -> None:
    w = size // 2
    h = size
    corners = [(-w // 2, -h // 2), (w // 2, -h // 2), (w // 2, h // 2), (-w // 2, h // 2)]
    rad = math.radians(angle)
    cos_a, sin_a = math.cos(rad), math.sin(rad)

    def rot(x: int, y: int) -> tuple[int, int]:
        return (round(cx + x * cos_a - y * sin_a), round(cy + x * sin_a + y * cos_a))

    pts = [rot(x, y) for x, y in corners]
    d.polygon(pts, outline=CYAN_500, width=5)
    dot = rot(0, -h // 2 + 12)
    d.ellipse([dot[0] - 5, dot[1] - 5, dot[0] + 5, dot[1] + 5], fill=CYAN_500)
    btn = rot(0, h // 2 - 14)
    d.ellipse([btn[0] - 8, btn[1] - 8, btn[0] + 8, btn[1] + 8], outline=CYAN_500, width=3)


def _easeout(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


def make_intro_frames() -> list[Image.Image]:
    frames: list[Image.Image] = []
    font_big = load_font(112)
    font_small = load_font(76)
    cx, cy = CANVAS_W // 2, CANVAS_H // 2
    icon_size = 240
    icon_offset_y = 160
    text_offset_y = 200

    for i in range(30):
        img = bg()
        d = ImageDraw.Draw(img)
        phone_icon(d, cx, cy - icon_offset_y, angle=0, size=icon_size)
        text = "rotate your phone"
        bbox = d.textbbox((0, 0), text, font=font_small)
        tw = bbox[2] - bbox[0]
        d.text(((CANVAS_W - tw) // 2, cy + text_offset_y), text, font=font_small, fill=TEXT_PRIMARY)
        add_watermark(img)
        frames.append(img)

    for i in range(45):
        t = _easeout(i / 44)
        angle = t * 90.0
        img = bg()
        d = ImageDraw.Draw(img)
        phone_icon(d, cx, cy - icon_offset_y, angle=angle, size=icon_size)
        text = "rotate your phone"
        bbox = d.textbbox((0, 0), text, font=font_small)
        tw = bbox[2] - bbox[0]
        d.text(((CANVAS_W - tw) // 2, cy + text_offset_y), text, font=font_small, fill=TEXT_PRIMARY)
        add_watermark(img)
        frames.append(img)

    for i in range(30):
        img = bg()
        d = ImageDraw.Draw(img)
        phone_icon(d, cx, cy - icon_offset_y, angle=90, size=icon_size)
        bbox = d.textbbox((0, 0), "flint", font=font_big)
        tw = bbox[2] - bbox[0]
        d.text(((CANVAS_W - tw) // 2, cy + text_offset_y), "flint", font=font_big, fill=CYAN_500)
        tagline = "security research toolkit"
        bbox2 = d.textbbox((0, 0), tagline, font=font_small)
        tw2 = bbox2[2] - bbox2[0]
        d.text(((CANVAS_W - tw2) // 2, cy + text_offset_y + 140), tagline, font=font_small, fill=TEXT_PRIMARY)
        add_watermark(img)
        frames.append(img)

    return frames


def make_outro_frames(logo_path: Path, fps: int) -> list[Image.Image]:
    frames: list[Image.Image] = []
    font_big = load_font(128)
    font_small = load_font(72)
    font_url = load_font(56)

    logo: Image.Image | None = None
    if logo_path.exists():
        try:
            logo = Image.open(logo_path).convert("RGBA")
            lw, lh = logo.size
            max_logo_w = 640
            if lw > max_logo_w:
                logo = logo.resize((max_logo_w, round(lh * max_logo_w / lw)), Image.Resampling.LANCZOS)
        except Exception:
            logo = None

    landscape = Image.new("RGB", (LAND_W, LAND_H), VOID)
    d = ImageDraw.Draw(landscape)
    cy_l = LAND_H // 2
    y = cy_l - 320
    if logo:
        lx = (LAND_W - logo.width) // 2
        landscape.paste(logo, (lx, y), logo)
        y += logo.height + 48

    bbox = d.textbbox((0, 0), "flint", font=font_big)
    tw = bbox[2] - bbox[0]
    d.text(((LAND_W - tw) // 2, y), "flint", font=font_big, fill=CYAN_500)
    y += int(bbox[3] - bbox[1]) + 32

    tagline = "security research toolkit"
    bbox2 = d.textbbox((0, 0), tagline, font=font_small)
    tw2 = bbox2[2] - bbox2[0]
    d.text(((LAND_W - tw2) // 2, y), tagline, font=font_small, fill=TEXT_PRIMARY)
    y += int(bbox2[3] - bbox2[1]) + 80

    handle = "@marivaaldo"
    bbox3 = d.textbbox((0, 0), handle, font=font_url)
    tw3 = bbox3[2] - bbox3[0]
    d.text(((LAND_W - tw3) // 2, y), handle, font=font_url, fill=CYAN_500)

    add_watermark(landscape, rotated=False)
    portrait = landscape.rotate(90, expand=True)

    for _ in range(fps * 2):
        frames.append(portrait.copy())

    return frames


# ---------------------------------------------------------------------------
# Transition helpers
# ---------------------------------------------------------------------------

_BLACK = Image.new("RGB", (CANVAS_W, CANVAS_H), (0, 0, 0))


def _easeinout(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def zoom_out_frames(img: Image.Image) -> list[Image.Image]:
    frames = []
    w, h = img.size
    for i in range(TRANSITION_FRAMES):
        t = _easeinout((i + 1) / TRANSITION_FRAMES)
        scale = 1.0 + 0.12 * t
        nw, nh = round(w * scale), round(h * scale)
        zoomed = img.resize((nw, nh), Image.Resampling.BILINEAR)
        ox, oy = (nw - w) // 2, (nh - h) // 2
        cropped = zoomed.crop((ox, oy, ox + w, oy + h))
        alpha = 1.0 - t
        frames.append(Image.blend(cropped, _BLACK, 1.0 - alpha))
    return frames


def slide_in_frames(incoming: Image.Image) -> list[Image.Image]:
    frames = []
    w, h = incoming.size
    for i in range(TRANSITION_FRAMES):
        t = _easeinout(i / (TRANSITION_FRAMES - 1))
        offset = round(w * (1.0 - t))
        canvas = _BLACK.copy()
        canvas.paste(incoming, (-offset, 0))
        frames.append(canvas)
    return frames


def fade_out_frames(img: Image.Image) -> list[Image.Image]:
    frames = []
    for i in range(TRANSITION_FRAMES):
        t = _easeinout((i + 1) / TRANSITION_FRAMES)
        frames.append(Image.blend(img, _BLACK, t))
    return frames


def fade_in_frames(img: Image.Image) -> list[Image.Image]:
    frames = []
    for i in range(TRANSITION_FRAMES):
        t = _easeinout(i / (TRANSITION_FRAMES - 1))
        frames.append(Image.blend(img, _BLACK, 1.0 - t))
    return frames


# ---------------------------------------------------------------------------
# Frame writer
# ---------------------------------------------------------------------------

class FrameWriter:
    """Pipes raw RGB frames to a persistent ffmpeg process."""

    def __init__(self, out_mp4: Path, canvas_w: int, canvas_h: int, fps: int) -> None:
        self.idx = 0
        self._scene_idx = 0
        self._proc = subprocess.Popen(
            [
                "ffmpeg", "-y",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-s", f"{canvas_w}x{canvas_h}",
                "-pix_fmt", "rgb24",
                "-r", str(fps),
                "-i", "pipe:0",
                "-c:v", "libx264",
                "-crf", "18",
                "-pix_fmt", "yuv420p",
                "-movflags", "+faststart",
                str(out_mp4),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def write(self, img: Image.Image) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.write(img.tobytes())
        self.idx += 1

    def _write_list(self, frames: list[Image.Image]) -> None:
        for f in frames:
            self.write(f)

    def transition_in(self, outgoing: Image.Image | None, incoming: Image.Image) -> None:
        if outgoing is None or self._scene_idx == 0:
            self._write_list(fade_in_frames(incoming))
        elif self._scene_idx % 2 == 1:
            self._write_list(zoom_out_frames(outgoing))
            self._write_list(slide_in_frames(incoming))
        else:
            self._write_list(fade_out_frames(outgoing))
            self._write_list(fade_in_frames(incoming))
        self._scene_idx += 1

    def fade_out(self, img: Image.Image) -> None:
        self._write_list(fade_out_frames(img))

    def fade_in(self, img: Image.Image) -> None:
        self._write_list(fade_in_frames(img))

    def finish(self) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.close()
        self._proc.wait()
        if self._proc.returncode != 0:
            raise RuntimeError(f"ffmpeg exited with code {self._proc.returncode}")
