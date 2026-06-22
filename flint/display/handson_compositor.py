"""Hands-on reel compositor — places the flint emulator frame inside the
Cardputer Zero product photo and animates the hardware with Ken Burns + float.

Used exclusively by tools/scripts/capture_reel_handson.py.
"""
from __future__ import annotations

import io
import math
from pathlib import Path

from PIL import Image, ImageDraw

from flint.display.theme import CYAN_500, TEXT_PRIMARY
from flint.display.reel_compositor import (  # re-use unchanged helpers
    CANVAS_W,
    CANVAS_H,
    WATERMARK_COLOR,
    FrameWriter,
    make_outro_frames,
    bg,
    _easeout,
    load_font,
)

FPS = 30

__all__ = [
    "CANVAS_W",
    "CANVAS_H",
    "FrameWriter",
    "make_outro_frames",
    "make_handson_intro_frames",
    "compose_handson_frame",
    "load_hardware_photo",
]

# ---------------------------------------------------------------------------
# Hardware photo + display mapping
# ---------------------------------------------------------------------------

HARDWARE_PHOTO_PATH = Path(__file__).resolve().parents[2] / "docs" / "cardputer" / "cardputerzero-front-view.png"

# Pixel coordinates of the display area inside the product photo.
# Determined empirically via pixel inspection (see brainstorm session 2026-06-22).
# The photo is 2271x1447; the display occupies:
DISPLAY_X1, DISPLAY_Y1 = 573, 74
DISPLAY_X2, DISPLAY_Y2 = 1715, 798
DISPLAY_W = DISPLAY_X2 - DISPLAY_X1   # 1142
DISPLAY_H = DISPLAY_Y2 - DISPLAY_Y1   # 724

# The emulator renders 320x170. The hardware display panel is physically larger
# (320x240), so flint's output is stretched to fill DISPLAY_W x DISPLAY_H —
# the same letterboxing visible in the real device.


def load_hardware_photo() -> Image.Image:
    """Load the Cardputer Zero product photo as RGB."""
    if not HARDWARE_PHOTO_PATH.exists():
        raise FileNotFoundError(f"Hardware photo not found: {HARDWARE_PHOTO_PATH}")
    return Image.open(HARDWARE_PHOTO_PATH).convert("RGB")


# ---------------------------------------------------------------------------
# Ken Burns + Float animation
# ---------------------------------------------------------------------------

_ZOOM_MAX  = 0.06    # 6% zoom-in over scene duration
_FLOAT_PX  = 6       # ±6px vertical drift


def _ken_burns_float(
    hw_frame: Image.Image,
    t: float,          # 0.0 … 1.0  (progress through scene)
    cycle_t: float,    # 0.0 … 1.0  (position in float cycle)
) -> Image.Image:
    """Apply Ken Burns zoom + sinusoidal float to the hardware composite frame."""
    w, h = hw_frame.size

    # Ken Burns: zoom from 1.0 → 1.0+_ZOOM_MAX
    scale = 1.0 + _ZOOM_MAX * t
    nw, nh = round(w * scale), round(h * scale)
    zoomed = hw_frame.resize((nw, nh), Image.Resampling.BILINEAR)

    # Float: sinusoidal vertical offset
    float_offset = round(math.sin(cycle_t * math.pi * 2) * _FLOAT_PX * scale)

    # Crop back to original size, centred + float applied
    ox = (nw - w) // 2
    oy = (nh - h) // 2 + float_offset
    oy = max(0, min(oy, nh - h))
    return zoomed.crop((ox, oy, ox + w, oy + h))


# ---------------------------------------------------------------------------
# Per-frame composition
# ---------------------------------------------------------------------------

def _paste_emulator_on_photo(
    photo: Image.Image,
    jpeg: bytes,
) -> Image.Image:
    """Scale emulator JPEG to fill the display area and paste onto photo copy."""
    result = photo.copy()
    emu = Image.open(io.BytesIO(jpeg)).convert("RGB")
    emu = emu.resize((DISPLAY_W, DISPLAY_H), Image.Resampling.LANCZOS)
    result.paste(emu, (DISPLAY_X1, DISPLAY_Y1))
    return result


def compose_handson_frame(
    jpeg: bytes,
    label: str,
    photo: Image.Image,
    scene_t: float,
    cycle_t: float,
) -> Image.Image:
    """Compose one portrait 9:16 frame for the hands-on reel.

    Args:
        jpeg: raw JPEG bytes from the emulator WebSocket.
        label: scene label drawn in the corner.
        photo: pre-loaded hardware photo (mutable — will be copied internally).
        scene_t: progress through the current scene (0.0 … 1.0) for Ken Burns.
        cycle_t: float animation phase (0.0 … 1.0), advance per-frame.
    """
    # 1. Paste emulator onto photo
    hw_composite = _paste_emulator_on_photo(photo, jpeg)

    # 2. Apply Ken Burns + float to the whole composite
    animated = _ken_burns_float(hw_composite, scene_t, cycle_t)

    # 3. Fit photo (landscape) into portrait canvas
    canvas = bg()
    pw, ph = animated.size   # photo is 2271x1447
    # Scale to fit portrait canvas width
    scale_to_canvas = CANVAS_W / pw
    tw = CANVAS_W
    th = round(ph * scale_to_canvas)
    scaled = animated.resize((tw, th), Image.Resampling.LANCZOS)

    # Centre vertically
    paste_y = (CANVAS_H - th) // 2
    canvas.paste(scaled, (0, paste_y))

    # 4. Label
    d = ImageDraw.Draw(canvas)
    font = load_font(72)
    margin = 60
    d.text(
        (CANVAS_W - margin, CANVAS_H - margin),
        label,
        font=font,
        fill=CYAN_500,
        anchor="rb",
    )

    # 5. Watermark
    _add_corner_watermark(canvas)

    return canvas


# ---------------------------------------------------------------------------
# Intro: Hardware Reveal (~3 s)
# ---------------------------------------------------------------------------

_INTRO_TOTAL_FRAMES = round(3.0 * 30)   # 90 frames @ 30 FPS
_PHASE1_END  = 24   # fade-in hardware (tela preta)
_PHASE2_END  = 45   # tela acende com logo flint
# phase 3: remainder — hardware + tela + título


def _add_corner_watermark(canvas: Image.Image) -> None:
    """Draw '@marivaaldo' in the bottom-right corner at fixed position."""
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    font = load_font(80)
    text = "@marivaaldo"
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    margin = 80
    d.text(
        (canvas.width - tw - margin, canvas.height - th - margin),
        text,
        font=font,
        fill=WATERMARK_COLOR,
    )
    rgba_base = canvas.convert("RGBA")
    rgba_base.alpha_composite(overlay)
    canvas.paste(rgba_base.convert("RGB"))


def _make_logo_screen() -> Image.Image:
    """Build the flint logo screen image at DISPLAY_W x DISPLAY_H."""
    screen = Image.new("RGB", (DISPLAY_W, DISPLAY_H), (11, 17, 32))
    sd = ImageDraw.Draw(screen)

    # Choose font sizes that fit within the display width
    f_big = load_font(round(DISPLAY_H * 0.32))
    # Tagline: fit to display width with some margin
    f_small = load_font(round(DISPLAY_H * 0.09))

    text = "flint"
    bbox = sd.textbbox((0, 0), text, font=f_big)
    tw, tsh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    sd.text(
        ((DISPLAY_W - tw) // 2, (DISPLAY_H - tsh) // 2 - round(DISPLAY_H * 0.08)),
        text,
        font=f_big,
        fill=CYAN_500,
    )
    tag = "security research toolkit"
    bbox2 = sd.textbbox((0, 0), tag, font=f_small)
    tw2 = bbox2[2] - bbox2[0]
    tag_y = (DISPLAY_H - tsh) // 2 + tsh + round(DISPLAY_H * 0.04)
    sd.text(((DISPLAY_W - tw2) // 2, tag_y), tag, font=f_small, fill=TEXT_PRIMARY)
    sd.rectangle([0, 0, DISPLAY_W - 1, DISPLAY_H - 1], outline=CYAN_500, width=4)
    return screen


def make_handson_intro_frames() -> list[Image.Image]:
    """Hardware Reveal intro: photo fades in → screen lights up → title appears."""
    photo = load_hardware_photo()
    pw, ph = photo.size
    scale_to_canvas = CANVAS_W / pw
    th = round(ph * scale_to_canvas)
    paste_y = (CANVAS_H - th) // 2

    font_big   = load_font(112)
    font_small = load_font(76)
    _BLACK = Image.new("RGB", (CANVAS_W, CANVAS_H), (0, 0, 0))
    logo_screen = _make_logo_screen()

    def _hw_to_canvas(hw: Image.Image) -> Image.Image:
        canvas = bg()
        scaled = hw.resize((CANVAS_W, th), Image.Resampling.LANCZOS)
        canvas.paste(scaled, (0, paste_y))
        return canvas

    # --- Phase 1: hardware fade-in, screen area black ---
    def _make_hw_dark_frame(alpha: float) -> Image.Image:
        hw = photo.copy()
        hw.paste(Image.new("RGB", (DISPLAY_W, DISPLAY_H), (0, 0, 0)), (DISPLAY_X1, DISPLAY_Y1))
        canvas = _hw_to_canvas(hw)
        _add_corner_watermark(canvas)
        return Image.blend(_BLACK, canvas, alpha)

    # --- Phase 2: screen lights up with flint logo ---
    def _make_hw_logo_frame(screen_alpha: float) -> Image.Image:
        hw = photo.copy()
        black_screen = Image.new("RGB", (DISPLAY_W, DISPLAY_H), (0, 0, 0))
        blended_screen = Image.blend(black_screen, logo_screen, screen_alpha)
        hw.paste(blended_screen, (DISPLAY_X1, DISPLAY_Y1))
        canvas = _hw_to_canvas(hw)
        _add_corner_watermark(canvas)
        return canvas

    # --- Phase 3: static frame + title text below hardware ---
    def _make_hw_title_frame(title_alpha: float) -> Image.Image:
        hw = photo.copy()
        hw.paste(logo_screen, (DISPLAY_X1, DISPLAY_Y1))
        canvas = _hw_to_canvas(hw)

        if title_alpha > 0:
            overlay = canvas.copy()
            od = ImageDraw.Draw(overlay)
            hw_bottom_y = paste_y + th
            y_title = hw_bottom_y + 80
            bbox_t = od.textbbox((0, 0), "flint", font=font_big)
            tw_t = bbox_t[2] - bbox_t[0]
            od.text(((CANVAS_W - tw_t) // 2, y_title), "flint", font=font_big, fill=CYAN_500)
            y_tag = y_title + (bbox_t[3] - bbox_t[1]) + 32
            tag_full = "security research toolkit"
            bbox_tag = od.textbbox((0, 0), tag_full, font=font_small)
            tw_tag = bbox_tag[2] - bbox_tag[0]
            od.text(((CANVAS_W - tw_tag) // 2, y_tag), tag_full, font=font_small, fill=TEXT_PRIMARY)
            canvas = Image.blend(canvas, overlay, title_alpha)

        _add_corner_watermark(canvas)
        return canvas

    frames: list[Image.Image] = []

    # Phase 1: 0..24 — fade in hardware
    for i in range(_PHASE1_END):
        t = _easeout(i / (_PHASE1_END - 1))
        frames.append(_make_hw_dark_frame(t))

    # Phase 2: 24..45 — screen lights up
    for i in range(_PHASE2_END - _PHASE1_END):
        t = _easeout(i / (_PHASE2_END - _PHASE1_END - 1))
        frames.append(_make_hw_logo_frame(t))

    # Phase 3: 45..90 — title fades in
    phase3 = _INTRO_TOTAL_FRAMES - _PHASE2_END
    for i in range(phase3):
        t = _easeout(min(i / (phase3 * 0.6), 1.0))
        frames.append(_make_hw_title_frame(t))

    return frames
