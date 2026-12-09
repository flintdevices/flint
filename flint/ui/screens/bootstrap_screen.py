from __future__ import annotations

from pathlib import Path

from PIL import Image

from pixie.screens.bootstrap_screen import BootstrapScreen as _PixieBootstrapScreen, BOOTSTRAP_DURATION  # noqa: F401

from flint.ui.theme import Theme

_FPS = 20
_FRAMES_DIR = Path(__file__).resolve().parent.parent.parent / "assets" / "splash"

# Decoded lazily, one frame at a time, so the splash never pays for all of them up front.
_frame_cache: dict[int, Image.Image | None] = {}
_frame_count: int | None = None


def _count_frames() -> int:
    global _frame_count
    if _frame_count is None:
        _frame_count = len(list(_FRAMES_DIR.glob("frame_*.png")))
    return _frame_count


def _load_frame(index: int) -> Image.Image | None:
    """Return splash frame *index* as RGBA, or None if it is missing/unreadable."""
    if index not in _frame_cache:
        try:
            with Image.open(_FRAMES_DIR / f"frame_{index:03d}.png") as im:
                _frame_cache[index] = im.convert("RGBA")
        except OSError:
            _frame_cache[index] = None
    return _frame_cache[index]


class BootstrapScreen(_PixieBootstrapScreen):
    """BootstrapScreen that plays the pre-rendered Flint mascot intro as the splash."""

    def __init__(self, missing_required, missing_optional):
        # Deferred import avoids a circular dependency at module load time
        from flint.config import VERSION
        super().__init__(
            missing_required,
            missing_optional,
            version=VERSION,
            mascot=None,
        )
        self._theme: Theme = Theme()

    def render(self, draw, img, theme=None) -> None:
        self._theme = theme or Theme()
        super().render(draw, img, theme)

    def _render_splash(self, draw, img, w: int, h: int) -> None:
        n = _count_frames()
        if n == 0:
            return
        index = min(int(self._elapsed * _FPS), n - 1)
        frame = _load_frame(index)
        if frame is None:
            return
        # Masked paste keeps this safe through LogicalImage (ADR-0013).
        img.paste(frame, ((w - frame.width) // 2, (h - frame.height) // 2), frame)
