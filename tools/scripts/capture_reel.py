#!/usr/bin/env python3
"""Capture a flint Instagram Reel via WebSocket and assemble with ffmpeg.

Usage:
    .venv/bin/python tools/scripts/capture_reel.py

Output:
    docs/reel/reel.mp4

Pipeline:
  1. Animated intro: "rotate your phone" → rotate icon (PIL, 30 FPS)
  2. 8 live scenes captured via WebSocket (same approach as capture_screenshots.py)
  3. Outro: logo + tagline
  4. All frames composited at 1080×1920 (9:16), watermarked with @marivaaldo
  5. ffmpeg assembles frames → H.264 MP4
"""
from __future__ import annotations

import asyncio
import io
import math
import os
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

try:
    from websockets.asyncio.client import connect as ws_connect
except ImportError:
    from websockets.client import connect as ws_connect  # type: ignore[attr-defined,no-redef]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

REPO_ROOT   = Path(__file__).resolve().parents[2]
OUT_DIR     = REPO_ROOT / "docs" / "reel"
VENV_PYTHON = REPO_ROOT / ".venv" / "bin" / "python"
LOGO_PATH   = REPO_ROOT / "docs" / "flint_logo.png"
FONT_PATHS  = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    "/usr/share/fonts/truetype/freefont/FreeMono.ttf",
]

PORT       = 8080
WS_URL_1X  = f"ws://127.0.0.1:{PORT}/ws/screen"
FPS        = 30
CANVAS_W   = 2160   # portrait 9:16 at 4K (2160×3840)
CANVAS_H   = 3840

# Landscape sub-canvas (rotated view): CANVAS_H wide × CANVAS_W tall
LAND_W     = CANVAS_H   # 3840
LAND_H     = CANVAS_W   # 2160

# Flint display → server scales by SCALE before sending via WebSocket
# Display: 320×170 → scale factor 12 → 3840×2040 (60px top/bottom margin in 2160)
SCALE      = 12
DISP_W     = 320 * SCALE   # 3840
DISP_H     = 170 * SCALE   # 2040

WS_URL_SCALED = f"ws://127.0.0.1:{PORT}/ws/screen?scale={SCALE}"

# Brand colors (from flint/display/theme.py)
VOID         = (7,    8,   16)
BG_PRIMARY   = (13,  13,  26)
CYAN_500     = (0,   255, 204)
TEXT_PRIMARY = (232, 234, 242)
WATERMARK_COLOR = (255, 255, 255, 64)   # white 25% alpha


# ---------------------------------------------------------------------------
# Reel scenes  (slug, label, navigate_keys, settle_seconds)
# ---------------------------------------------------------------------------

@dataclass
class Scene:
    slug: str
    label: str
    keys: list[str]
    settle: float


_TO_WIFI = ["RIGHT"] * 9 + ["OK"]
_TO_NET  = ["RIGHT"] * 7 + ["OK"]
_TO_RF   = ["RIGHT"] * 8 + ["OK"]
_TO_GPS  = ["RIGHT"] * 1 + ["OK"]
_TO_NFC  = ["RIGHT"] * 6 + ["OK"]
_TO_SYS  = ["RIGHT"] * 10 + ["OK"]

SCENES: list[Scene] = [
    Scene("home",    "Home",           [],                                          0.5),
    Scene("wifi",    "WiFi Scan",      _TO_WIFI + ["RIGHT"] * 14 + ["OK"],         6.0),
    Scene("deauth",  "Deauth Attack",  _TO_WIFI + ["RIGHT"] * 2 + ["OK"] + ["OK"] + ["DOWN"] * 4 + ["OK"], 6.0),
    Scene("probe",   "Probe Scan",     _TO_WIFI + ["RIGHT"] * 12 + ["OK"] + ["TAB"], 4.0),
    Scene("sysmon",  "System Monitor", _TO_SYS  + ["RIGHT"] * 1 + ["OK"],          3.0),
    Scene("nfc",     "NFC Scan",       _TO_NFC  + ["OK"] + ["TAB"],                5.0),
    Scene("rf",      "RF Scan",        _TO_RF   + ["OK"] + ["TAB"],                6.0),
    Scene("gps",     "GPS Info",       _TO_GPS  + ["OK"],                          3.0),
]

SCENE_DURATION = 3.0   # seconds of video each scene occupies


# ---------------------------------------------------------------------------
# Font helpers
# ---------------------------------------------------------------------------

def _load_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in FONT_PATHS:
        try:
            return ImageFont.truetype(path, px)
        except Exception:
            pass
    return ImageFont.load_default()


# ---------------------------------------------------------------------------
# Canvas helpers
# ---------------------------------------------------------------------------

def _gradient_bg() -> Image.Image:
    """1080×1920 gradient: VOID top/bottom, BG_PRIMARY centre."""
    img = Image.new("RGB", (CANVAS_W, CANVAS_H), VOID)
    draw = ImageDraw.Draw(img)
    mid = CANVAS_H // 2
    for y in range(CANVAS_H):
        t = 1.0 - abs(y - mid) / mid          # 0 at edges, 1 at centre
        r = round(VOID[0] + (BG_PRIMARY[0] - VOID[0]) * t)
        g = round(VOID[1] + (BG_PRIMARY[1] - VOID[1]) * t)
        b = round(VOID[2] + (BG_PRIMARY[2] - VOID[2]) * t)
        draw.line([(0, y), (CANVAS_W, y)], fill=(r, g, b))
    return img


_CACHED_BG: Image.Image | None = None


def _bg() -> Image.Image:
    global _CACHED_BG
    if _CACHED_BG is None:
        _CACHED_BG = _gradient_bg()
    return _CACHED_BG.copy()


def _add_watermark(img: Image.Image, rotated: bool = False) -> None:
    """Draw '@marivaaldo' centred, white 25% alpha, in-place.

    rotated=True: text is drawn rotated 90° CCW to match landscape content
    that was already rotated into portrait orientation.
    """
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    # Use a larger font for landscape content (it fills more screen area)
    font = _load_font(140 if rotated else 100)
    text = "@marivaaldo"
    bbox = d.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    if rotated:
        # Draw on a temporary surface, rotate it, then composite
        txt_img = Image.new("RGBA", (int(tw) + 4, int(th) + 4), (0, 0, 0, 0))
        td = ImageDraw.Draw(txt_img)
        td.text((2, 2), text, font=font, fill=WATERMARK_COLOR)
        txt_rot = txt_img.rotate(90, expand=True)
        # Centre the rotated text on the canvas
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


def _compose_scene_frame(jpeg: bytes, label: str) -> Image.Image:
    """Compose a pre-scaled flint JPEG frame on the portrait canvas."""
    canvas = _bg()

    # Frame is already at DISP_W×DISP_H — scaled by the server via scale=SCALE
    disp = Image.open(io.BytesIO(jpeg)).convert("RGB")

    # Centre in landscape area: canvas is portrait (1080×1920) but the display
    # content is meant to be viewed in landscape — we rotate the whole canvas
    # at the end, so here we place disp centred in a 1920×1080 sub-canvas,
    # then rotate 90° CCW to produce a 1080×1920 portrait frame that looks
    # correct when the phone is held horizontally.
    landscape = Image.new("RGB", (LAND_W, LAND_H), VOID)
    lx = (LAND_W - DISP_W) // 2
    ly = (LAND_H - DISP_H) // 2
    landscape.paste(disp, (lx, ly))

    # Label (bottom-right of landscape)
    ld = ImageDraw.Draw(landscape)
    font_label = _load_font(56)
    margin = 48
    ld.text(
        (LAND_W - margin, LAND_H - margin),
        label,
        font=font_label,
        fill=CYAN_500,
        anchor="rb",
    )

    # Watermark applied on the landscape surface so it rotates with the content
    _add_watermark(landscape, rotated=False)

    # Rotate 90° CCW → portrait 1080×1920
    portrait = landscape.rotate(90, expand=True)
    canvas.paste(portrait, (0, 0))
    return canvas


# ---------------------------------------------------------------------------
# Intro animation frames
# ---------------------------------------------------------------------------

def _phone_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, angle: float, size: int = 120) -> None:
    """Draw a simple phone outline rotated by angle degrees."""
    w = size // 2
    h = size
    corners = [(-w // 2, -h // 2), (w // 2, -h // 2), (w // 2, h // 2), (-w // 2, h // 2)]
    rad = math.radians(angle)
    cos_a, sin_a = math.cos(rad), math.sin(rad)

    def rot(x: int, y: int) -> tuple[int, int]:
        return (round(cx + x * cos_a - y * sin_a), round(cy + x * sin_a + y * cos_a))

    pts = [rot(x, y) for x, y in corners]
    draw.polygon(pts, outline=CYAN_500, width=5)
    # Camera dot
    dot = rot(0, -h // 2 + 12)
    draw.ellipse([dot[0] - 5, dot[1] - 5, dot[0] + 5, dot[1] + 5], fill=CYAN_500)
    # Home button
    btn = rot(0, h // 2 - 14)
    draw.ellipse([btn[0] - 8, btn[1] - 8, btn[0] + 8, btn[1] + 8], outline=CYAN_500, width=3)


def _easeout(t: float) -> float:
    return 1.0 - (1.0 - t) ** 3


def _make_intro_frames() -> list[Image.Image]:
    frames: list[Image.Image] = []
    font_big   = _load_font(112)
    font_small = _load_font(76)

    cx, cy = CANVAS_W // 2, CANVAS_H // 2

    icon_size = 240   # scaled up from 120 for 4K canvas
    icon_offset_y = 160
    text_offset_y = 200

    # Phase 1: phone upright, text "rotate your phone" — 1.0s = 30 frames
    for i in range(30):
        img = _bg()
        d = ImageDraw.Draw(img)
        _phone_icon(d, cx, cy - icon_offset_y, angle=0, size=icon_size)
        text = "rotate your phone"
        bbox = d.textbbox((0, 0), text, font=font_small)
        tw = bbox[2] - bbox[0]
        d.text(((CANVAS_W - tw) // 2, cy + text_offset_y), text, font=font_small, fill=TEXT_PRIMARY)
        _add_watermark(img)
        frames.append(img)

    # Phase 2: phone rotates 0→90° ease-out — 1.5s = 45 frames
    for i in range(45):
        t = _easeout(i / 44)
        angle = t * 90.0
        img = _bg()
        d = ImageDraw.Draw(img)
        _phone_icon(d, cx, cy - icon_offset_y, angle=angle, size=icon_size)
        text = "rotate your phone"
        bbox = d.textbbox((0, 0), text, font=font_small)
        tw = bbox[2] - bbox[0]
        d.text(((CANVAS_W - tw) // 2, cy + text_offset_y), text, font=font_small, fill=TEXT_PRIMARY)
        _add_watermark(img)
        frames.append(img)

    # Phase 3: phone horizontal + "flint" title — 1.0s = 30 frames
    for i in range(30):
        img = _bg()
        d = ImageDraw.Draw(img)
        _phone_icon(d, cx, cy - icon_offset_y, angle=90, size=icon_size)
        bbox = d.textbbox((0, 0), "flint", font=font_big)
        tw = bbox[2] - bbox[0]
        d.text(((CANVAS_W - tw) // 2, cy + text_offset_y), "flint", font=font_big, fill=CYAN_500)
        tagline = "offensive security toolkit"
        bbox2 = d.textbbox((0, 0), tagline, font=font_small)
        tw2 = bbox2[2] - bbox2[0]
        d.text(((CANVAS_W - tw2) // 2, cy + text_offset_y + 140), tagline, font=font_small, fill=TEXT_PRIMARY)
        _add_watermark(img)
        frames.append(img)

    return frames


# ---------------------------------------------------------------------------
# Outro frames
# ---------------------------------------------------------------------------

def _make_outro_frames() -> list[Image.Image]:
    """Outro rendered in landscape (LAND_W×LAND_H), then rotated to portrait — matches scene orientation."""
    frames: list[Image.Image] = []
    font_big   = _load_font(128)
    font_small = _load_font(72)
    font_url   = _load_font(56)

    logo: Image.Image | None = None
    if LOGO_PATH.exists():
        try:
            logo = Image.open(LOGO_PATH).convert("RGBA")
            lw, lh = logo.size
            max_logo_w = 640
            if lw > max_logo_w:
                logo = logo.resize((max_logo_w, round(lh * max_logo_w / lw)), Image.Resampling.LANCZOS)
        except Exception:
            logo = None

    # Build a single static landscape frame, then duplicate it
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

    tagline = "offensive security toolkit"
    bbox2 = d.textbbox((0, 0), tagline, font=font_small)
    tw2 = bbox2[2] - bbox2[0]
    d.text(((LAND_W - tw2) // 2, y), tagline, font=font_small, fill=TEXT_PRIMARY)
    y += int(bbox2[3] - bbox2[1]) + 80

    handle = "@marivaaldo"
    bbox3 = d.textbbox((0, 0), handle, font=font_url)
    tw3 = bbox3[2] - bbox3[0]
    d.text(((LAND_W - tw3) // 2, y), handle, font=font_url, fill=CYAN_500)

    # Watermark on landscape surface before rotate
    _add_watermark(landscape, rotated=False)

    portrait = landscape.rotate(90, expand=True)   # CANVAS_W×CANVAS_H

    for _ in range(FPS * 2):   # 2 seconds
        frames.append(portrait.copy())

    return frames


# ---------------------------------------------------------------------------
# WebSocket capture (adapted from capture_screenshots.py)
# ---------------------------------------------------------------------------

async def _recv(ws, timeout: float = 2.0) -> bytes:
    try:
        return await asyncio.wait_for(ws.recv(), timeout=timeout)
    except asyncio.TimeoutError:
        return b""


async def _capture_scene_frames(scene: Scene) -> list[bytes]:
    """Connect at SCALE resolution, navigate, collect JPEG frames during settle window."""
    collected: list[bytes] = []
    async with ws_connect(WS_URL_SCALED, ping_interval=None) as ws:
        frame = await _recv(ws, timeout=5.0)
        if not frame:
            return collected

        if not scene.keys:
            collected.append(frame)
        else:
            for key in scene.keys:
                await ws.send(key)
                f = await _recv(ws, timeout=1.0)
                if f:
                    frame = f

            # Collect frames during settle window at ~30 FPS
            deadline = asyncio.get_event_loop().time() + scene.settle
            while asyncio.get_event_loop().time() < deadline:
                f = await _recv(ws, timeout=1.0 / FPS)
                if f:
                    frame = f
                    collected.append(frame)

            if not collected:
                collected.append(frame)

    return collected


async def _kill_port() -> None:
    for _ in range(3):
        p = await asyncio.create_subprocess_exec(
            "bash", "-c", f"lsof -ti:{PORT} | xargs kill -9 2>/dev/null; true",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )
        await p.wait()
        await asyncio.sleep(0.3)
    for _ in range(12):
        check = await asyncio.create_subprocess_exec(
            "bash", "-c", f"lsof -ti:{PORT} 2>/dev/null | grep -q . && echo busy || echo free",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        out, _ = await check.communicate()
        if out.strip() == b"free":
            return
        await asyncio.sleep(0.25)


async def _start_app() -> asyncio.subprocess.Process:
    import urllib.request
    env = os.environ.copy()
    env.update({"FLINT_TARGET": "emulator", "FLINT_MOCK_HAL": "1",
                "FLINT_HEADLESS": "1", "FLINT_WEB": "1"})
    proc = await asyncio.create_subprocess_exec(
        str(VENV_PYTHON), "-m", "flint",
        cwd=str(REPO_ROOT), env=env,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    for attempt in range(80):
        await asyncio.sleep(0.25)
        try:
            loop = asyncio.get_event_loop()
            resp = await loop.run_in_executor(
                None,
                lambda: urllib.request.urlopen(
                    f"http://127.0.0.1:{PORT}/api/status", timeout=0.5
                ).read()
            )
            if resp:
                print(f"  app ready after ~{attempt * 0.25:.1f}s")
                await asyncio.sleep(0.1)
                return proc
        except Exception:
            pass
    print("  WARNING: app did not respond in 20s, proceeding anyway")
    return proc


# ---------------------------------------------------------------------------
# Transition helpers
# ---------------------------------------------------------------------------

TRANSITION_FRAMES = 8   # ~0.27s at 30 FPS
_BLACK = Image.new("RGB", (CANVAS_W, CANVAS_H), (0, 0, 0))


def _easeinout(t: float) -> float:
    """Smooth step — feels more cinematic than linear."""
    return t * t * (3.0 - 2.0 * t)


def _zoom_out_frames(img: Image.Image) -> list[Image.Image]:
    """Outgoing scene: zoom in 100%→112% while fading to black."""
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


def _slide_in_frames(incoming: Image.Image) -> list[Image.Image]:
    """Incoming scene: slides in from right, overlaid on black."""
    frames = []
    w, h = incoming.size
    for i in range(TRANSITION_FRAMES):
        t = _easeinout(i / (TRANSITION_FRAMES - 1))
        offset = round(w * (1.0 - t))
        canvas = _BLACK.copy()
        canvas.paste(incoming, (-offset, 0))
        frames.append(canvas)
    return frames


def _fade_out_frames(img: Image.Image) -> list[Image.Image]:
    frames = []
    for i in range(TRANSITION_FRAMES):
        t = _easeinout((i + 1) / TRANSITION_FRAMES)
        frames.append(Image.blend(img, _BLACK, t))
    return frames


def _fade_in_frames(img: Image.Image) -> list[Image.Image]:
    frames = []
    for i in range(TRANSITION_FRAMES):
        t = _easeinout(i / (TRANSITION_FRAMES - 1))
        frames.append(Image.blend(img, _BLACK, 1.0 - t))
    return frames


# ---------------------------------------------------------------------------
# Frame writer — streams raw RGB directly into ffmpeg stdin (no temp files)
# ---------------------------------------------------------------------------

class _FrameWriter:
    """Pipes raw RGB frames to a persistent ffmpeg process.

    ffmpeg reads rawvideo from stdin and encodes on-the-fly.
    Peak disk usage: only the final MP4. Peak RAM: ~2 PIL images.
    """

    def __init__(self, out_mp4: Path) -> None:
        self.idx = 0
        self._scene_idx = 0   # counts scenes to alternate zoom/slide
        self._proc = subprocess.Popen(
            [
                "ffmpeg", "-y",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-s", f"{CANVAS_W}x{CANVAS_H}",
                "-pix_fmt", "rgb24",
                "-r", str(FPS),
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
        """Zoom out on outgoing + slide in on incoming, alternating per scene.

        Even scenes (0, 2, 4…): zoom-out → slide-in
        Odd scenes  (1, 3, 5…): fade-out → fade-in  (keeps variety)
        """
        if outgoing is None or self._scene_idx == 0:
            # First scene after intro: simple fade in
            self._write_list(_fade_in_frames(incoming))
        elif self._scene_idx % 2 == 1:
            # Odd → zoom out on outgoing, slide in incoming
            self._write_list(_zoom_out_frames(outgoing))
            self._write_list(_slide_in_frames(incoming))
        else:
            # Even → fade out / fade in
            self._write_list(_fade_out_frames(outgoing))
            self._write_list(_fade_in_frames(incoming))
        self._scene_idx += 1

    def fade_out(self, img: Image.Image) -> None:
        self._write_list(_fade_out_frames(img))

    def fade_in(self, img: Image.Image) -> None:
        self._write_list(_fade_in_frames(img))

    def finish(self) -> None:
        assert self._proc.stdin is not None
        self._proc.stdin.close()
        self._proc.wait()
        if self._proc.returncode != 0:
            raise RuntimeError(f"ffmpeg exited with code {self._proc.returncode}")


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

async def build_reel() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_mp4 = OUT_DIR / "reel.mp4"
    print(f"\n→ streaming frames to ffmpeg → {out_mp4.relative_to(REPO_ROOT)}")

    fw = _FrameWriter(out_mp4)
    last_scene_frame: Image.Image | None = None

    try:
        # 1. Intro animation
        print("\n→ intro animation")
        intro_frames = _make_intro_frames()
        for f in intro_frames:
            fw.write(f)
        fw.fade_out(intro_frames[-1])
        del intro_frames
        print(f"  {fw.idx} intro frames (incl. fade-out)")

        # 2. Scenes
        for scene in SCENES:
            print(f"\n→ scene: {scene.slug} ({scene.label})")
            await _kill_port()
            proc = await _start_app()

            try:
                raw_frames = await _capture_scene_frames(scene)
            finally:
                proc.send_signal(signal.SIGTERM)
                try:
                    await asyncio.wait_for(proc.wait(), timeout=3)
                except asyncio.TimeoutError:
                    proc.kill()
                    await asyncio.sleep(0.5)
                await _kill_port()

            if not raw_frames:
                print(f"  WARNING: no frames captured for {scene.slug}, skipping")
                continue

            # Subsample/pad to exactly target_count — still just JPEG bytes, no PIL
            target_count = round(SCENE_DURATION * FPS)
            if len(raw_frames) >= target_count:
                step = len(raw_frames) / target_count
                selected = [raw_frames[round(i * step)] for i in range(target_count)]
            else:
                selected = raw_frames + [raw_frames[-1]] * (target_count - len(raw_frames))
            del raw_frames

            # Compose first frame early — needed for transition_in
            first_composed = _compose_scene_frame(selected[0], scene.label)
            fw.transition_in(last_scene_frame, first_composed)
            fw.write(first_composed)
            last_scene_frame = first_composed
            for jpeg in selected[1:]:
                last_scene_frame = _compose_scene_frame(jpeg, scene.label)
                fw.write(last_scene_frame)

            print(f"  {target_count} scene frames + transition")

        # 3. Outro — always fade out/in for the CTA ending
        print("\n→ outro")
        outro_frames = _make_outro_frames()
        if last_scene_frame is not None:
            fw.fade_out(last_scene_frame)
        fw.fade_in(outro_frames[0])
        for f in outro_frames:
            fw.write(f)
        del outro_frames

        print(f"\n  total frames piped: {fw.idx}")

    finally:
        fw.finish()

    print(f"  done: {out_mp4}")
    print(f"  size: {out_mp4.stat().st_size / 1024 / 1024:.1f} MB")


def _set_prefs() -> dict:
    import json
    prefs_path = Path.home() / ".flint" / "prefs.json"
    original: dict = {}
    try:
        if prefs_path.exists():
            original = json.loads(prefs_path.read_text())
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        prefs_path.write_text(json.dumps({**original, "menu_mode": "carousel"}, indent=2))
    except Exception as e:
        print(f"Warning: could not set prefs: {e}")
    return original


def _restore_prefs(original: dict) -> None:
    import json
    prefs_path = Path.home() / ".flint" / "prefs.json"
    try:
        if original:
            prefs_path.write_text(json.dumps(original, indent=2))
    except Exception as e:
        print(f"Warning: could not restore prefs: {e}")


async def main() -> None:
    await _kill_port()
    original = _set_prefs()
    try:
        await build_reel()
        print("\nDone.")
    finally:
        await _kill_port()
        _restore_prefs(original)


if __name__ == "__main__":
    asyncio.run(main())
